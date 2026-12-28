#!/bin/sh
# Installs the game: asks a few questions, then does the rest. The options of linux/install.py work here too.
cd "$(dirname "$(readlink -f "$0")")" || exit 1
if ! command -v python3 >/dev/null; then
  echo "Python 3 is needed. Fedora: sudo dnf install python3. Debian, Ubuntu: sudo apt install python3. Arch: sudo pacman -S python"
  exit 1
fi
if [ ! -t 0 ] && [ $# -eq 0 ]; then  # started from a file manager: the questions need a terminal
  for t in konsole gnome-terminal kgx xfce4-terminal xterm; do
    command -v $t >/dev/null || continue
    case $t in gnome-terminal | kgx) exec $t -- sh "$PWD/install.sh" ;; *) exec $t -e sh "$PWD/install.sh" ;; esac
  done
fi
exec python3 -B linux/install.py "$@"
