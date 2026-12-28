# Changes

The newest version is at the top. Installed games look at `VERSION` to find out about it.

## 1.1.1 (28 December 2026)

* `--share-log` left part of the sign-in token of Project Springfield in the copy of the log. If you shared such a file made with 1.1.0 or earlier, delete it where you posted it and sign in again.

## 1.1.0 (28 December 2026)

The first version that has run the real game.

**New**

* A window with the servers before the game, and an installer that asks questions (`install.sh`).
* Updates in the F1 settings: your version, GitHub's, a button to install it, and a switch to do so at each start.
* A quit button beside the zoom buttons.
* *Smooth Edges: Auto*, which draws finer than the screen while the graphics card has time left, and *Sharpen Picture*.
* The Christmas title screen in its larger version (2731x1536) on Project Springfield.

**Faster**

* Graphics calls on a thread of their own on Linux too, and a build for the computer's own processor.
* Closing the game takes about 4 seconds.

**Fixed**

* Pale lines at the corners of the black panels.
* Quick clicks beside a panel asked whether to quit.
* Memory that filled up while the game downloaded its content.

## Before 1.1.0

* The Linux port of Untapped: installer, launcher, sound, video, dialogs, town backups, a check of the computer and a log to share. Tested with a stand-in program only.
