#!/usr/bin/env python3
"""build.py -- compiles the port and the converted game code into arc_boot on Linux.

    python3 linux/build.py GENERATED OUT [--jobs N]

Needs clang, lld, pkg-config and the development files of SDL2, OpenAL and cairo; linux/Containerfile has them all, and
linux/install.py runs this inside it. The list of files and the incremental build are setup/build_game.py's.
"""
import argparse
import os
import shlex
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "setup"))
import build_game  # noqa: E402

DEFINES = ["-DARC_FRAMES", "-DARC_HAVE_SDL2", "-DARC_HAVE_ZLIB", "-DARC_LIFTED"]
# The game is built on the computer that plays it, so for its exact processor. Without contraction: a multiply and an add
# joined into one instruction round differently from the ARM code they stand for.
COMMON = ["-DNDEBUG", "-w", "-march=native", "-ffp-contract=off"]
PACKAGES = ["sdl2", "openal", "cairo"]


def pkg_config(what):
    r = subprocess.run(["pkg-config", what] + PACKAGES, capture_output=True, text=True)
    if r.returncode:
        raise build_game.BuildError(r.stderr.strip())
    return shlex.split(r.stdout)


def build(source, generated, out, jobs=0, log=print, progress=lambda part: None):
    """Builds out/arc_boot and out/arc_boot.map."""
    key = subprocess.run(["clang", "--version"], capture_output=True, text=True, check=True).stdout.splitlines()[0]
    units = build_game.units_for(source, generated, out, "clang", "clang++", DEFINES, COMMON, pkg_config("--cflags"))
    build_game.compile_all(units, key, "/usr", jobs or build_game.default_jobs(), log, progress)
    log("linking")
    exe = os.path.join(out, "arc_boot")
    response = os.path.join(out, "link.rsp")
    with open(response, "w", encoding="utf-8") as f:
        f.writelines('"%s"\n' % u.obj for u in units)
    build_game.run(["clang++", "-fuse-ld=lld", "-pthread", "-static-libstdc++", "-static-libgcc",
                    "-Wl,-Map=" + exe + ".map", "@" + response, "-o", exe + ".new"] + pkg_config("--libs") + ["-ldl"],
                   log, "the game could not be linked")
    os.replace(exe + ".new", exe)
    # The window before the game (launcher.cpp), a program of its own.
    window = os.path.join(out, "launcher")
    build_game.run(["clang++", "-std=c++17", "-O2", "-Wall", "-static-libstdc++", "-static-libgcc",
                    os.path.join(HERE, "launcher.cpp"), "-o", window + ".new"] + pkg_config("--cflags")
                   + pkg_config("--libs"), log, "the launcher could not be compiled")
    os.replace(window + ".new", window)
    return exe


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("generated", help="the folder of C files that lifter.py wrote")
    p.add_argument("out")
    p.add_argument("--jobs", type=int, default=0)
    a = p.parse_args()
    os.nice(10)
    last = [-1]

    def progress(part):
        if int(part * 100) != last[0]:
            last[0] = int(part * 100)
            print("compiled %3d %%" % last[0], flush=True)
    try:
        print("built", build(os.path.join(HERE, "..", "androidrecomp"), os.path.abspath(a.generated),
                             os.path.abspath(a.out), a.jobs, lambda t: print(t, flush=True), progress))
    except build_game.BuildError as e:
        sys.exit("BUILD FAILED: %s" % e)


if __name__ == "__main__":
    main()
