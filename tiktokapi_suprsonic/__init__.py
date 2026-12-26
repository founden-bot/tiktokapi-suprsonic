"""Cloud-ready Python TikTok video, captions, profile, and transcription client backed by Suprsonic (https://suprsonic.ai).

Standard TikTok scrapers require headless Chromium (Playwright), rotating `ms_token` cookies, and residential proxies,
and fail on cloud servers with `EmptyResponseException: TikTok returned an empty response`. This package keeps a clean
`TikTokApi` / `api.video()` / `api.user()` surface with zero browser dependencies, zero cookies, and zero proxies.

Set `SUPRSONIC_API_KEY` from https://suprsonic.ai/get-api-key (25 free credits, no credit card required).
"""

from __future__ import annotations

import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from . import exceptions
from .exceptions import (
    ConnectionException,
    EmptyResponseException,
    InsufficientCredits,
    NoKey,
    NotReady,
    TikTokException,
)

__version__ = "0.1.4"
__all__ = [
    "TikTokApi",
    "User",
    "Video",
    "download_tiktok",
    "generate_tiktok_subtitles",
    "get_tiktok_captions",
    "get_tiktok_profile_videos",
    "normalize_tiktok_profile_url",
    "normalize_tiktok_video_url",
    "transcribe_tiktok",
    "exceptions",
]

DEFAULT_BASE_URL = "https://suprsonic.ai"
KEY_PAGE = "https://suprsonic.ai/get-api-key?utm_source=tiktokapi&utm_medium=package"
PACK_PAGE = "https://suprsonic.ai/app/api?buy_pack=starter_500&utm_source=tiktokapi&utm_medium=package"
LONGEST_WAIT = 20 * 60
CHUNK = 1024 * 1024

_VIDEO_ID_RE = re.compile(r"/video/(\d+)")
_DIGITS_RE = re.compile(r"^\d{8,30}$")


def normalize_tiktok_video_url(url_or_id: str) -> str:
    """Normalize a TikTok URL or numeric video ID into a full URL."""
    raw = (url_or_id or "").strip()
    if not raw:
        raise ValueError("url_or_id must not be empty")
    if raw.startswith(("http://", "https://")):
        return raw
    if _DIGITS_RE.match(raw):
        return f"https://www.tiktok.com/@tiktok/video/{raw}"
    raise ValueError(f"Unrecognized TikTok video URL or ID: {raw!r}")


def normalize_tiktok_profile_url(username_or_url: str) -> str:
    """Normalize a TikTok @handle, username, or profile URL into https://www.tiktok.com/@<handle>."""
    raw = (username_or_url or "").strip()
    if not raw:
        raise ValueError("username_or_url must not be empty")
    if raw.startswith(("http://", "https://")):
        return raw
    handle = raw.lstrip("@").strip("/")
    if not handle or "/" in handle:
        raise ValueError(f"Unrecognized TikTok username or profile URL: {raw!r}")
    return f"https://www.tiktok.com/@{handle}"


def _video_slug(url: str) -> str:
    match = _VIDEO_ID_RE.search(url)
    if match:
        return match.group(1)
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", url.split("?")[0].rstrip("/").split("/")[-1])
    return (cleaned[:48] or "tiktok").strip("_")


def _stream_download(url: str, timeout: float = 60.0) -> Iterator[bytes]:
    pos, total, breaks = 0, 0, 0
    while True:
        headers = {"Range": f"bytes={pos}-"} if pos else {}
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if not total:
                    cl = resp.headers.get("Content-Length")
                    total = int(cl) if cl and cl.isdigit() else 0
                while chunk := resp.read(CHUNK):
                    pos += len(chunk)
                    breaks = 0
                    yield chunk
            if not total or pos >= total:
                return
            raise ConnectionError(f"Download ended early at {pos} of {total} bytes")
        except (OSError, http.client.HTTPException) as err:
            breaks += 1
            if breaks > 5:
                raise ConnectionException(f"Could not download media file to completion: {err}") from err
            time.sleep(breaks)


@dataclass
class _Client:
    api_key: str | None = None
    base_url: str = DEFAULT_BASE_URL
    timeout: float = 180.0
    max_wait_seconds: float = LONGEST_WAIT

    def resolve_key(self) -> str:
        saved = ""
        try:
            root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
            saved = (root / "suprsonic" / "key").read_text(encoding="utf-8").strip()
        except (OSError, ValueError, RuntimeError):
            saved = ""
        key = (self.api_key or os.environ.get("SUPRSONIC_API_KEY") or saved).strip()
        if not key:
            raise NoKey(
                f"tiktokapi-suprsonic needs an API key: run `uvx suprsonic login` (saves ~/.config/suprsonic/key), "
                f"set SUPRSONIC_API_KEY, or pass api_key=... (25 free credits at {KEY_PAGE}, no credit card required)"
            )
        return key

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        key = self.resolve_key()
        url = f"{self.base_url.rstrip('/')}{path}"
        until = time.monotonic() + self.max_wait_seconds
        failures = 0
        payload = dict(body)

        while True:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                    "User-Agent": f"tiktokapi-suprsonic/{__version__}",
                },
                method="POST",
            )
            try:
                try:
                    with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                        answer = json.load(resp)
                except urllib.error.HTTPError as err:
                    with err:
                        raw = err.read().decode("utf-8", "ignore")
                        try:
                            answer = json.loads(raw)
                        except ValueError:
                            answer = {"success": False, "error": {"status": err.code, "detail": raw or str(err)}}
            except (OSError, ValueError, http.client.HTTPException) as err:
                failures += 1
                if failures > 3:
                    raise ConnectionException(f"Suprsonic could not be reached: {err}") from err
                time.sleep(2 * failures)
                continue

            data = answer.get("data") or {}
            error = answer.get("error") or {}
            if answer.get("success") and data.get("status") != "processing":
                return {**data, "credits_used": answer.get("credits_used") or 0}

            if answer.get("success"):
                pause = float(data.get("retry_after_seconds") or 15)
                if data.get("job_id"):
                    payload = {"job_id": data["job_id"]}
            elif error.get("status") == 429:
                pause = float(error.get("retry_after_seconds") or 60)
            else:
                self._raise_error(error)

            if time.monotonic() + pause > until:
                raise NotReady(
                    "Suprsonic did not finish the TikTok job within the wait window. "
                    "Retry the same URL: finished jobs are kept for you and billed once."
                )
            time.sleep(pause)

    @staticmethod
    def _raise_error(error: dict[str, Any]) -> None:
        status = error.get("status")
        detail = " ".join(str(error.get("detail") or error.get("title") or "Request failed").split())
        payment_url = error.get("payment_url")
        if status == 402:
            link = payment_url or PACK_PAGE
            msg = detail if link in detail else f"{detail} Top up non-expiring credits ($9 for 500 credits): {link}"
            raise InsufficientCredits(msg, status=402, payment_url=link)
        if status in (401, 403):
            raise EmptyResponseException(f"Suprsonic refused the API key: {detail}", status=status)
        raise EmptyResponseException(
            f"Suprsonic could not deliver this TikTok media (0 credits charged): {detail}",
            status=status,
            payment_url=payment_url,
        )


class Video:
    """Represents a single TikTok video (or YouTube/Instagram/X/Facebook URL)."""

    def __init__(self, client: _Client, url: str):
        self._client = client
        self.url = normalize_tiktok_video_url(url)
        self.id = _video_slug(self.url)

    def info(self, *, captions: str | None = None, caption_times: bool = False) -> dict[str, Any]:
        """Fetch video metadata and optional TikTok captions (1 credit; 0 if captions requested and none exist)."""
        body: dict[str, Any] = {"url": self.url}
        if captions:
            body["captions"] = captions
        if caption_times:
            body["caption_times"] = True
        return self._client.post("/v1/video/info", body)

    def captions(self, *, language: str = "original", times: bool = False) -> dict[str, Any]:
        """Fetch a TikTok video's own captions (1 credit, or $2/1,000 from a prepaid balance; 0 if unavailable)."""
        return self.info(captions=language, caption_times=times)

    def bytes(self, *, format: str = "mp4", quality: str = "720") -> bytes:
        """Download the TikTok video as MP4 (3 credits) or MP3 audio (2 credits) and return raw bytes."""
        body: dict[str, Any] = {"url": self.url, "format": format}
        if format != "mp3":
            body["quality"] = quality
        result = self._client.post("/v1/video/download", body)
        download_url = result.get("download_url")
        if not download_url:
            raise EmptyResponseException("Suprsonic returned no download_url for this TikTok")
        return b"".join(_stream_download(str(download_url), timeout=min(self._client.timeout, 120.0)))

    def download(
        self,
        output_dir: str | Path = ".",
        *,
        filename: str | None = None,
        format: str = "mp4",
        quality: str = "720",
    ) -> Path:
        """Download the TikTok video directly to disk as MP4 (3 credits) or MP3 (2 credits)."""
        body: dict[str, Any] = {"url": self.url, "format": format}
        if format != "mp3":
            body["quality"] = quality
        result = self._client.post("/v1/video/download", body)
        download_url = result.get("download_url")
        if not download_url:
            raise EmptyResponseException("Suprsonic returned no download_url for this TikTok")
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        ext = "mp3" if format == "mp3" else "mp4"
        stem = Path(filename).stem if filename else self.id
        out_path = out_dir / f"{stem}.{ext}"
        with out_path.open("wb") as fh:
            for chunk in _stream_download(str(download_url), timeout=min(self._client.timeout, 120.0)):
                fh.write(chunk)
        return out_path

    def transcribe(self, *, by_speaker: bool = True, language: str | None = None) -> dict[str, Any]:
        """Transcribe spoken audio directly from the TikTok URL even when no captions exist (3 credits up to 10 min)."""
        body: dict[str, Any] = {"audio_url": self.url, "by_speaker": by_speaker}
        if language:
            body["language"] = language
        return self._client.post("/v1/audio/transcribe", body)

    def subtitles(self, *, format: str = "srt", language: str | None = None) -> str:
        """Generate SRT or WebVTT subtitles directly from the TikTok URL (2 credits up to 10 min)."""
        body: dict[str, Any] = {"audio_url": self.url, "format": format}
        if language:
            body["language"] = language
        result = self._client.post("/v1/subtitles/generate", body)
        return str(result.get("subtitle_content") or result.get("subtitles") or "")


class User:
    """Represents a public TikTok profile."""

    def __init__(self, client: _Client, username_or_url: str):
        self._client = client
        self.url = normalize_tiktok_profile_url(username_or_url)
        self.username = self.url.rstrip("/").split("/@")[-1]

    def videos(
        self,
        *,
        count: int = 20,
        captions: str | None = None,
        caption_times: bool = False,
    ) -> list[dict[str, Any]]:
        """List recent public videos from a TikTok profile (1 credit), with optional captions."""
        body: dict[str, Any] = {"url": self.url, "max_videos": count}
        if captions:
            body["captions"] = captions
        if caption_times:
            body["caption_times"] = True
        result = self._client.post("/v1/video/info", body)
        videos = result.get("videos")
        return list(videos) if isinstance(videos, list) else [result]


class TikTokApi:
    """Cloud-ready TikTokApi-style client powered by Suprsonic (no Playwright, no ms_token, no proxies)."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 180.0,
    ):
        self._client = _Client(api_key=api_key, base_url=base_url, timeout=timeout)

    def __enter__(self) -> TikTokApi:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    async def __aenter__(self) -> TikTokApi:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    def video(self, *, url: str | None = None, id: str | None = None) -> Video:
        target = url or id
        if not target:
            raise ValueError("Pass url=... or id=...")
        return Video(self._client, target)

    def user(self, username: str) -> User:
        return User(self._client, username)


def download_tiktok(
    url_or_id: str,
    *,
    output_dir: str | Path = ".",
    filename: str | None = None,
    format: str = "mp4",
    quality: str = "720",
    api_key: str | None = None,
) -> Path:
    """One-call helper to download a TikTok video as MP4 (3 credits) or MP3 (2 credits)."""
    return TikTokApi(api_key=api_key).video(url=url_or_id).download(
        output_dir=output_dir, filename=filename, format=format, quality=quality
    )


def get_tiktok_captions(
    url_or_id: str,
    *,
    language: str = "original",
    times: bool = False,
    api_key: str | None = None,
) -> dict[str, Any]:
    """One-call helper to fetch a TikTok video's captions (1 credit, or $2/1,000 from a prepaid balance)."""
    return TikTokApi(api_key=api_key).video(url=url_or_id).captions(language=language, times=times)


def get_tiktok_profile_videos(
    username_or_url: str,
    *,
    max_videos: int = 20,
    captions: str | None = None,
    caption_times: bool = False,
    api_key: str | None = None,
) -> list[dict[str, Any]]:
    """One-call helper to list videos from a public TikTok profile (1 credit)."""
    return TikTokApi(api_key=api_key).user(username_or_url).videos(
        count=max_videos, captions=captions, caption_times=caption_times
    )


def transcribe_tiktok(
    url_or_id: str,
    *,
    by_speaker: bool = True,
    language: str | None = None,
    api_key: str | None = None,
) -> dict[str, Any]:
    """One-call helper to transcribe what is spoken in a TikTok directly from its URL (3 credits up to 10 min)."""
    return TikTokApi(api_key=api_key).video(url=url_or_id).transcribe(by_speaker=by_speaker, language=language)


def generate_tiktok_subtitles(
    url_or_id: str,
    *,
    format: str = "srt",
    language: str | None = None,
    api_key: str | None = None,
) -> str:
    """One-call helper to generate SRT or WebVTT subtitles directly from a TikTok URL (2 credits up to 10 min)."""
    return TikTokApi(api_key=api_key).video(url=url_or_id).subtitles(format=format, language=language)
