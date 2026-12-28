<p align="center"><img src="docs/images/banner.svg" alt="Donut Stream: Tapped Out, native on Linux" width="100%"></p>

<p align="center">
<a href="https://github.com/hugo-diniz/donut-stream/actions/workflows/tests.yml"><img src="https://github.com/hugo-diniz/donut-stream/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
<a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-1.1.1-ffcf20" alt="Version 1.1.1"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-2ea44f" alt="Licence: MIT"></a>
<a href="#credits"><img src="https://img.shields.io/badge/AI-assisted-5b8def" alt="AI assisted"></a>
</p>

<p align="center">
<a href="#install">Install</a> &nbsp;·&nbsp; <a href="#features">Features</a> &nbsp;·&nbsp; <a href="#play">Play</a> &nbsp;·&nbsp; <a href="#if-something-goes-wrong">Help</a> &nbsp;·&nbsp; <a href="CHANGELOG.md">Changes</a>
</p>

*The Simpsons: Tapped Out* as a native Linux program. You bring your own APK; the installer converts the game's code and builds it on your computer. Donut Stream is a Linux port of [Untapped](https://github.com/akajimmy/tsto-untapped), akajimmy's Windows port.

![A town in the game, on Linux](docs/images/donut-stream-town.jpg)

|![Zoomed out](docs/images/donut-stream-zoomed-out.jpg)|![A new town](docs/images/donut-stream-own-town.jpg)|
|:-:|:-:|
|The whole town on screen|A new town, with the quit button at the top right|
|![The Christmas title screen](docs/images/donut-stream-christmas.jpg)|![The title screen](docs/images/donut-stream-title.jpg)|
|The Christmas title screen, in its larger version|The everyday one|
|![The servers](docs/images/donut-stream-launcher.png)|![The settings](docs/images/donut-stream-settings.jpg)|
|Your servers, before the game|Settings and updates, F1 in the game|

> [!NOTE]
> **It runs, and it is young.** Version 4.70.5 (Project Springfield's APK) has been played online on one computer: Fedora 45, KDE on Wayland, 2560x1440 on an integrated Radeon Vega 11, at about 80 to 140 pictures a second. Only the start of the game has been played. EA's 4.69.5 and offline play have only been tested with a stand-in program (`linux/test`).

## Install

```sh
git clone https://github.com/hugo-diniz/donut-stream
cd donut-stream
sh install.sh
```

It asks where you want to play, looks for the right APK in your downloads, says what is missing on your computer and offers to install it, and does the rest. The first time takes 10 to 30 minutes, most of it compiling.

**The APK**, which this project does not provide, depends on where you play:

|You want to play|APK|
|-|-|
|Online, on [Project Springfield](https://teamtsto.org/)|Project Springfield's, 4.70.5|
|Offline, on this computer|EA's, 4.69.5|
|On a [tsto-springfield](https://github.com/sp00nznet/tsto-springfield) server of your own|EA's, 4.69.5|

<details>
<summary><b>What your computer needs</b></summary>

* 64-bit Linux on an x86 processor, with Python 3.12 or later and working OpenGL.
* SDL2, OpenAL Soft and cairo (most desktops have them), `ffmpeg` for the videos, and `kdialog` or `zenity` for the list dialogs.
* Podman or Docker, or else clang, lld and the development files of SDL2, OpenAL and cairo. With a container, nothing is added to your system.
* About 6.5 GB free, 10 GB for offline play.

</details>

<details>
<summary><b>Without questions, and other options</b></summary>

```sh
python3 linux/install.py ~/Downloads/game.apk --server springfield   # or local, or http://address:port
```

The game goes into `~/.local/share/donut-stream`; name another folder after the APK to change that. `python3 linux/install.py --help` lists the rest. The installer can be stopped and run again: finished steps are skipped, and your town, sign-in and settings are kept.

`--server local` also downloads the game's content from EA's content server, about 3.4 GB, for as long as EA keeps it up.

</details>

## Features

**Made for Linux**

|What|How|
|-|-|
|**A picture for large screens**|The whole screen at its own resolution, drawn finer when the graphics card has time left, and sharpened|
|**Fast**|Graphics on a thread of their own, and a build for your exact processor|
|**A window with your servers**|Which one answers, which one you play on, and your own to add, change or remove|
|**Updates**|F1 shows your version and GitHub's, installs the new one at a click, or by itself at each start if you turn that on|
|**A quit button**|Beside the zoom buttons. A click beside a panel no longer ends in the question whether to quit|
|**Backups**|Of offline towns, before and after each session in which they changed|
|**At home on the desktop**|Wayland and X11, OpenAL sound, KDE or GNOME dialogs, optional GameMode and MangoHud|

**From Untapped**, most of it switched in the F1 settings

* Real mouse control: click, drag with the right button or W A S D, pick up buildings with a right click.
* Wheel zoom from the whole town to close up, and icons that shrink with it.
* A store for large screens with categories, sorting and filters, and sortable job lists and census.
* Rewards collected at once and in one pile, a town without snow, a plain font, a size for each group of buttons.

[Untapped's README](README-windows.md) describes them, with pictures.

## Play

Start **Donut Stream** from your desktop's menu. Your servers show first; Enter or *Play* starts the game.

|Key|What it does|
|-|-|
|F1|Settings, updates and the link to this page|
|F11|Fullscreen or window|
|Esc|Closes a panel; in the town, asks whether to quit|

The other controls are in [Untapped's README](README-windows.md#playing).

<details>
<summary><b>From a terminal</b></summary>

|Command (in `~/.local/share/donut-stream`)|What it does|
|-|-|
|`./donut-stream --servers`|Shows the window with the servers, even when it is turned off|
|`./donut-stream --check`|Looks for missing programs, libraries and files, and asks the server for an answer|
|`./donut-stream --backup`, `--backups`, `--restore 2`|Backs up the offline towns, lists the backups, brings one back|
|`./donut-stream --share-log`|Writes `app/log-to-share.txt`, a copy of the log without tokens and account ids|
|`./donut-stream --profiles`, `--use NAME`, `--dry-run`|Lists the servers, changes yours, prints the settings and starts nothing|

`app/launcher.ini`, made at the first start, sets how many backups are kept and turns GameMode and MangoHud on. Towns on Project Springfield or on your own server are kept there, not in the backups. For a background of your own in the window with the servers, put `background.jpg` (or `.png`, `.webp`) into `app`.

</details>

<details>
<summary><b>What it asks the internet</b></summary>

Besides the server you play on, each start reads one small file from GitHub, the number of the newest version, to show it in F1. Nothing about you is sent with it. Without a connection the game starts as usual.

</details>

## If something goes wrong

1. `./donut-stream --check` says what is missing.
2. The installer's log is `build/setup.log` in the install folder. The game's logs are in `app`, and their names start with `_`.
3. [Open an issue](https://github.com/hugo-diniz/donut-stream/issues/new/choose) with the file that `./donut-stream --share-log` makes. Look through it first: a log can hold your account id.

Unlike on Windows, the window's proportions are not locked while you resize it, and there is no separate settings program.

## Work on it

|Where|What|
|-|-|
|`install.sh`, `linux/ask.py`, `linux/install.py`|The installer: its questions, then the work|
|`linux/play.py`, `linux/launcher.cpp`, `linux/update.py`|Starting the game, the window with the servers, updates|
|`linux/extras.py`|Backups, the check, the log to share, GameMode and MangoHud|
|`linux/build.py`, `linux/Containerfile`|Compiling, and the container it can happen in|
|`androidrecomp/`|The converter, the host the game runs in, and the mods; [CODE-MAP](docs/CODE-MAP.md) explains the game's insides|
|`setup/`, `launcher/`, `scripts/`, `play.ps1`|Untapped's Windows side; `setup/` is shared|

The tests need no game files:

```sh
podman build -t donut-stream-build linux
podman run --rm --security-opt label=disable -v "$PWD:/src" donut-stream-build python3 /src/linux/test/run.py
```

A new version is a new number in `VERSION`: that is what installed games look at.

## Credits

* **akajimmy** made [Untapped](https://github.com/akajimmy/tsto-untapped), which this is a port of.
* **sp00nznet** started the port and wrote the kit under it, and the [offline server](https://github.com/sp00nznet/tsto-springfield).
* [Untapped's README](README-windows.md#credits) has the full list, Project Springfield's team included.

The Linux port was written with AI coding tools.

The code is under the [MIT licence](LICENSE). This is an unofficial fan project, not made, endorsed or supported by any of the people above, Project Springfield, Electronic Arts, Disney or Fox. *The Simpsons: Tapped Out* and The Simpsons belong to their owners. Apart from the screenshots, no game code, pictures, sounds or other game content is included.
