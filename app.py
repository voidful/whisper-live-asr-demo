"""A local Whisper demo. No model downloads or device probing during import."""
import argparse
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
import subprocess
import sys
from threading import Lock
from time import monotonic
import wave

RATE = 16000
MAX_SECONDS = 30
MAX_BYTES = 16 * 1024 * 1024
DEFAULT_MODEL = "openai/whisper-tiny"
WEBSITE = Path(__file__).resolve().parent / "website"


class AudioError(ValueError):
    """The client can fix the uploaded clip."""


def decode(blob):
    """Return bounded mono 16-bit PCM at 16 kHz. Native demo WAVs need no FFmpeg."""
    if not blob:
        raise AudioError("Empty audio. Choose a recording or speak again.")
    if len(blob) > MAX_BYTES:
        raise AudioError("Choose a file up to 16 MiB.")
    pcm = None
    try:
        with wave.open(BytesIO(blob)) as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, RATE):
                pcm = wav.readframes(RATE * MAX_SECONDS + 1)
                if len(pcm) < 2 * min(wav.getnframes(), RATE * MAX_SECONDS + 1):
                    raise AudioError("Incomplete WAV. Export the file again.")
    except (EOFError, wave.Error):
        pass
    if pcm is None:
        try:
            pcm = subprocess.run(
                ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "pipe",
                 "-i", "pipe:0", "-map", "0:a:0", "-t", str(MAX_SECONDS + 0.1),
                 "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"],
                input=blob, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                check=True, timeout=20,
            ).stdout
        except FileNotFoundError:
            raise RuntimeError("Install FFmpeg on the server or choose a 16 kHz mono PCM16 WAV.") from None
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            raise AudioError("Cannot read this recording. Try a short WAV file.") from None
    if len(pcm) > 2 * RATE * MAX_SECONDS:
        raise AudioError("Use a clip of 30 seconds or less.")
    if len(pcm) < RATE // 5:
        raise AudioError("Too little audio. Record a full sentence.")
    if not any(pcm):
        raise AudioError("The clip is silent. Check your input and try again.")
    return pcm


def recognize(model, pcm):
    # Keep the file_to_text(wav) interface usable by existing adapters.
    output = BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(pcm)
    output.seek(0)
    return model.file_to_text(output).strip()


class Whisper:
    def __init__(self, model, device="auto", language=None, offline=False):
        import torch
        from transformers import WhisperForConditionalGeneration, WhisperProcessor

        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        if device == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("CUDA is unavailable. Try --device cpu.")
        self.language = language
        self.device = device
        self.processor = WhisperProcessor.from_pretrained(model, local_files_only=offline)
        self.model = WhisperForConditionalGeneration.from_pretrained(
            model, local_files_only=offline
        ).to(device).eval()
        if language and not getattr(self.model.generation_config, "is_multilingual", False):
            raise ValueError("This model is English-only. Omit --language or use a multilingual model.")

    def file_to_text(self, wav):
        import numpy as np
        import torch

        with wave.open(wav) as source:
            audio = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")
        inputs = self.processor(
            audio.astype("float32") / 32768, sampling_rate=RATE,
            return_attention_mask=True, return_tensors="pt",
        ).to(self.device)
        options = {"language": self.language, "task": "transcribe"} if self.language else {}
        with torch.inference_mode():
            result = self.model.generate(**inputs, **options)
        return self.processor.batch_decode(result, skip_special_tokens=True, clean_up_tokenization_spaces=False)[0]


def make_app(asr_model, static_dir=None):
    from flask import Flask, jsonify, request

    app = Flask(__name__, static_folder=str(Path(static_dir or WEBSITE).resolve()), static_url_path="")
    app.config["MAX_CONTENT_LENGTH"] = MAX_BYTES
    busy = Lock()

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.errorhandler(413)
    def too_large(_):
        return jsonify(error="Choose a file up to 16 MiB."), 413

    @app.post("/asr")
    def transcribe():
        received = datetime.now(timezone.utc)
        start = monotonic()
        data = request.get_data(cache=False)
        if not busy.acquire(blocking=False):
            return jsonify(error="The model is busy. Try again in a moment."), 503
        try:
            try:
                pcm = decode(data)
            except AudioError as error:
                return jsonify(error=str(error)), 400
            except RuntimeError as error:
                return jsonify(error=str(error)), 503
            try:
                text = recognize(asr_model, pcm)
            except Exception:
                app.logger.exception("Transcription failed")
                return jsonify(error="Transcription failed. Check the server and try again."), 500
            if not text:
                return jsonify(error="No speech recognized. Try a clearer recording."), 422
            return jsonify(
                result=text, character_count=len("".join(text.split())),
                audio_duration=len(pcm) / (2 * RATE), receive_time=received.isoformat(),
                return_time=datetime.now(timezone.utc).isoformat(),
                transcribe_time=monotonic() - start,
            )
        finally:
            busy.release()

    return app


def main(args=None):
    parser = argparse.ArgumentParser(description="Transcribe short clips or run a local Whisper demo.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Whisper model ID or directory (default: %(default)s)")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--language", help="Multilingual model language, e.g. en or zh (default: detect)")
    parser.add_argument("--local-files-only", action="store_true", help="Use cached or local model files only")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Inspect the sample and dependencies offline")
    mode.add_argument("--transcribe", type=Path, metavar="FILE", help="Print one transcript and exit")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=12380)
    parser.add_argument("--certfile", help="Optional HTTPS certificate")
    parser.add_argument("--keyfile", help="Optional HTTPS private key")
    args = parser.parse_args(args)
    if bool(args.certfile) != bool(args.keyfile):
        parser.error("supply --certfile and --keyfile together")
    if not 1 <= args.port <= 65535:
        parser.error("choose a port between 1 and 65535")
    if args.check:
        from importlib.util import find_spec
        from shutil import which

        try:
            pcm = decode((WEBSITE / "sample.wav").read_bytes())
        except (AudioError, OSError, RuntimeError) as error:
            parser.exit(1, f"Sample check failed: {error}\\n")
        print(f"sample.wav: {len(pcm) / (2 * RATE):.2f} s, {RATE} Hz, mono PCM16 after decoding")
        missing = [name for name in ("flask", "numpy", "torch", "transformers") if not find_spec(name)]
        print("Python modules:", "missing " + ", ".join(missing) if missing else "found")
        print("FFmpeg:", "found" if which("ffmpeg") else "missing (needed for microphone WebM)")
        print("No model loaded, audio sent or transcript generated.")
        if missing:
            parser.exit(1, "Run python -m pip install -r requirements.txt\\n")
        return
    try:
        if args.transcribe:
            with args.transcribe.open("rb") as stream:
                pcm = decode(stream.read(MAX_BYTES + 1))
        print(f"Loading {args.model}...", file=sys.stderr, flush=True)
        model = Whisper(args.model, args.device, args.language, args.local_files_only)
        if args.transcribe:
            text = recognize(model, pcm)
            if not text:
                raise AudioError("No speech recognized. Try a clearer recording.")
            print(text)
            return
        ssl = (args.certfile, args.keyfile) if args.certfile else None
        make_app(model).run(host=args.host, port=args.port, ssl_context=ssl, debug=False, use_reloader=False)
    except ImportError as error:
        parser.exit(1, f"{error}\nInstall the dependencies with python -m pip install -r requirements.txt\n")
    except (AudioError, FileNotFoundError, PermissionError) as error:
        parser.exit(1, f"{error}\n")
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"{error}\nCheck --model, --language, --device and access to model files.\n")


if __name__ == "__main__":
    main()
