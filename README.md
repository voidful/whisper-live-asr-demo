# Whisper Live Demo

Transcribe a short recording on your machine, then try speaking one sentence at a time.
The browser detects pauses with [WeBAD](https://github.com/voidful/WeBAD/tree/master#webad-event-bus-api-solution).
The server runs Whisper after each pause. It does not stream partial words.

[Dependencies](requirements.txt) · [Compose configuration](docker-compose.yml)

## First transcript on CPU

You need Python 3.11 or 3.12, a CPU and an internet connection for installation and the
first model download. The included [3.30-second English sample](website/sample.wav)
needs no microphone, GPU, certificate or FFmpeg. For browser recording and other
formats install FFmpeg on the server and check `ffmpeg -version`.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python app.py --check
python app.py --device cpu --transcribe website/sample.wav
```

On Windows activate with `.venv\Scripts\Activate.ps1` in PowerShell.
`--help` and `--check` work without downloading a model. The latter checks the
sample and module availability only. The last command loads
[openai/whisper-tiny](https://huggingface.co/openai/whisper-tiny) (about 150 MB
of weights). Wait for the sentence on standard output.

> Welcome to the speech recognition demo.

This synthetic example was selected for a clear first run. Expect variations with
other audio or models. To reproduce the clip with eSpeak and FFmpeg, run
`espeak -v en-us -s 148 -w speech.wav "Welcome to the speech recognition demo."`
then `ffmpeg -i speech.wav -ar 16000 -ac 1 -af adelay=150,apad=pad_dur=0.35 demo.wav`.

## Open the web demo

```sh
python app.py --device cpu
```

1. Once the model loads, open [http://127.0.0.1:12380](http://127.0.0.1:12380).
   Use the server URL to open the page. Directly opening the HTML file will not work.
2. Choose **Transcribe sample**. Compare **Transcript** with the sentence above.
   Play the recording if you like. Playback alone sends nothing to the model.
3. For your own file, choose it under **Your recording** and press **Transcribe file**.
   Use up to 30 seconds and 16 MiB. A mono 16 kHz PCM16 WAV works without FFmpeg.
4. To speak, use a recent browser with Web Audio, MediaRecorder and a microphone.
   Choose **Start microphone**, allow access, say “This is a simple test” and pause
   for at least half a second. Watch the level meter. Wait for **Listening again**
   before the next sentence. Audio during processing is skipped.
5. **Stop microphone** releases the input and discards the unfinished clip. A request
   already received by the server may finish. **Copy text** copies all entries.
   **Clear** or refreshing the page removes them. Press Ctrl+C in the terminal to exit.

Each submitted recording goes to the server that serves the page. This demo handles
audio in memory and retains the transcript in the current page. Use it locally with
audio you have permission to process. It has no authentication.

### 中文快速試用

安裝上面的環境後，執行 `python app.py --device cpu`，開啟
[本機頁面](http://127.0.0.1:12380)，按 **Transcribe sample** 就能在 **Transcript**
核對上方的英文範例，不需要先開麥克風。要測中文可用
`python app.py --device cpu --language zh`，說一個短句後停頓，等文字出來再說下一句。
按 **Stop microphone** 關閉收音。短句可能誤判語言或文字，請自行核對。
中文模式下請換自己的中文錄音測試。

## Options and troubleshooting

- **Offline after setup** — run `python app.py --local-files-only --device cpu` with
  the model cached, or pass `--model /path/to/local-whisper-directory`. To use another
  compatible checkpoint, pass its accessible Hugging Face model ID. The default
  detects the language. Set `--language en` or `--language zh` for a multilingual
  model. `--device auto` uses CUDA if available, otherwise CPU.
- **Permission denied or no recording** — use the file or sample controls. For
  [microphone access](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia),
  open the loopback URL or HTTPS and review your browser’s site permissions. A
  second device needs a reachable host and a certificate it trusts. Supply
  `--certfile cert.pem --keyfile key.pem` together only if you have them.
- **Meter moves but no text** — check FFmpeg on the server. Speak closer to the
  mic, pause, and wait. To tune the thresholds, edit
  [audioDetectionConfig.js](website/audioDetectionConfig.js) and reload.
  Continual speech is split after about 27 seconds. Keep sentences short.
- **Busy or timeout** — the demo runs one model request at a time. Wait for it
  to finish and retry a shorter clip. Previous transcripts remain visible.
- **Docker with CPU** — run `docker compose up --build`, then use the same local
  URL. Compose keeps the model cache in a named volume. Stop with `docker compose down`.
  This is a local development demo. Keep the published port on loopback.

## API and offline tests

```sh
curl --data-binary @website/sample.wav -H 'Content-Type: audio/wav' http://127.0.0.1:12380/asr
python -m unittest -v
```

`POST /asr` takes raw audio bytes. JSON includes `result`, `character_count` (excluding
whitespace), `audio_duration` and `transcribe_time` in seconds, plus UTC timestamps.
Failures include `error` and a non-2xx status. The tests use an injected model with
no network downloads. The WebM round trip uses FFmpeg when available.
