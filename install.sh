#!/bin/sh
# Installs F98 Control: missing packages, the app, and the permission rule for the keyboard.
# Run it as your normal user. It asks before every step that needs sudo.
# It does not touch the keyboard's firmware; that is firmware/flash.sh.
set -eu
cd "$(dirname "$0")"
[ "$(id -u)" -ne 0 ] || { echo "Run this as your normal user, not as root." >&2; exit 1; }

ask() {
    printf '%s [y/N] ' "$1"
    read -r answer || answer=
    case $answer in y|Y|yes) return 0 ;; *) return 1 ;; esac
}
ready() {
    python3 -c 'import sys; assert sys.version_info >= (3, 11)
import numpy, PIL
from PySide6 import QtCore, QtGui, QtWidgets, QtNetwork, QtDBus, QtSvg' 2>/dev/null
}

if ! ready; then
    if command -v pacman >/dev/null; then
        set -- pacman -S --needed pyside6 python-pillow python-numpy
    elif command -v dnf >/dev/null; then
        set -- dnf install python3-pyside6 python3-pillow python3-numpy
    elif command -v apt-get >/dev/null; then
        set -- apt-get install python3-pil python3-numpy python3-pyside6.qtcore python3-pyside6.qtgui \
            python3-pyside6.qtwidgets python3-pyside6.qtnetwork python3-pyside6.qtdbus python3-pyside6.qtsvg
    else
        echo "Please install Python 3.11 or newer with PySide6, Pillow and NumPy, then run this again." >&2
        exit 1
    fi
    echo "Some packages are missing. This would install them:"
    echo "  sudo $*"
    ask "Run it?" || exit 1
    sudo "$@"
    ready || { echo "Python 3.11 or newer with PySide6, Pillow and NumPy is still missing." >&2; exit 1; }
fi

rule=packaging/70-aula-f98pro-v2.rules
sh packaging/install.sh | sed '/^$/,$d'
if ! cmp -s "$rule" "/etc/udev/rules.d/${rule##*/}"; then
    echo
    echo "The keyboard needs a permission rule, so that the app can open its settings:"
    echo "  sudo install -m644 $rule /etc/udev/rules.d/"
    echo "  sudo udevadm control --reload"
    if ask "Install it?"; then
        sudo install -m644 "$rule" /etc/udev/rules.d/
        sudo udevadm control --reload
        sudo udevadm trigger --action=add --subsystem-match=hidraw
        # the first F98 Pro with firmware 1.07, see the rule
        sudo udevadm trigger --action=add --subsystem-match=usb --attr-match=idVendor=0c45 --attr-match=idProduct=800a \
            --attr-match=product=AULA-F98Pro --attr-match=bcdDevice=0107
        echo "If the app still says that it may not open the keyboard, unplug it and plug it back in."
    fi
fi
echo "Done. Start F98 Control from the menu. To remove it: packaging/uninstall.sh"
