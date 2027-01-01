# cmus — C\* Music Player

https://cmus.github.io/

[![Build Status](https://github.com/cmus/cmus/actions/workflows/build.yml/badge.svg)](https://github.com/cmus/cmus/actions/workflows/build.yml)

Copyright © 2004-2008 Timo Hirvonen <tihirvon@gmail.com>

Copyright © 2008-2017 Various Authors


## Configuration

    $ ./configure

By default, features are auto-detected. To list all configuration options, run
`./configure --help`. Some common autoconf-style options like `--prefix` are
also available.

After running configure you can see from the generated `config.mk` file
what features have been configured in (see the `CONFIG_*` options).

The packages containing dependencies on common distributions are listed below. All dependencies other than pkg-config and ncurses, iconv, and elogind/systemd are for optional input/output plugins. It is assumed that libc headers, a C compiler, git, and GNU Make are available.

| Distro            | Dependencies |
| :--               | :--          |
| **Debian/Ubuntu** | apt install pkg-config libncursesw5-dev libfaad-dev libao-dev libasound2-dev libavformat-dev libavcodec-dev libswresample-dev libflac-dev libjack-dev libmad0-dev libmodplug-dev libmpcdec-dev libsystemd-dev libopusfile-dev libpulse-dev libsamplerate0-dev libsndio-dev libvorbis-dev libwavpack-dev |
| **Fedora/RHEL**   | dnf install 'pkgconfig(ncursesw)' 'pkgconfig(alsa)' 'pkgconfig(ao)' 'pkgconfig(libavformat)' 'pkgconfig(libavcodec)' 'pkgconfig(libswresample)' 'pkgconfig(flac)' 'pkgconfig(jack)' 'pkgconfig(mad)' 'pkgconfig(libmodplug)' libmpcdec-devel 'pkgconfig(libsystemd)' 'pkgconfig(opusfile)' 'pkgconfig(libpulse)' 'pkgconfig(samplerate)' 'pkgconfig(vorbisfile)' 'pkgconfig(wavpack)' |
| **+ RPMFusion**   | dnf install faad2-devel libmp4v2-devel |
| **Arch Linux**    | pacman -S pkg-config ncurses libiconv faad2 alsa-lib libao ffmpeg flac jack libmad libmodplug libmp4v2 libmpcdec systemd opusfile libpulse libsamplerate libvorbis wavpack |
| **Alpine**        | apk add pkgconf ncurses-dev gnu-libiconv-dev alsa-lib-dev libao-dev ffmpeg-dev flac-dev jack-dev libmad-dev libmodplug-dev elogind-dev opus-dev opusfile-dev pulseaudio-dev libsamplerate-dev libvorbis-dev wavpack-dev |
| **Termux**        | apt install libandroid-support ncurses libiconv ffmpeg libmad libmodplug opusfile pulseaudio libflac libvorbis libwavpack |
| **Homebrew**      | brew install pkg-config ncurses faad2 libao ffmpeg flac jack mad libmodplug mp4v2 musepack opusfile libsamplerate libvorbis wavpack |


## Building

    $ make

Or on some BSD systems you need to explicitly use GNU make:

    $ gmake


## Installation

    $ make install

Or to install to a temporary directory:

    $ make install DESTDIR=~/tmp/cmus

This is useful when creating binary packages.

Remember to replace `make` with `gmake` if needed.


## Manuals

    $ man cmus-tutorial

And

    $ man cmus


## IRC Channel

Feel free to join IRC channel #cmus on Libera.chat and share you experience,
problems and issues. Note: This is an unofficial channel and all people hanging
around there are for the love of cmus.


## Reporting Bugs

Bugs should be reported using the GitHub [issue
tracker](https://github.com/cmus/cmus/issues). When creating a new issue, a
template will be shown containing instructions on how to collect the necessary
information.

Additional debug information can be found in `~/cmus-debug.txt` if you
configured cmus with maximum debug level (`./configure DEBUG=2`). In case of a
crash the last lines may be helpful.


## Git Repository

https://github.com/cmus/cmus

    $ git clone https://github.com/cmus/cmus.git


## Hacking

cmus uses the [Linux kernel coding
style](https://www.kernel.org/doc/html/latest/process/coding-style.html). Use
hard tabs. Tabs are _always_ 8 characters wide. Keep the style consistent with
rest of the code.

Bug fixes and implementations of new features should be suggested as a
[pull request](https://github.com/cmus/cmus/pulls) directly on GitHub.



## Music from the B2 bucket

Tracks from the bucket of [b2-player](https://github.com/buyolitsez/b2-player) are played from an rclone mount
of `music/`, with its disk cache; the app's catalog gives the tags, so nothing is read over the network to fill the library.

```bash
cp contrib/rclone-b2music.service ~/.config/systemd/user/
systemctl --user enable --now rclone-b2music   # mounts b2music:buyolitsez-music/music at ~/b2music
contrib/cmus-b2                                # catalog and likes -> ~/.cache/cmus-b2, adds them to a running cmus
```

The settings and keys below are in `contrib/cmus-b2.rc`, shared by the Mac and Arch: `source ~/projects/cmus-b2/contrib/cmus-b2.rc`
in `~/.config/cmus/rc`, and after it only what that machine needs. A new key goes there, so both computers get it.
Windows open with `contrib/cmus-b2-window` (footclient on Arch, iTerm on the Mac).

Lyrics (view 8, synced LRC lines are highlighted): `:set lyrics_program=<repo>/contrib/cmus-b2-lyrics` and, with an
existing autosave, `:bind common 8 view lyrics`. Bucket tracks use the lyrics `cmus-b2` saved from `lyrics/`, local
files a `.lrc` next to them or the lyrics tag (needs `python-mutagen`). Without synced lyrics there, the track is
looked up on lrclib.net in the background, as in the app; answers are cached in `~/.cache/cmus-b2/lyrics-online`.

Light theme like the app: `:colorscheme b2` (colors, row formats with ♥ for likes, ↓ for downloaded tracks and ★ for
album ratings, and a status line that says in words what plays next: `queue 6, then library · shuffle albums · ♥ liked`).

Downloading: with `set bucket_dir=~/b2music` and `set download_dir=~/Music`, a bucket track that has a copy at the same
path under `download_dir` plays from the copy. `:bind common d run <repo>/contrib/cmus-b2-download` copies the selected
tracks or albums there (in the background, keeping mtimes, so `sync-music.sh` has nothing to upload).

One queue with the phone: add `cmus-b2-now "$@" &` to the `status_display_program` script, so cmus writes the
tracks played before, the current one, the ones after it and the position to `state/now-playing.json` on play, pause
and track change, as the app does, and the app takes that queue over. While cmus does not play, its status line shows
what the phone plays, with the position moving on (`:remote-now`, fed by `cmus-b2-now --watch`), and play on the
track cmus stands paused on goes on with the phone's queue and position instead (`cmus-b2-now` must be on the `PATH`); choosing another track plays that one. `:bind common R shell <repo>/contrib/cmus-b2-now --resume`
takes the phone's queue over at once. Tracks heard there for half their length or 4 minutes go into
`state/history.tsv` with `mac` or `arch` after the track id, next to the phone's plays marked `phone`.

Like Spotify Connect: `:bind common W push shell <repo>/contrib/cmus-b2-now --to ` lets `W`, then `p`, `m` or `a`
and Enter have the phone, the Mac or Arch play on: what cmus plays here, or else the session where it played last
(so Arch can start on the Mac what the phone paused). The phone plays once the app is open, a computer once its cmus
watcher sees it, and the device that played goes on until the other one does; Play on Mac / Arch in the app's Now Playing menu has cmus there
play on from the phone's spot, and the phone plays until cmus does. Play on the phone while it shows cmus playing
pauses cmus once the phone plays (`cmus-b2-now --watch`, started by the hook and by `cmus-b2 --likes`).

The players tell each other at once who plays and which file in `state/` they changed, over an ntfy server whose address is in
`state/signal.json` (see b2-player's README). The watcher then loads likes, ratings, playlists and a new catalog as soon as another
player changes them; without the server it reads `now-playing.json` every 2 s and the rest comes as below.

Assistant: `:bind common O shell footclient -N <repo>/contrib/cmus-b2-ask` opens a chat with Claude, the same assistant
as in the app (b2-player's `core/`): it finds and plays music in this cmus, answers about listening history and changes
likes and playlists after `y`. Install it from b2-player as its README says (JDK 21); it uses `ANTHROPIC_API_KEY=...` in
`~/.config/cmus-b2/env`.

Filters: `H` switches between only liked tracks and all of them (`:filter lastfm_loved`; the same filter twice clears it; `:filter downloaded`, `:filter`). `aaa_mode` (`m`) holds with a filter too: with `artist` or `album` only the liked tracks of that artist or album play, with `all` those of the whole library.

Adding albums from YouTube Music: `:bind common T shell footclient -N <repo>/contrib/cmus-b2-add` opens a window where you
type a YouTube Music search (an artist's exact name gives their discography) or paste a link to an album, playlist or
artist. The albums found with their tracks are shown as a tree (Space marks folders or files; `p` plays the album, or the
track and the rest of its album, with `mpv` before downloading, pausing cmus, and `s` stops). Claude suggests where each
album goes in `~/Music` and changes the plan by what you write ("this is art pop", a path) until you accept it, then the
marked files are downloaded, uploaded with `sync-music.sh`, the catalog is republished and the cmus library refreshed.
Albums download and get added in the background, so you can search for more meanwhile; they are added one at a time, and
Picard and the local copy are asked about before the download starts.
`set added_local_copy=ask` (default), `delete` or `keep` decides what happens to the local copy. Needs
`ANTHROPIC_API_KEY=...` in `~/.config/cmus-b2/env` and the packages listed at the top of the script. The tracks are the best stream YouTube gives without Premium (Opus
about 130 kbit/s), kept as is, tagged from the album, with `cover.jpg`; no lossless.

Bucket folders: `:bind common 0 shell footclient -N <repo>/contrib/cmus-b2-folders` opens a window with the bucket's
folders and files as a tree, built from the catalog and open at the playing album: arrows open and close folders, `/` finds a name, `p` (or Enter on a file)
plays a folder (or a file and the rest of its folder) in cmus, `s` stops, Space marks, and `X` deletes the marked files
or the folder under the cursor as `X` in cmus does, then drops them from the tree.

Tagging with MusicBrainz Picard: `:bind common K run footclient -N <repo>/contrib/cmus-b2-tag --pick` opens a window
with the bucket's folders as a tree, open at the selected track, album or artist with its files marked: Space marks
more files and folders or unmarks them, Enter opens the marked files in a Picard window of its own. Without a selection
the playing track is marked. Picard sees a CUE image as one file, so a marked image is first cut into FLAC tracks
tagged from the catalog and the .cue (asks y/N): they replace the image and its .cue in the bucket, and the likes,
playlists and history of its tracks move to them through `cmus-b2-rename`. The files are tagged at their path in `~/Music`, copied there from
the bucket first if needed; once Picard is closed the changed files are uploaded, the catalog republished and the cmus
library refreshed, and the copies made only for tagging removed. Keep renaming and moving files off in Picard's options.
`cmus-b2-add` also offers Picard before it uploads the new albums.

In `~/.config/cmus/rc`: `set lastfm_loved_file=~/.cache/cmus-b2/likes` (likes from the catalog and `state/likes.json`)
and `set album_ratings_file=~/.cache/cmus-b2/ratings` (album ratings from `state/ratings.json`).
`:bind common u shell <repo>/contrib/cmus-b2` makes `u` reload the library from the catalog now, with a message in
cmus, instead of `:update-cache`, which reads the tags of every file over the mount and hangs cmus for hours.

Likes sync both ways with the phone through `state/likes.json`. `:bind common y run cmus-b2-like --like` likes the selected
tracks, `:bind common Y run cmus-b2-like --unlike` removes the likes (without an option it switches them); the change goes on top of the bucket
copy, so likes from the phone are kept.
`contrib/cmus-b2-likes.timer` brings likes from the phone within a minute while the watcher is not connected to the server above
(`cmus-b2 --likes --poll`, install as written in it). A new catalog comes within seconds then too: `cmus-b2-now --watch` asks the bucket
for its SHA-1 every 5 s.

Album ratings 1-10 come from the listening diary through `state/ratings.json` (see b2-player's `tools/sync-ratings.py`)
and show as ★ in the `b2` theme. `:bind common * push run cmus-b2-rate ` lets `*`, a number and Enter rate the albums of the selected tracks
(the same as `:run cmus-b2-rate 8`) (it goes to the diary
through the same file); `:filter rating>=8` shows albums rated 8 and up, `:filter rating=-1` the unrated ones.
