# yt-downloader

Cross-platform media downloader GUI built with Python, PyQt5, and yt-dlp.

<p align="center">
  <img src="images/demo.gif" width="800" alt="yt-downloader demo">
</p>

## Setup

Requires Python >= 3.13 and ffmpeg (for audio conversion).

```sh
git clone https://github.com/RahulSandhu/yt-downloader.git
cd yt-downloader
uv venv --python 3.13.16 --seed
source .venv/bin/activate
uv pip install -r requirements.txt
```

## Usage

Run the application during development:

```sh
make run
```

Equivalent to:

```sh
PYTHONPATH=src .venv/bin/python -m yt_downloader.main
```

Paste a URL (YouTube, Twitter, Instagram, TikTok, etc.), choose audio-only or
video, and click Download.

For audio, Step 2 lets you correct the song name and artist. MusicBrainz tagging
is optional:

1. Click **Lookup in Browser** to search MusicBrainz for the current song and
   artist.
2. Open the matching recording and release, then copy the release URL.
3. Paste the URL into **MusicBrainz (Optional)** and click **Accept**. This
   writes the full release metadata and embeds the cover art into the `m4a`
   file.

In Step 3, pick a destination folder and file name, then click **Save**. Audio
is saved as `m4a`, video as `mp4`. You can skip MusicBrainz and save using only
the manual song name and artist.

Terminal output includes `[musicbrainz]` and `[save]` log lines alongside the
yt-dlp download logs.

Cookies are read from a browser profile to support authenticated downloads.
Override the browser or profile with environment variables (a `.env` in the
project root is also loaded):

```sh
export YT_DOWNLOADER_COOKIES_BROWSER=firefox   # default
export YT_DOWNLOADER_COOKIES_PROFILE=default-release
```

`YT_DOWNLOADER_COOKIES_PROFILE` is optional; when unset, only the browser name
is used.

## Disclaimer

This project is intended for **educational purposes only**. The software is
provided as a demonstration of media-downloading technology and should not be
used to download or distribute copyrighted content without the explicit
permission of the copyright holder. Users are solely responsible for ensuring
their usage complies with all applicable laws and the terms of service of any
website they access. The author assumes no liability for any misuse of this
software.
