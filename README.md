# Donut Stream

*The Simpsons: Tapped Out* as a native Linux program: no Wine, no Android emulator. You bring your own APK, and the installer converts the game's code and builds it on your computer.

Donut Stream is a Linux port of [Untapped](https://github.com/akajimmy/tsto-untapped), akajimmy's Windows port, and keeps its mouse control, zoom, store, job lists and F1 settings. What those do is described, with pictures, in [Untapped's README](README-windows.md).

![A town in the game, on Linux](docs/images/donut-stream-town.jpg)

**State of the port: it runs, and it is young.** Version 4.70.5 (Project Springfield's APK) installs, downloads its content, starts a town online and plays its videos on Fedora 45 with KDE on Wayland, at 2560x1440 on an integrated Radeon Vega 11. With the graphics work listed under *Coming next*, a town like the one above runs at 115 to 140 pictures a second there. Only the start of the game has been played so far. EA's 4.69.5 and offline play have only been tested with the stand-in program in `linux/test`.

|![The title screen](docs/images/donut-stream-title.jpg)|![The same town, zoomed out](docs/images/donut-stream-zoomed-out.jpg)|
|-|-|
|The title screen, 2560x1440|The same town, zoomed out|
|![The servers, before the game](docs/images/donut-stream-launcher.png)|![The settings, F1 in the game](docs/images/donut-stream-settings.jpg)|
|The servers, before the game (coming next)|The settings, F1 in the game|

## Features

**In the game** (from Untapped, most of them switched in the F1 settings)

* Real mouse control: click, drag with the right button or W A S D, pick up buildings with a right click.
* Wheel zoom from the whole town to close up, remembered between sessions.
* Icons that shrink with the zoom, and separate sizes for each bar and button group.
* A store for large screens with categories, sorting and filters, and sortable job lists and census.
* Rewards collected at once and in one pile.
* Smoother edges, a plain font, a town without snow, fullscreen, and portraits saved to your Pictures folder.
* Online on Project Springfield, offline on this computer, or on your own server.

**Added for Linux**

* An installer that builds in a container, without administrator rights once Podman or Docker is there.
* Native window on Wayland and X11, sound through OpenAL Soft, videos through ffmpeg, KDE or GNOME dialogs.
* Automatic backups of offline towns, before and after each session in which they changed, and a command to restore one.
* A check that says what is missing on your computer.
* A copy of the game's log to share, without sign-in tokens, account ids and your folder's name.
* Optional GameMode and MangoHud.
* Backup, check and log in the right-click menu of the game's menu entry.

**Coming next** (working here, being tested, not in this repository yet)

* A window before the game with the servers: which one answers, which one you play on, and your own servers to add, change or remove. A picture of yours can be its background.
* A picture made for large screens: the whole screen at its own resolution, drawn finer than that when the graphics card has time left (*Smooth Edges: Auto*), and sharpened (*Sharpen Picture*).
* A quit button beside the zoom buttons. Clicks no longer end in the question whether to quit.
* Graphics calls on a thread of their own, and a build for your exact processor.
* An installer that asks a few questions, in English or French, finds the APK in your downloads, offers to install what is missing, and builds in a container.

## What you need

* 64-bit Linux on an x86 processor, with Python 3 and working OpenGL.
* SDL2, OpenAL Soft and cairo (most desktops have them), `ffmpeg` for the videos, and `kdialog` or `zenity` for the list dialogs.
* Either Podman or Docker, or clang, lld and the development files of SDL2, OpenAL and cairo. With a container, nothing is added to your system.
* About 6.5 GB free, 10 GB for offline play.
* The game's APK, which this project does not provide:

|You want to play|`--server`|APK|
|-|-|-|
|Online, on Project Springfield (https://teamtsto.org/)|`springfield` (the default)|Project Springfield's, 4.70.5|
|Offline, on this computer|`local`|EA's, 4.69.5|
|On a tsto-springfield server you already run|`http://address:port`|EA's, 4.69.5|

## Installing

```sh
git clone https://github.com/hugo-diniz/donut-stream
cd donut-stream
python3 linux/install.py ~/Downloads/game.apk --server local
```

The game goes into `~/.local/share/donut-stream`; name another folder after the APK to change that. `python3 linux/install.py --help` lists the other options. The installer can be stopped and run again: finished steps are skipped, and your town, sign-in and settings are kept.

`--server local` also downloads the game's content from EA's content server, about 3.4 GB, for as long as EA keeps it up.

## Playing

Start **Donut Stream** from your desktop's menu, or `~/.local/share/donut-stream/donut-stream`.

F1 opens the settings, F11 switches fullscreen; the other controls are in [Untapped's README](README-windows.md#playing).

`donut-stream --profiles` lists the servers, `--use NAME` changes the one you play on, and `--dry-run` prints the settings without starting anything.

|Command|What it does|
|-|-|
|`donut-stream --check`|Looks for missing programs, libraries and files, and asks the server for an answer|
|`donut-stream --backup`|Backs up the offline towns now|
|`donut-stream --backups`|Lists the backups, newest first|
|`donut-stream --restore 2`|Brings back backup 2; the town it replaces is backed up first|
|`donut-stream --share-log`|Writes `app/log-to-share.txt`|

Backups are in `app/town-backups`. They cover towns on this computer only: a town on Project Springfield or on your own server is kept there. `app/launcher.ini`, made at the first start, sets how many backups are kept and turns GameMode and MangoHud on.

## If something goes wrong

* The installer's log is `build/setup.log` in the install folder. The game's logs are in `app`, and their names start with `_`.
* A game log can hold your account id and a temporary sign-in token. Share the copy that `donut-stream --share-log` makes instead, and look through it first.

## Differences from the Windows version

* Graphics calls run on the game's own thread for now, so big towns may be slower.
* The window's proportions are not locked while you resize it.
* There is no setup window or separate settings program: the installer and launcher are scripts. In the game, F1 works as on Windows.

## Working on it

|Where|What|
|-|-|
|`linux/install.py`, `linux/play.py`|The installer and the launcher|
|`linux/extras.py`|Backups, the check, the log to share, GameMode and MangoHud|
|`linux/build.py`, `linux/Containerfile`|Compiling, and the container it can happen in|
|`androidrecomp/runtime/host_posix.*`|Fault handling, threads and processes|
|`androidrecomp/runtime/shim_audio_openal.cpp`, `video_ffmpeg.cpp`, `gdiplus_cairo.h`|Sound, video, and drawing the F1 panel|
|`linux/test`|The tests, which need no game files|

```sh
podman build -t donut-stream-build -f linux/Containerfile linux
podman run --rm --security-opt label=disable -v "$PWD":/src donut-stream-build python3 /src/linux/test/run.py
```

`androidrecomp/CMakeLists.txt` is Windows-only for now; use `linux/build.py`.

## Credits and licence

* **akajimmy** made [Untapped](https://github.com/akajimmy/tsto-untapped), which this is a port of.
* **sp00nznet** started the port and wrote the kit under it, and the [offline server](https://github.com/sp00nznet/tsto-springfield).
* [Untapped's README](README-windows.md#credits) has the full list, Project Springfield's team included.

The Linux port was written with AI coding tools.

The code is under the [MIT licence](LICENSE). This is an unofficial fan project, not made, endorsed or supported by any of the people above, Project Springfield, Electronic Arts, Disney or Fox. *The Simpsons: Tapped Out* and The Simpsons belong to their owners. Apart from the screenshots, no game code, pictures, sounds or other game content is included.
