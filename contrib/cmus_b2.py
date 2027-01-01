"""Helpers shared by the cmus-b2-* scripts: cmus-remote, the bucket and the catalog as contrib/cmus-b2 adds it."""
import base64
import curses
import difflib
import fcntl
import glob
import gzip
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

REMOTE = "b2music:buyolitsez-music"
OUT = os.path.expanduser("~/.cache/cmus-b2")
RCLONE_SOCKET = os.path.join(OUT, "rclone.sock")  # of the ~/b2music mount, see rclone-b2music.service
JOBS = os.path.join(OUT, "jobs")  # a folder per background download of cmus-b2-add: job.json, pid, status, log, partial


def cmus(*cmd):
    return subprocess.run(["cmus-remote", *cmd], capture_output=True, text=True).stdout


# B2 sign-in kept between runs: rclone signs in anew on each call, 2 of its 2.5 s per read
AUTH = os.path.join(OUT, "b2-auth.json")


def b2_auth(fresh=False):
    """The API and download URLs, the token and the bucket id, from the key of the rclone remote;
    None when rclone keeps no plain key."""
    if not fresh:
        try:
            with open(AUTH) as f:
                auth = json.load(f)
            if "api" in auth:
                return auth
        except (FileNotFoundError, ValueError):
            pass
    r = subprocess.run(["rclone", "config", "dump"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    conf = json.loads(r.stdout).get(REMOTE.split(":")[0], {}) if r.returncode == 0 else {}
    if conf.get("type") != "b2" or not conf.get("account") or not conf.get("key"):
        return None
    req = urllib.request.Request("https://api.backblazeb2.com/b2api/v2/b2_authorize_account", headers={
        "Authorization": "Basic " + base64.b64encode(f"{conf['account']}:{conf['key']}".encode()).decode()})
    with urllib.request.urlopen(req, timeout=15) as resp:
        a = json.load(resp)
    auth = {"url": a["downloadUrl"], "api": a["apiUrl"], "token": a["authorizationToken"]}
    name = REMOTE.split(":", 1)[1]
    auth["bucket"] = a.get("allowed", {}).get("bucketId") or next(
        b["bucketId"] for b in b2_api(auth, "b2_list_buckets", {"accountId": a["accountId"], "bucketName": name})["buckets"])
    save_auth(auth)
    return auth


def save_auth(auth):
    with open(os.open(AUTH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(auth, f)


def b2_api(auth, call, body, timeout=3):
    req = urllib.request.Request(f"{auth['api']}/b2api/v2/{call}", json.dumps(body).encode(), {"Authorization": auth["token"]})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def b2_read(name, file_id=None, timeout=3):
    """(data, file id) of a file of the bucket, or of its version file_id; (None, None) when there is no such file, None
    without a kept sign-in. A short timeout suits a read done again soon."""
    for fresh in (False, True):
        auth = b2_auth(fresh)
        if not auth:
            return None
        path = f"b2api/v2/b2_download_file_by_id?fileId={file_id}" if file_id else f"file/{REMOTE.split(':', 1)[1]}/{urllib.parse.quote(name)}"
        req = urllib.request.Request(f"{auth['url']}/{path}", headers={"Authorization": auth["token"], "Cache-Control": "no-cache"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read(), resp.headers["x-bz-file-id"]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None, None
            if e.code != 401 or fresh:
                raise


def b2_sha1(name):
    """The SHA-1 of a file of the bucket, without downloading it; None without a kept sign-in."""
    for fresh in (False, True):
        auth = b2_auth(fresh)
        if not auth:
            return None
        req = urllib.request.Request(f"{auth['url']}/file/{REMOTE.split(':', 1)[1]}/{urllib.parse.quote(name)}",
                                     method="HEAD", headers={"Authorization": auth["token"]})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.headers["x-bz-content-sha1"]
        except urllib.error.HTTPError as e:
            if e.code != 401 or fresh:
                raise


# CMUS_B2_DEVICE: both computers on one machine, in the handoff tests of b2-player
DEVICE = os.environ.get("CMUS_B2_DEVICE") or ("mac" if sys.platform == "darwin" else "arch")
# where the server for signals between the players is, {"url", "topic", "token"}: kept by cmus-b2-now --watch from state/signal.json
SIGNAL = os.path.join(OUT, "signal.json")
CONNECTED = os.path.join(OUT, "signals.lock")  # locked by the watcher while it hears the others there


def signal_request(path, data=None):
    with open(SIGNAL) as f:
        s = json.load(f)
    return urllib.request.Request(f"{s['url']}/{s['topic']}{path}", data, {"Authorization": f"Bearer {s['token']}"})


def tell(**message):
    """Tells the other players at once: file="state/..." was written, or stop="phone", which stops as this computer plays."""
    for again in (True, False):
        try:
            urllib.request.urlopen(signal_request("", json.dumps({"by": DEVICE, **message}).encode()), timeout=3).close()
            return
        except (FileNotFoundError, ValueError):
            return  # no server: they look in the bucket from time to time
        except OSError:
            if again:
                time.sleep(1)


def connected():
    """Whether the watcher here is told what changes, so that nobody needs to look in the bucket for it."""
    try:
        with open(CONNECTED) as f:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except FileNotFoundError:
        pass
    return False


def b2_write(name, data, timeout=3, say=True):
    """Writes a file with the kept sign-in and upload URL and returns its file id, None without a sign-in.
    A refused upload URL (expired, or the pod busy) is asked for anew."""
    for attempt in range(3):
        auth = b2_auth(attempt == 2)
        if not auth:
            return None
        try:
            if "upload" not in auth:
                up = b2_api(auth, "b2_get_upload_url", {"bucketId": auth["bucket"]}, timeout)
                auth["upload"] = [up["uploadUrl"], up["authorizationToken"]]
                save_auth(auth)
            url, token = auth["upload"]
            req = urllib.request.Request(url, data, {
                "Authorization": token, "X-Bz-File-Name": urllib.parse.quote(name),
                "Content-Type": "b2/x-auto", "X-Bz-Content-Sha1": hashlib.sha1(data).hexdigest()})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                file_id = json.load(resp)["fileId"]
            if say:
                tell(file=name)
            return file_id
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code not in (401, 408, 500, 503):
                raise
            auth.pop("upload", None)
            save_auth(auth)
            if attempt == 2:
                raise


def b2_delete_version(name, file_id):
    b2_api(b2_auth(), "b2_delete_file_version", {"fileName": name, "fileId": file_id})


def replaced(name, file_id):
    """The version of a file that the version file_id replaced: its file id, None when there was no file."""
    versions = b2_api(b2_auth(), "b2_list_file_versions", {
        "bucketId": b2_auth()["bucket"], "startFileName": name, "prefix": name, "maxFileCount": 100}, 60)["files"]
    ids = [v["fileId"] if v["action"] == "upload" else None for v in versions if v["fileName"] == name]
    return next(iter(ids[ids.index(file_id) + 1:]), None)


def edit(name, change, remote=REMOTE, say=True):
    """Rewrites a file of the bucket's state/ as change(data) gives it and returns what is there then; data is None when there
    is no file, and so is the result to leave the file alone. The phone and the other computer write these files too, and B2
    has no write on a condition. So the write is followed by a look at the version it replaced: if that is not the one read,
    another device wrote in between, and the change is made again on what it wrote. remote: another bucket, for a test.
    say: False when the other players are not to look yet, as more files that go with this one change."""
    got = b2_read(name, timeout=60) if remote == REMOTE else None
    if not got:
        # a missing file gives empty output; a failed read must not pass for one, or all that was there is lost
        data = subprocess.run(["rclone", "cat", f"{remote}/{name}"], capture_output=True, check=True).stdout or None
        new = change(data)
        if new is None or new == data:
            return data
        subprocess.run(["rclone", "rcat", f"{remote}/{name}"], input=new, check=True)
        if say:
            tell(file=name)
        return new
    data, read = got
    there = data
    while True:
        # nothing to change: on a second round what the other device wrote goes back over the write here
        new = change(data)
        if new is None:
            new = data
        if new is None or new == there:
            return there
        there, written = new, b2_write(name, new, 60, say)
        before = replaced(name, written)
        if before == read:
            return there
        data, read = b2_read(name, before, 60)[0] if before else None, written


def refresh(*args):
    """Lists directories of the bucket mount again, which keeps its listings a year (see rclone-b2music.service);
    returns whether it did."""
    r = subprocess.run(["rclone", "rc", "--unix-socket", RCLONE_SOCKET, "vfs/refresh", *args], capture_output=True, text=True)
    return r.returncode == 0 and set(json.loads(r.stdout)["result"].values()) == {"OK"}


def query():
    """cmus-remote -Q as a dict: status, file, position, and the options as "set <name>"."""
    q = {}
    for line in cmus("-Q").splitlines():
        if line.startswith("set "):
            k, _, v = line[4:].partition(" ")
            k = "set " + k
        else:
            k, _, v = line.partition(" ")
        q[k] = v
    return q


def option(name):
    """A cmus option, or "" when cmus is not running."""
    return query().get("set " + name, "")


def size(n):
    return f"{n / 2**30:.1f} GB" if n >= 2**30 else f"{n / 2**20:.0f} MB"


def clean(s):
    """As contrib/cmus-b2 writes tags and names."""
    return " ".join(str(s).split())


def catalog_tracks():
    """(id, cmus key, track, album) for every catalog track; the key is the bucket path,
    or (album dir, track number) for a CUE track, as contrib/cmus-b2 adds them."""
    with gzip.open(os.path.join(OUT, "catalog.json.gz"), "rt", encoding="utf-8") as f:
        catalog = json.load(f)
    for al in catalog["albums"]:
        for t in al["tracks"]:
            path = t["path"]
            if "start" in t:
                yield f"{path}#{float(t['start'])}", (os.path.dirname(path), t.get("track")), t, al
            else:
                yield path, path, t, al


def in_library(folder):
    """Whether folder, relative to the music library, is a plain path inside it."""
    return not {"", ".", ".."} & set(folder.split("/"))


def key_of(filename, roots):
    """The catalog key of a cmus file under one of roots (bucket_dir, download_dir), else None."""
    cue = filename.startswith("cue://")
    if cue:
        filename, n = filename[len("cue://"):].rsplit("/", 1)
    for root in roots:
        if root and filename.startswith(root.rstrip("/") + "/"):
            rel = os.path.relpath(filename, root)
            return (os.path.dirname(rel), int(n)) if cue else rel
    return None


def cue_files(cue):
    """The audio files a .cue file refers to and the .cue file itself, last,
    as cmus counts the track downloaded once the .cue file is there."""
    d = os.path.dirname(cue)
    with open(cue, encoding="utf-8", errors="replace") as f:
        names = re.findall(r'^\s*FILE\s+"(.+?)"', f.read(), re.M)
    files = []
    for n in names:
        # a .cue often names the .wav it was ripped to while the folder has the .flac
        if not os.path.exists(os.path.join(d, n)):
            stem = os.path.splitext(n)[0]
            n = next((x for x in sorted(os.listdir(d)) if os.path.splitext(x)[0] == stem and not x.endswith(".cue")), n)
        files.append(os.path.join(d, n))
    return files + [cue]


def trash(path):
    subprocess.run(["trash", path] if sys.platform == "darwin" else ["gio", "trash", path], check=True)


def picard(paths):
    """Open paths (files or folders) in a new MusicBrainz Picard window and wait until it is closed. Returns whether
    it opened. Over ssh the window opens on the screen of this computer."""
    print("Picard is open: save the tags there (Ctrl+S) and close it to go on.")
    env = dict(os.environ)
    if sys.platform != "darwin" and not {"DISPLAY", "WAYLAND_DISPLAY"} & env.keys():
        session = subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True, text=True).stdout
        env.update(x.split("=", 1) for x in session.splitlines() if x.startswith(("DISPLAY=", "WAYLAND_DISPLAY=", "XAUTHORITY=")))
    # Picard opens its arguments one by one and waits for MusicBrainz after each, so it gets one folder of links:
    # it follows them and shows and saves the files at their own paths
    with tempfile.TemporaryDirectory() as links:
        for i, path in enumerate(paths):
            os.symlink(os.path.abspath(path), os.path.join(links, str(i)))
        return subprocess.run(["picard", "--stand-alone-instance", links], env=env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0


def load_env():
    env = os.path.expanduser("~/.config/cmus-b2/env")
    if os.path.exists(env):
        for line in open(env, encoding="utf-8"):
            k, _, v = line.strip().partition("=")
            if k and not k.startswith("#"):
                os.environ.setdefault(k, v.strip().strip("'\""))


def clean_partial(d, music):
    """Removes what a failed or stopped download left half done, as its file partial lists it: album folders
    (with the artist and genre folders they leave empty in music) and downloads not moved to the music folder yet."""
    try:
        with open(os.path.join(d, "partial"), encoding="utf-8") as f:
            paths = f.read().splitlines()
        os.remove(os.path.join(d, "partial"))  # once, if two look at the job at the same time
    except OSError:
        return
    for p in paths:
        if os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
        elif os.path.exists(p):
            os.remove(p)
        p = os.path.dirname(p)
        while p.startswith(music + os.sep) and os.path.isdir(p) and not os.listdir(p):
            os.rmdir(p)
            p = os.path.dirname(p)


def jobs():
    """The background downloads, running ones and those that ended in the last hour: (folder, source, album folders, status).
    A download whose process is gone without an end (a reboot) is cleaned up and shown as stopped."""
    out = []

    def started(d):  # job.json is written once; the folder's own time changes with every file the job writes
        try:
            return os.path.getmtime(os.path.join(d, "job.json"))
        except OSError:
            return 0

    for d in sorted(glob.glob(os.path.join(JOBS, "*/")), key=started):
        try:
            job = json.load(open(os.path.join(d, "job.json"), encoding="utf-8"))
            status, ended = open(os.path.join(d, "status"), encoding="utf-8").read(), os.path.getmtime(os.path.join(d, "status"))
            pid = int(open(os.path.join(d, "pid")).read()) if os.path.exists(os.path.join(d, "pid")) else None
        except (OSError, ValueError):
            continue
        if status.startswith(("done", "error", "stopped")):
            if time.time() - ended > 86400:
                shutil.rmtree(d, ignore_errors=True)
            if time.time() - ended > 3600:
                continue
        elif pid:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                status = "stopped: it was interrupted, its unfinished files are removed"
                clean_partial(d, job.get("music", ""))
                with open(os.path.join(d, "status"), "w", encoding="utf-8") as f:
                    f.write(status)
        out.append((d, job["source"], [x["target"] for x in job["albums"]], status))
    return out


def dismiss(d):
    """Forgets a download, stopping it if it still downloads, and removes what it left half done. Returns False
    if it is already adding its albums to the library, which is not stopped halfway."""
    try:
        pid = int(open(os.path.join(d, "pid")).read())
        os.kill(pid, 0)
        if not open(os.path.join(d, "status"), encoding="utf-8").read().startswith(("done", "error", "stopped")):
            if os.path.exists(os.path.join(d, "adding")):
                return False
            os.killpg(pid, signal.SIGTERM)  # the download's session: cmus-b2-add --job and what it runs
            for _ in range(50):  # until it has taken its files off the Soulseek queues
                time.sleep(0.2)
                os.kill(pid, 0)
            return False  # it went on to add the albums just then
    except (OSError, ValueError):
        pass
    try:
        music = json.load(open(os.path.join(d, "job.json"), encoding="utf-8")).get("music", "")
    except (OSError, ValueError):
        music = ""
    clean_partial(d, music)
    shutil.rmtree(d, ignore_errors=True)
    return True


def question(d):
    """What a running download asks about its tags before it goes on: (what wrong_tags found to replace, its notes),
    or None if it asks nothing."""
    try:
        with open(os.path.join(d, "status"), encoding="utf-8") as f:
            if os.path.exists(os.path.join(d, "answer")) or f.read().startswith(("done", "error", "stopped")):
                return None
        with open(os.path.join(d, "tags.json"), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None


def answer_question(d, answer):
    """Answers the question of a download about its tags: fix, picard or keep."""
    path = os.path.join(d, "answer")
    with open(path + ".tmp", "w") as f:
        f.write(answer)
    os.replace(path + ".tmp", path)


TAGS = {"title", "artist", "album", "albumartist", "genre"}  # the ones the catalog shows
WORD = re.compile(r"(?:[^\W\d_]|[¨¯²³´¸¿×÷])+")  # with the signs that are Cyrillic letters in cp1251


def repaired(text, short=False):
    """text with its broken encoding undone (UTF-8 read as cp1251 or latin1, cp1251 read as latin1), or None if it
    looks fine. short also takes words of one letter ("ß" for "Я"), for an album where others are broken."""
    def raw(codec):  # bytes the codec does not define were kept as they are
        try:
            return b"".join(c.encode(codec, "ignore") or c.encode("latin1") for c in text)
        except UnicodeEncodeError:
            return b""

    for codec in ("cp1252", "cp1251"):
        data = raw(codec)
        if not data.isascii():
            try:
                return data.decode("utf-8")
            except UnicodeDecodeError:
                pass
    # Words of accented letters only: real ones have plain letters too ("Café")
    odd = [w for w in WORD.findall(text) if not w.isascii()]
    if odd and all(c >= "¨" for w in odd for c in w) and (short or max(map(len, odd)) > 1):
        try:
            return raw("cp1252").decode("cp1251") or None
        except UnicodeDecodeError:
            pass
    return None


def lookalikes(text):
    """text with the Latin letters of its Cyrillic words made Cyrillic ("Cказки" with a Latin C)."""
    def cyrillic(m):
        w = m[0]
        latin = [c for c in w if c.isascii()]
        return w.translate(LOOKALIKE) if 0 < len(latin) < len(w) / 2 and all(ord(c) in LOOKALIKE for c in latin) else w
    return re.sub(r"[A-Za-zЀ-ӿ]{3,}", cyrillic, text)


LOOKALIKE = str.maketrans("ABCEHKMOPTXaceopxy", "АВСЕНКМОРТХасеорху")


JOINT = re.compile(r"[,&/;+·]|\b(and|и|with|feat|ft|x|х)\b", re.I)  # in a credit of several artists


def name_key(name):
    """The same for the spellings of one name: "The Beach Boys" and "Beach Boys, The", "Егор Летов" and "Летов Егор"."""
    s = re.sub(r"[\u0300-\u036f]", "", unicodedata.normalize("NFKD", name.casefold()))
    s = re.sub(r"^the\s+(?=\S)|,\s*the$|['’`´]", "", s)
    words = re.findall(r"\w+", re.sub(r"\b(and|и)\b", "", s))
    return " ".join(sorted(words) if len(words) == 2 and not JOINT.search(s) else words) or name.casefold()


def misspelled(key, others):
    """The key in others that key is a misspelling of ("red hot chilli peppers"), or None."""
    if len(key) < 8 or JOINT.search(key):
        return None
    near = [x for x in difflib.get_close_matches(key, others, 2, 0.9) if x != key and len(x) >= 8]
    # "Vol. 1" and "Vol. 2" are not
    return next((x for x in near if re.findall(r"\d+", x) == re.findall(r"\d+", key)), None)


YEAR = r"(?:19|20)\d\d"
# In brackets at the end of an album's name: the format, the year, the label or catalogue number of the release
RELEASE = re.compile(rf"\b(flac|mp3|alac|ape|wav|lossless|web|cd-?r|cd-?rip|sacd|dsd|vinyl|lp-?rip|hi-?res|\d{{3}}\s?kbps|"
                     rf"\d\d[- ]?bit|khz|remaster(ed)?|records|recordings)\b|^(320|v0|cd)$|^{YEAR}\b", re.I)
CATALOGUE = re.compile(r"[A-Z]{2,}[ -]?[A-Z]*[ -]?\d{2,}[\d -]*")
VERSION = re.compile(r"\b(live|mix|mixes|version|demos?|sessions?|tour|edition|deluxe|expanded|bonus|концерт)\b", re.I)
DISC = re.compile(r"\b(cd|disc|disk|диск)\s*\.?\s*\d{1,2}\b", re.I)


def album_name(name, artist="", folder=""):
    """name of an album without what belongs to its other tags: "1987 - ", its artist in front, "[FLAC]", "(2009
    Remastered)", "[2008, Label CD 005]" at the end; "CD 1" too if folder, the one its files are in, says it."""
    s = re.sub(rf"^(?:[-–—]\s+|[\[(]{YEAR}[\])]\s*[-–—.]?\s*|{YEAR}(?:[.-]\d\d){{0,2}}\s*[-–—.]\s+)(?=\w)", "", name)
    if artist and s.casefold().startswith(artist.casefold()) and (m := re.match(r"\s+[-–—]\s+(?=\w)", s[len(artist):])):
        s = s[len(artist) + m.end():]
    while True:
        m = re.search(r"\s*[-–—]?\s*[\[({]([^\[\](){}]*)[\])}]$", s)
        if not (m and m.start() and not VERSION.search(m[1]) and (RELEASE.search(m[1]) or CATALOGUE.fullmatch(m[1]))):
            break
        s = s[:m.start()]
    s = re.sub(r"(\s+[-–—]?\s*(flac|mp3|\d{3}\s?kbps))+$", "", s, flags=re.I)
    if DISC.search(folder):
        s = re.sub(rf"\s*[-–—,:]?\s*[\[(]?{DISC.pattern}[\])]?$", "", s, flags=re.I) or s
    return s


def wrong_tags(tracks, library):
    """Tags of downloaded albums that would look wrong in the library. tracks: (album, folder, {tag: values}) of each
    file, where the values of a tag of TAGS may be missing; library: how many albums there an artist has.
    Returns the ones with a better value, [{album, tag, old, new, files}], old being empty for a missing tag, and
    notes on the rest, which only Picard or a person can fill in."""
    albums = {}
    for album, folder, tags in tracks:
        albums.setdefault(album, []).append((folder, tags))
    new = {}  # (album, tag, value) -> what it should be

    def fixed(album, tag, x):
        return new.get((album, tag, x), x)

    for album, files in albums.items():
        values = [(tag, x) for _, tags in files for tag, xs in tags.items() for x in xs]
        short = any(repaired(x) for _, x in values)
        for tag, x in values:
            new[album, tag, x] = lookalikes(repaired(x, short) or x)

    # One spelling of an artist: the library's, else that of most files. The catalog evens out capitals by itself.
    names = {}
    for album, files in albums.items():
        for _, tags in files:
            for x in {fixed(album, tag, x) for tag in ("artist", "albumartist") for x in tags.get(tag, ())}:
                names.setdefault(name_key(x), Counter())[x] += 1
    known = {}
    for x, n in library.items():
        known.setdefault(name_key(x), Counter())[x] += n
    best = {k: max(c, key=lambda x: (c[x], not x.casefold().endswith(", the"))) for k, c in {**names, **known}.items()}
    for k in names.keys() - known.keys():
        n = sum(names[k].values())
        if near := misspelled(k, [x for x in best if x in known or sum(names[x].values()) > n]):
            best[k] = best[near]
    for (album, tag, x), y in new.items():
        if tag in ("artist", "albumartist") and best[name_key(y)].casefold() != y.casefold():
            new[album, tag, x] = best[name_key(y)]

    notes, added = [], []
    for album, files in albums.items():
        titles = {}
        for folder, tags in files:
            artist = next((fixed(album, tag, tags[tag][0]) for tag in ("albumartist", "artist") if tags.get(tag)), "")
            for x in tags.get("album", ()):
                new[album, "album", x] = y = album_name(fixed(album, "album", x), artist, os.path.basename(folder))
                titles.setdefault(name_key(y), Counter())[y] += 1
        for tags in (tags for _, tags in files):  # else spellings of one name in a folder are two albums
            for x in tags.get("album", ()):
                new[album, "album", x] = titles[name_key(new[album, "album", x])].most_common(1)[0][0]
        for tag in ("title", "album", "artist"):
            n = sum(not tags.get(tag) and not (tag == "artist" and tags.get("albumartist")) for _, tags in files)
            if n:
                notes.append(f"{os.path.basename(album)}: no {tag} in {n} {'file' if n == 1 else 'files'}")
        # make_catalog.py calls an album of more than two track artists Various Artists unless it has an album artist
        artists = [fixed(album, "artist", tags["artist"][0]) for _, tags in files if tags.get("artist")]
        if len(set(artists)) > 2 and not any(tags.get("albumartist") for _, tags in files):
            main, n = Counter(artists).most_common(1)[0]
            if n > len(files) / 2:
                added.append({"album": album, "tag": "albumartist", "old": "", "new": main, "files": len(files)})
    count = Counter((album, tag, x) for album, files in albums.items() for _, tags in files for tag, xs in tags.items() for x in xs)
    return [{"album": album, "tag": tag, "old": x, "new": y, "files": count[album, tag, x]}
            for (album, tag, x), y in new.items() if x != y] + added, notes


def summary(wrong):
    """wrong of wrong_tags to show: a change that several tags or albums need is one line."""
    same = {}
    for x in wrong:
        same.setdefault((x["old"], x["new"]), []).append(x)
    rows = []
    for (old, new), xs in same.items():
        files = {}
        for x in xs:
            files[x["album"]] = max(files.get(x["album"], 0), x["files"])
        rows.append({"album": next(iter(files)) if len(files) == 1 else f"In {len(files)} albums", "old": old, "new": new,
                     "tag": ", ".join(sorted({x["tag"].replace("albumartist", "album artist") for x in xs})),
                     "files": sum(files.values())})
    return sorted(rows, key=lambda x: "/" in x["album"])  # stable: the albums stay in order


def tags_of(folder):
    """(path, mutagen file, {tag: (its name in the file, values)}) for the TAGS of the audio files below folder. A CUE
    image is left out: its tracks get their tags from the .cue."""
    import mutagen  # here, as the other scripts do without it
    for root, _, names in os.walk(folder):
        files = []
        for name in sorted(names):
            try:
                f = mutagen.File(os.path.join(root, name), easy=True)
            except mutagen.MutagenError:
                continue
            if f is not None:
                files.append((os.path.join(root, name), f))
        if len(files) == 1 and any(n.lower().endswith(".cue") for n in names):
            continue
        for path, f in files:
            yield path, f, {k.lower().replace(" ", ""): (k, [str(x) for x in v if str(x).strip()])
                            for k, v in (f.tags or {}).items() if k.lower().replace(" ", "") in TAGS}


def fix_tags(folder, wrong):
    """Writes the new values of wrong (from wrong_tags, of the album in folder) to its files."""
    new = {(x["tag"], x["old"]): x["new"] for x in wrong}
    for _, f, tags in tags_of(folder):
        changed = {k: [new.get((tag, x), x) for x in v] for tag, (k, v) in tags.items() if any((tag, x) in new for x in v)}
        changed |= {tag: [y] for (tag, x), y in new.items() if not x and not tags.get(tag, ("", []))[1]}
        if changed:
            for k, v in changed.items():
                f[k] = v
            f.save()


BANDS = 500  # Hz: the spectrum of a track is kept in bands this wide


def analyze(path, rate, channels):
    """One full decode of a track: what ffmpeg reports wrong, the dynamic range as foobar's DR Meter measures it
    (per channel, the RMS of the loudest 20% of 3 s blocks against the second highest block peak), the peak and
    RMS in dBFS, and the average spectrum in BANDS-wide bands (dB), which shows a cut made by a lossy encoder."""
    import numpy as np  # here, as the other scripts do without it
    block = int(rate * 3)
    with tempfile.TemporaryFile() as err:
        p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-map", "0:a:0", "-f", "f32le",
                              "-acodec", "pcm_f32le", "-"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err)
        rms, peaks, square, frames = [], [], np.zeros(channels), 0
        window, power = np.hanning(8192), np.zeros(4097)
        while buf := p.stdout.read(block * channels * 4):
            x = np.frombuffer(buf[:len(buf) // (4 * channels) * 4 * channels], np.float32).reshape(-1, channels)
            sq = (x.astype(np.float64) ** 2).sum(axis=0)
            square, frames = square + sq, frames + len(x)
            peaks.append(np.abs(x).max(axis=0))
            if len(x) == block:  # the last, shorter block counts for the peaks only, as in DR Meter
                rms.append(np.sqrt(2 * sq / len(x)))
            if len(x) >= 8192:
                power += np.abs(np.fft.rfft(x[:8192].mean(axis=1) * window)) ** 2
        p.wait()
        err.seek(0)
        errors = err.read().decode("utf-8", "replace").strip()
    if not frames:
        return errors or "nothing decoded", None
    peaks = np.sort(np.array(peaks), axis=0)
    second = peaks[-2] if len(peaks) > 1 else peaks[-1]
    dr = []
    for ch in range(channels):
        loud = np.sort([b[ch] for b in rms])[-max(1, int(len(rms) * 0.2)):] if rms else np.array([0.0])
        top = np.sqrt(np.mean(loud ** 2))
        dr.append(20 * np.log10(second[ch] / top) if top > 0 and second[ch] > 0 else 0.0)
    freqs = np.fft.rfftfreq(8192, 1 / rate)
    db = 10 * np.log10(power + 1e-20)
    bands = [round(float(db[(freqs >= f) & (freqs < f + BANDS)].mean()), 1) for f in range(0, rate // 2 - BANDS + 1, BANDS)]
    level = lambda v: round(float(20 * np.log10(max(v, 1e-10))), 2)
    return errors, {"dr": round(float(np.mean(dr)), 2), "peak": level(peaks[-1].max()),
                    "rms": level(float(np.sqrt(2 * square.mean() / frames))), "bands": bands}


def lossy_cut(bands):
    """The steepest fall of the spectrum between 14 and 21 kHz, in dB over 1.5 kHz, and where it is (Hz).
    A lossy encoder cuts sharply (at 15-17 kHz for MP3), a real recording rolls off gently: a fall of 9 dB
    or more is a cut (measured on this collection: 10-18 dB on the tracks cut at 16.5 kHz, at most 7 elsewhere)."""
    falls = [(bands[i - 2] - bands[i + 1], i * BANDS) for i in range(14000 // BANDS, min(21000 // BANDS, len(bands) - 1))]
    return max(falls, default=(0, None))


AUCDTECT = "~/.local/share/aucdtect/auCDtect.exe"  # or AUCDTECT=... in ~/.config/cmus-b2/env


def aucdtect_exe():
    """auCDtect.exe when it and wine are there, else None."""
    load_env()
    exe = os.path.expanduser(os.environ.get("AUCDTECT", AUCDTECT))
    return exe if shutil.which("wine") and os.path.isfile(exe) else None


def aucdtect(path, exe):
    """auCDtect's report on a track (the check of CD audio rutracker asks for: CDDA, or MPEG for a file made
    from a lossy one), run in wine on a 16 bit 44.1 kHz WAV of it."""
    with tempfile.TemporaryDirectory(prefix="cmus-b2-aucdtect-") as tmp:
        wav = os.path.join(tmp, os.path.splitext(os.path.basename(path))[0] + ".wav")
        subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-c:a", "pcm_s16le", "-ar", "44100", wav],
                       capture_output=True, stdin=subprocess.DEVNULL)
        out = subprocess.run(["nice", "wine", exe, "-m0", os.path.basename(wav)], cwd=tmp, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, errors="replace",
                             env={**os.environ, "WINEDEBUG": "-all"}).stdout
    lines = [l.strip() for l in out.replace("\r", "\n").splitlines()]
    return "\n".join(l for l in lines if l and not re.fullmatch(r"[\d.%\s|=#*-]*", l))  # not the progress


def aucdtect_verdict(report):
    """'CDDA 100%' or 'MPEG 98%' from auCDtect's report, or ''."""
    m = re.search(r"looks like (\w+)(?:\s+with probability\s+(\d+)%)?", report or "")
    return f"{m[1]} {m[2]}%" if m and m[2] else m[1] if m else ""


class Node:
    def __init__(self, name, parent=None, index=None):
        self.name, self.parent, self.index = name, parent, index
        self.children, self.open, self.marked, self.size = {}, False, False, 0
        self.depth = parent.depth + 1 if parent else -1

    def files(self):
        return [self] if self.index is not None else [f for c in self.children.values() for f in c.files()]


def prune(node, gone):
    """Drops the files in gone from the tree under node, and the folders left empty."""
    for name, c in list(node.children.items()):
        if c.index is None:
            prune(c, gone)
        if c.index in gone or c.index is None and not c.children:
            del node.children[name]
    node.size = sum(c.size for c in node.children.values())


def colors():
    """The colors of data/b2.theme for the windows: (title and hint bars, the cursor's row, marked rows)."""
    curses.use_default_colors()
    if curses.COLORS < 256:
        return curses.A_BOLD, curses.A_REVERSE, curses.A_BOLD
    for pair, fg, bg in ((1, 234, 255), (2, 234, 254), (3, 29, -1)):
        curses.init_pair(pair, fg, bg)
    return curses.color_pair(1), curses.color_pair(2), curses.color_pair(3)


def typed(text, k):
    """The text of an input line after the key k."""
    if k in (curses.KEY_BACKSPACE, "\x7f", "\b"):
        return text[:-1]
    if k == "\x15":  # Ctrl+U
        return ""
    return text + k if isinstance(k, str) and k.isprintable() else text


def pick(scr, title, files, fmt=size, ordered=False, play=None, at=None, enter="download", unit="files", keys=None,
         kind=None, marks=()):
    """Tree of folders and files: arrows move and open folders, Space marks, / finds a name, n the next one.
    Returns the indices of the marked files, or None. fmt shows the third field of files; ordered keeps
    the order of files instead of sorting by name. play(indices) plays files (a folder, or a file and
    the ones after it in its folder), play([]) stops; it returns what to show in the title. at is a path in the
    tree to open and start on; enter names what Enter does (None: it opens a folder and plays a file) and unit
    what the leaves are. keys maps more keys
    to (label, run): run(indices) gets the marked files, or the ones under the cursor, outside curses, and may
    return the indices of files that are gone, to drop from the tree. kind(name) gives
    a top folder's kind, such as its format, or None: f then cycles through showing only the folders of one kind.
    marks are the indices of the files marked at the start."""
    root = Node("")
    for i, path, n in files:
        node = root
        parts = path.split("/")
        for j, part in enumerate(parts):
            leaf = j == len(parts) - 1
            node = node.children.setdefault(part, Node(part, node, i if leaf else None))
            node.size += n
    for f in root.files():
        f.marked = f.index in marks
    root.open = True
    if len(root.children) == 1:  # the torrent's own folder
        next(iter(root.children.values())).open = True
    start = root
    for part in (at or "").split("/"):
        if part not in start.children:
            break
        start = start.children[part]
        start.open = start.index is None

    kinds = [None]  # None shows all
    if kind:
        counts = {}
        for name in root.children:
            if kind(name):
                counts[kind(name)] = counts.get(kind(name), 0) + 1
        kinds += sorted(counts, key=counts.get, reverse=True)
    shown = None

    def visible(node, closed=False):
        """The rows under node, with closed also those in closed folders."""
        for c in node.children.values() if ordered else sorted(
                node.children.values(), key=lambda c: (c.index is not None, c.name.casefold())):
            if shown and node is root and kind(c.name) != shown:
                continue
            yield c
            if c.open or closed:
                yield from visible(c, closed)

    def find(node):
        """The next node after node whose name has the text found last, with the folders above it opened."""
        nodes = list(visible(root, True))
        i = nodes.index(node) + 1 if node else 0
        for c in nodes[i:] + nodes[:i]:
            if found.casefold() in c.name.casefold():
                up = c.parent
                while up:
                    up.open, up = True, up.parent
                return c
        return None

    curses.curs_set(0)
    curses.set_escdelay(25)  # Esc quits at once
    bar, cursor, green = colors()
    scr.timeout(-1)  # the first screen's one-second refresh stays with the screen
    rows = list(visible(root))
    cur = rows.index(start) if start in rows else 0
    top = max(0, cur - 5)
    playing = found = ""
    finding = False  # typing after /
    while True:
        rows = list(visible(root))
        cur = max(0, min(cur, len(rows) - 1))
        h, w = scr.getmaxyx()
        page = h - 3
        top = max(0, min(max(top, cur - page + 1), cur, len(rows) - page))
        marked = [f for f in root.files() if f.marked]
        scr.erase()
        only = f" · only {shown} ({sum(c.parent is root for c in rows)})" if shown else ""
        chosen = f" · marked {len(marked)} {unit}, {fmt(sum(f.size for f in marked))}" if marked else ""
        scr.addnstr(0, 0, f" {title}{only}{chosen}{' · ' + playing if playing else ''}".ljust(w), w - 1, bar | curses.A_BOLD)
        for y, node in enumerate(rows[top:top + page], 1):
            fl = node.files()
            box = "[x]" if all(f.marked for f in fl) else "[-]" if any(f.marked for f in fl) else "[ ]"
            name = node.name if node.index is not None else ("▾ " if node.open else "▸ ") + node.name + "/"
            line = f" {box} {'  ' * node.depth}{name}"
            sz = fmt(node.size)
            text = line[:max(0, w - len(sz) - 3)].ljust(w - len(sz) - 3) + " " + sz
            scr.addnstr(y, 0, text, w - 1, cursor if top + y - 1 == cur else green if box != "[ ]" else 0)
        more = ("  p play  s stop" if play else "") + "".join(f"  {k} {label}" for k, (label, _) in (keys or {}).items())
        if len(kinds) > 2:
            more += f"  f show {kinds[(kinds.index(shown) + 1) % len(kinds)] or 'all'}"
        hints = f" / {found}  (Enter done, then n next)" if finding else \
            f" ←→ folder  Space mark  a all  / find{more}  Enter {enter or 'open or play'}  q quit"
        scr.addnstr(h - 1, 0, hints.ljust(w), w - 1, bar)
        k = scr.get_wch()
        node = rows[cur] if rows else None
        if finding:
            if k in ("\n", "\r", "\x1b", curses.KEY_ENTER):
                finding = False
                continue
            found = typed(found, k)
        if finding or k == "n" and found:
            # while typing the row found so far stays if it still fits
            hit = node if finding and node and found.casefold() in node.name.casefold() else find(node)
            if hit:
                cur = list(visible(root)).index(hit)
        elif k == "/":
            finding, found = True, ""
        elif k in (curses.KEY_UP, "k"):
            cur -= 1
        elif k in (curses.KEY_DOWN, "j"):
            cur += 1
        elif k == curses.KEY_PPAGE:
            cur -= page
        elif k == curses.KEY_NPAGE:
            cur += page
        elif k in ("g", curses.KEY_HOME):
            cur = 0
        elif k in ("G", curses.KEY_END):
            cur = len(rows) - 1
        elif k in (curses.KEY_RIGHT, "l") and node and node.index is None:
            node.open = True
        elif k in (curses.KEY_LEFT, "h") and node:
            if node.index is None and node.open:
                node.open = False
            elif node.parent is not root:
                node.parent.open = False
                cur = rows.index(node.parent)
        elif k == " " and node:
            fl = node.files()
            on = not all(f.marked for f in fl)
            for f in fl:
                f.marked = on
            cur += 1
        elif k == "f" and len(kinds) > 2:
            shown = kinds[(kinds.index(shown) + 1) % len(kinds)]
            cur = top = 0
        elif k == "a":
            fl = [f for c in rows if c.parent is root for f in c.files()]
            on = not all(f.marked for f in fl)
            for f in fl:
                f.marked = on
        elif not enter and node and node.index is None and k in ("\n", "\r", curses.KEY_ENTER):
            node.open = not node.open
        elif play and node and (k == "p" or not enter and k in ("\n", "\r", curses.KEY_ENTER)):
            fl = node.files()
            if node.index is not None:  # this file and the ones after it
                fl = node.parent.files()
                fl = fl[fl.index(node):]
            playing = play([f.index for f in fl])
        elif k == "s" and play:
            playing = play([])
        elif keys and k in keys and node:
            curses.def_prog_mode()
            curses.endwin()
            gone = keys[k][1]([f.index for f in marked] or [f.index for f in node.files()])
            if gone:
                prune(root, set(gone))
            curses.reset_prog_mode()
            scr.clear()
        elif k in ("\n", "\r", curses.KEY_ENTER) and enter:
            if marked:
                return [f.index for f in marked]
            playing = "nothing is marked yet: Space marks"
        elif k in ("q", "\x1b"):
            return None
