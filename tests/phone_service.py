#!/usr/bin/env python3
"""contrib/cmus-b2-add --serve answers the addresses in PHONE_IP and nobody else."""
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

script = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "contrib", "cmus-b2-add")


def status(port, headers={}):
    for _ in range(100):
        try:
            return urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/jobs", headers=headers)).status
        except urllib.error.HTTPError as e:
            return e.code
        except urllib.error.URLError:  # not listening yet
            time.sleep(0.1)


def serve(phones, *requests):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = subprocess.Popen([sys.executable, "-B", script, "--serve", str(port)], stderr=subprocess.DEVNULL,
                              env={**os.environ, "HOME": home, "PYTHONPATH": home, "PHONE_IP": phones})
    try:
        return [status(port, h) for h in requests]
    finally:
        server.terminate()
        server.wait()


with tempfile.TemporaryDirectory() as home:
    for module in ("anthropic", "libtorrent"):  # not needed here
        open(os.path.join(home, module + ".py"), "w").close()
    assert serve("100.64.0.1 127.0.0.1", {}, {"Origin": "http://example.com"}) == [200, 403]
    assert serve("100.64.0.1", {}) == [403]
