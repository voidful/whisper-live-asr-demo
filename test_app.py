"""Offline API regression tests. Python and Flask suffice, FFmpeg test is optional."""
from io import BytesIO
import shutil
import struct
import subprocess
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
import wave

import app


def fixture(seconds=1, amplitude=42):
    data = BytesIO()
    with wave.open(data, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(app.RATE)
        wav.writeframes(struct.pack("<h", amplitude) * int(seconds * app.RATE))
    return data.getvalue()


class ApiTests(TestCase):
    def setUp(self):
        self.model = Mock()
        self.model.file_to_text.return_value = "  一 二 A\n"
        self.server = app.make_app(self.model)
        self.server.testing = True
        self.client = self.server.test_client()

    def post(self, data):
        return self.client.post("/asr", data=data, content_type="application/octet-stream")

    def test_localhost_and_bundled_sample(self):
        with self.client.get("/") as page:
            self.assertEqual(page.status_code, 200)
            self.assertIn(b"Transcribe sample", page.data)
        with self.client.get("/sample.wav") as sample:
            self.assertEqual(sample.status_code, 200)
            self.assertGreater(len(app.decode(sample.data)), app.RATE * 2)
        self.model.file_to_text.assert_not_called()

    def test_json_and_wav_interface(self):
        with patch("app.subprocess.run") as ffmpeg:
            result = self.post(fixture())
            ffmpeg.assert_not_called()
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["audio_duration"], 1)
        self.assertEqual(result.json["result"], "一 二 A")
        self.assertEqual(result.json["character_count"], 3)
        wav = self.model.file_to_text.call_args.args[0]
        self.assertEqual(wav.read(), fixture())

    def test_invalid_input_never_reaches_model(self):
        for clip in (b"", fixture(.02), fixture(1, 0), fixture(31), fixture()[:-12]):
            with self.subTest(size=len(clip)):
                result = self.post(clip)
                self.assertEqual(result.status_code, 400)
                self.assertTrue(result.json["error"])
        self.model.file_to_text.assert_not_called()

    def test_largest_duration(self):
        self.assertEqual(self.post(fixture(30)).status_code, 200)

    def test_size_limit(self):
        self.server.config["MAX_CONTENT_LENGTH"] = 50
        self.assertEqual(self.post(fixture()).status_code, 413)
        self.model.file_to_text.assert_not_called()

    def test_bad_encoding_and_unavailable_decoder(self):
        for failure, code in [(FileNotFoundError(), 503),
                              (subprocess.CalledProcessError(1, "ffmpeg"), 400),
                              (subprocess.TimeoutExpired("ffmpeg", 20), 400)]:
            with patch("app.subprocess.run", side_effect=failure):
                result = self.post(b"bad")
            self.assertEqual(result.status_code, code)
            self.assertIn("error", result.json)
        self.assertEqual(self.post(fixture()).status_code, 200)

    def test_retry_after_failure_and_no_text(self):
        self.model.file_to_text.side_effect = [RuntimeError("private diagnostic"), " ", "ok"]
        with self.assertLogs(self.server.logger, level="ERROR"):
            result = self.post(fixture())
        self.assertEqual(result.status_code, 500)
        self.assertNotIn("private diagnostic", result.json["error"])
        self.assertEqual(self.post(fixture()).status_code, 422)
        self.assertEqual(self.post(fixture()).json["result"], "ok")

    def test_concurrent_clients_get_busy_then_recover(self):
        def nested(_):
            self.assertEqual(self.post(fixture()).status_code, 503)
            return "complete"

        self.model.file_to_text.side_effect = nested
        self.assertEqual(self.post(fixture()).json["result"], "complete")
        self.model.file_to_text.side_effect = None
        self.assertEqual(self.post(fixture()).status_code, 200)

    @skipUnless(shutil.which("ffmpeg"), "requires FFmpeg")
    def test_webm(self):
        encoded = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-i", str(app.WEBSITE / "sample.wav"),
             "-f", "webm", "-c:a", "libopus", "pipe:1"], check=True, stdout=subprocess.PIPE
        ).stdout
        result = self.post(encoded)
        self.assertEqual(result.status_code, 200)
        self.assertAlmostEqual(result.json["audio_duration"], 3.3, delta=.1)
