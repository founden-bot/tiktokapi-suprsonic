# TikTok video download API for Python, without watermark

`tiktokapi-suprsonic` downloads TikTok videos by link, as MP4 or only the sound as MP3. The file is the stream TikTok's own player plays, which has no watermark. The same
package reads captions, lists a profile's videos and transcribes. It is a Python client of a hosted API, so it works from a server or a serverless
function: no browser to install, no `ms_token`, no cookies, no proxies.

```python
from tiktokapi_suprsonic import TikTokApi

with TikTokApi() as api:
    api.video(url="https://www.tiktok.com/@nasa/video/7720719284049022221").download(output_dir="tiktoks")
```

Coming from [TikTokApi](https://github.com/davidteather/TikTok-Api)? `TikTokApi`, `api.video()` and `api.user()` are here under the same names. That library drives a real
browser, and on servers TikTok often answers it like this, which is what this package is for:

```
TikTokApi.exceptions.EmptyResponseException: TikTok returned an empty response. They are detecting you're a bot
```

Not on Python? The same API takes the link with
[one POST request](https://suprsonic.ai/apis/video-download?utm_source=tiktokapi&utm_medium=readme) from any language.

## Install

```bash
pip install tiktokapi-suprsonic
export SUPRSONIC_API_KEY=omk_...
```

A key comes with **25 free credits** once your email is confirmed (no card, enough for 8 videos or 25 caption or profile lookups): [get a free API key](https://suprsonic.ai/get-api-key?utm_source=tiktokapi&utm_medium=readme).

## Download a TikTok video or fetch captions

```python
from tiktokapi_suprsonic import TikTokApi

with TikTokApi() as api:
    video = api.video(url="https://www.tiktok.com/@nasa/video/7720719284049022221")

    # 1. Read built-in TikTok captions (1 credit, $2/1,000 on prepaid balance; 0 if none)
    caps = video.captions(language="original", times=True)
    print(caps.get("captions"))

    # 2. Download MP4 directly to disk (3 credits) or raw bytes via video.bytes()
    saved = video.download(output_dir="tiktoks")
    print("Saved:", saved)
```

## List a whole TikTok profile's videos (and captions)

```python
from tiktokapi_suprsonic import get_tiktok_profile_videos

videos = get_tiktok_profile_videos("@nasa", max_videos=20)
for v in videos:
    print(v.get("title"), v.get("url"))
```

## Transcribe TikToks that have no captions (or export SRT/WebVTT)

```python
from tiktokapi_suprsonic import transcribe_tiktok, generate_tiktok_subtitles

transcript = transcribe_tiktok("https://www.tiktok.com/@nasa/video/7720719284049022221", by_speaker=True)
print(transcript["text"])

srt = generate_tiktok_subtitles("https://www.tiktok.com/@nasa/video/7720719284049022221", format="srt")
```

## CLI

```bash
# Download MP4 (3 credits)
tiktokapi-suprsonic "https://www.tiktok.com/@nasa/video/7720719284049022221" -o tiktoks

# Read built-in captions with timestamps (1 credit)
tiktokapi-suprsonic "https://www.tiktok.com/@nasa/video/7720719284049022221" --captions original --times

# List recent videos of a profile (1 credit)
tiktokapi-suprsonic @nasa --profile --max-videos 20

# Transcribe directly from audio (3 credits up to 10 min)
tiktokapi-suprsonic "https://www.tiktok.com/@nasa/video/7720719284049022221" --transcribe
```

## Pricing

| Action | Credits | Prepaid balance rate |
|---|---|---|
| Video metadata, built-in captions, or profile listing | 1 credit | **$2 / 1,000** (from $25 balance) |
| Download MP4 video (up to 12 hours) | 3 credits | $33 to $37.50 / 1,000 on packs |
| Download MP3 audio only | 2 credits | $22 to $25 / 1,000 on packs |
| Transcribe audio directly from URL (speaker labels + timestamps) | 3 credits (first 10 min) | +1 cr per extra 2 min |
| Generate SRT or WebVTT subtitles | 2 credits (first 10 min) | +1 cr per extra 2 min |
| Private, deleted, or failed request | **0 credits** | Failed calls are never billed |

25 credits are free on signup, and one-time non-expiring packs start at **$9 for 500 credits** ([see plans and packs](https://suprsonic.ai/plans?utm_source=tiktokapi&utm_medium=readme)). Want to try TikTok captions in your browser without an account first? Use [suprsonic.ai/tiktok-transcript](https://suprsonic.ai/tiktok-transcript?utm_source=tiktokapi&utm_medium=readme).

## Scope and disclaimer

Works on public TikTok videos and profiles (plus YouTube, Instagram Reels, X, and Facebook URLs through the same client). Private or deleted videos are not delivered and cost 0 credits.

Made by [Suprsonic](https://suprsonic.ai?utm_source=tiktokapi&utm_medium=readme), MIT licensed, and not affiliated with TikTok, ByteDance, or the TikTokApi project. Download only content you have the right to use.
