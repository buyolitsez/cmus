#!/usr/bin/env python3
"""cmus_b2.refresh() reaches an rclone started with the --rc options of contrib/rclone-b2music.service."""
import os
import re
import subprocess
import sys
import tempfile
import time

contrib = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "contrib")

with tempfile.TemporaryDirectory(dir="/tmp") as home:  # a socket path has to be short
    os.environ["HOME"] = home
    sys.path.insert(0, contrib)
    import cmus_b2

    os.makedirs(cmus_b2.OUT)
    music = os.path.join(home, "music")
    os.makedirs(music)
    with open(os.path.join(contrib, "rclone-b2music.service")) as f:
        rc = re.search(r"--rc .*", f.read()).group().replace("%h", home).split()
    server = subprocess.Popen(["rclone", "serve", "http", music, "--addr", "127.0.0.1:0", "--dir-cache-time", "1h",
                               "--poll-interval", "0", *rc])
    try:
        for _ in range(50):
            if os.path.exists(cmus_b2.RCLONE_SOCKET):
                break
            time.sleep(0.1)

        def listed():
            r = subprocess.run(["rclone", "rc", "--unix-socket", cmus_b2.RCLONE_SOCKET, "vfs/stats"],
                               capture_output=True, text=True, check=True)
            return int(re.search(r'"files": (\d+)', r.stdout).group(1))

        cmus_b2.refresh()
        before = listed()
        open(os.path.join(music, "new.flac"), "w").close()
        assert listed() == before, "the listing is not cached, the test shows nothing"
        cmus_b2.refresh()
        assert listed() == before + 1, "refresh() did not list the new file"
    finally:
        server.terminate()
        server.wait()
