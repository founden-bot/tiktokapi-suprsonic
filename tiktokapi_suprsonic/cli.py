"""Command-line entry point for tiktokapi-suprsonic."""

from __future__ import annotations

import argparse
import json
import sys

from . import TikTokApi, __version__
from .exceptions import TikTokException


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tiktokapi-suprsonic",
        description="Download TikTok videos, read captions, list profiles, or transcribe TikToks on cloud servers without Playwright or ms_token.",
    )
    parser.add_argument("target", help="TikTok video URL, numeric video ID, or @username / profile URL")
    parser.add_argument("-o", "--output", default=".", help="Output directory (default: current directory)")
    parser.add_argument("-q", "--quality", default="720", help="Video quality: 360, 480, 720, 1080, best (default: 720)")
    parser.add_argument("--audio", action="store_true", help="Download MP3 audio only (2 credits)")
    parser.add_argument("--captions", nargs="?", const="original", default=None, help="Fetch captions (default language: original)")
    parser.add_argument("--times", action="store_true", help="Include line-by-line start and end timestamps with --captions")
    parser.add_argument("--profile", action="store_true", help="List recent videos from a TikTok @username or profile URL")
    parser.add_argument("--max-videos", type=int, default=20, help="Max videos to return with --profile (default: 20)")
    parser.add_argument("--transcribe", action="store_true", help="Transcribe spoken audio directly from the URL (3 credits)")
    parser.add_argument("--subtitles", choices=("srt", "vtt"), help="Generate SRT or WebVTT subtitles (2 credits)")
    parser.add_argument("--language", default=None, help="Optional language hint for transcription or subtitles")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    args = parser.parse_args(argv)
    api = TikTokApi()
    try:
        if args.profile or args.target.startswith("@"):
            videos = api.user(args.target).videos(
                count=args.max_videos, captions=args.captions, caption_times=args.times
            )
            print(json.dumps(videos, indent=2))
            return 0
        vid = api.video(url=args.target)
        if args.captions is not None:
            print(json.dumps(vid.captions(language=args.captions, times=args.times), indent=2))
            return 0
        if args.transcribe:
            print(json.dumps(vid.transcribe(by_speaker=True, language=args.language), indent=2))
            return 0
        if args.subtitles:
            print(vid.subtitles(format=args.subtitles, language=args.language))
            return 0
        fmt = "mp3" if args.audio else "mp4"
        saved = vid.download(output_dir=args.output, format=fmt, quality=args.quality)
        print(saved)
        return 0
    except TikTokException as err:
        print(f"error: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
