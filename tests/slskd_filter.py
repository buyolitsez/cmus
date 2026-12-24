#!/usr/bin/env python3
"""The share filter of contrib/slskd.service: what is left out and what is shared."""
import os
import re

root = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
with open(os.path.join(root, "contrib/slskd.service")) as f:
    text = re.search(r'^Environment="SLSKD_SHARE_FILTER=(.*)"$', f.read(), re.M).group(1).replace("\\\\", "\\")
left_out = re.compile(text).search

music = "/home/me/.cache/b2music-slsk"
for path in ("my", "my/out/a.flac", "copying/default", "unknown/Music Library.musiclibrary",
             "Music Library.musiclibrary/Library.musicdb", "rock/A/1970 - B/notes.md", "rock/A/1970 - B/film.mkv"):
    assert left_out(f"{music}/{path}"), f"shared: {path}"
for path in ("", "/rock", "/rock/My Bloody Valentine/1991 - Loveless/01.flac", "/indie/my/01.mp3", "/pop/Copying/cover.jpg"):
    assert not left_out(music + path), f"left out: {path}"
