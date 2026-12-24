"""Unit tests for tiktokapi-suprsonic."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import tiktokapi_suprsonic as tt
from tiktokapi_suprsonic.cli import main as cli_main
from tiktokapi_suprsonic.exceptions import EmptyResponseException, InsufficientCredits, NoKey


class _FakeResponse:
    def __init__(self, body: bytes, headers: dict[str, str] | None = None):
        self._buf = io.BytesIO(body)
        self.headers = headers or {"Content-Length": str(len(body))}

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


class TikTokApiSuprsonicTests(unittest.TestCase):
    def test_url_normalization(self) -> None:
        self.assertEqual(
            tt.normalize_tiktok_video_url("7720719284049022221"),
            "https://www.tiktok.com/@tiktok/video/7720719284049022221",
        )
        self.assertEqual(
            tt.normalize_tiktok_profile_url("@nasa"),
            "https://www.tiktok.com/@nasa",
        )
        self.assertEqual(
            tt.normalize_tiktok_profile_url("nasa"),
            "https://www.tiktok.com/@nasa",
        )

    def test_missing_key_raises_no_key(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            api = tt.TikTokApi()
            with self.assertRaises(NoKey) as ctx:
                api._client.resolve_key()
            self.assertIn("suprsonic.ai/get-api-key", str(ctx.exception))

    def test_video_captions_download_bytes_and_profile(self) -> None:
        mp4 = b"\x00\x00\x00\x18ftypmp42TIKTOK"

        def fake_urlopen(req, timeout=None):  # type: ignore[no-untyped-def]
            if req.full_url.endswith("/v1/video/info"):
                body = json.loads(req.data.decode())
                if body["url"].endswith("/@nasa"):
                    return _FakeResponse(
                        json.dumps(
                            {
                                "success": True,
                                "credits_used": 1,
                                "data": {"videos": [{"title": "Clip 1", "url": "https://www.tiktok.com/@nasa/video/1"}]},
                            }
                        ).encode()
                    )
                return _FakeResponse(
                    json.dumps(
                        {
                            "success": True,
                            "credits_used": 1,
                            "data": {"title": "NASA Minute", "captions": "Hello space", "caption_lines": [{"start": 0, "text": "Hello space"}]},
                        }
                    ).encode()
                )
            if req.full_url.endswith("/v1/video/download"):
                return _FakeResponse(
                    json.dumps(
                        {"success": True, "credits_used": 3, "data": {"status": "completed", "download_url": "https://cdn.example/tk.mp4"}}
                    ).encode()
                )
            if req.full_url == "https://cdn.example/tk.mp4":
                return _FakeResponse(mp4)
            raise AssertionError(req.full_url)

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            with tt.TikTokApi(api_key="omk_test_key") as api:
                vid = api.video(url="https://www.tiktok.com/@nasa/video/7720719284049022221")
                caps = vid.captions(language="original", times=True)
                self.assertEqual(caps["captions"], "Hello space")
                self.assertEqual(vid.bytes(), mp4)
                with tempfile.TemporaryDirectory() as tmp:
                    out = vid.download(output_dir=tmp)
                    self.assertEqual(out, Path(tmp) / "7720719284049022221.mp4")
                    self.assertEqual(out.read_bytes(), mp4)
                vids = api.user("@nasa").videos(count=5)
                self.assertEqual(len(vids), 1)
                self.assertEqual(vids[0]["title"], "Clip 1")

    def test_transcribe_subtitles_and_errors(self) -> None:
        def fake_urlopen(req, timeout=None):  # type: ignore[no-untyped-def]
            if req.full_url.endswith("/v1/audio/transcribe"):
                return _FakeResponse(json.dumps({"success": True, "credits_used": 3, "data": {"text": "Spoken words"}}).encode())
            if req.full_url.endswith("/v1/subtitles/generate"):
                return _FakeResponse(json.dumps({"success": True, "credits_used": 2, "data": {"subtitle_content": "WEBVTT\n\n00:00.000 --> 00:02.000\nHi"}}).encode())
            raise AssertionError(req.full_url)

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            self.assertEqual(tt.transcribe_tiktok("7720719284049022221", api_key="omk_test_key")["text"], "Spoken words")
            self.assertIn("WEBVTT", tt.generate_tiktok_subtitles("7720719284049022221", format="vtt", api_key="omk_test_key"))

        err_402 = io.BytesIO(json.dumps({"success": False, "error": {"status": 402, "detail": "No credits", "payment_url": "https://suprsonic.ai/pay"}}).encode())
        http_402 = tt.urllib.error.HTTPError("https://suprsonic.ai/v1/video/info", 402, "Payment Required", {}, err_402)  # type: ignore[arg-type]
        with mock.patch("urllib.request.urlopen", side_effect=http_402):
            with self.assertRaises(InsufficientCredits):
                tt.get_tiktok_captions("7720719284049022221", api_key="omk_test_key")

        err_422 = io.BytesIO(json.dumps({"success": False, "error": {"status": 422, "detail": "Private video"}}).encode())
        http_422 = tt.urllib.error.HTTPError("https://suprsonic.ai/v1/video/info", 422, "Unprocessable", {}, err_422)  # type: ignore[arg-type]
        with mock.patch("urllib.request.urlopen", side_effect=http_422):
            with self.assertRaises(EmptyResponseException):
                tt.get_tiktok_captions("7720719284049022221", api_key="omk_test_key")

    def test_cli_profile(self) -> None:
        def fake_urlopen(req, timeout=None):  # type: ignore[no-untyped-def]
            return _FakeResponse(json.dumps({"success": True, "credits_used": 1, "data": {"videos": [{"title": "Demo"}]}}).encode())

        with mock.patch.dict(os.environ, {"SUPRSONIC_API_KEY": "omk_test_key"}), mock.patch(
            "urllib.request.urlopen", side_effect=fake_urlopen
        ):
            buf = io.StringIO()
            with mock.patch("sys.stdout", buf):
                rc = cli_main(["@nasa", "--profile", "--max-videos", "5"])
            self.assertEqual(rc, 0)
            self.assertIn("Demo", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
