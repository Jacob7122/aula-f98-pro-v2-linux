#!/bin/sh
# Removes F98 Control for the current user. Profiles, macros and clips are kept unless --delete-data is given.
set -eu
main() {
    purge=no
    case "${1:-}" in
        "") ;;
        --delete-data) purge=yes ;;
        *) echo "Usage: uninstall.sh [--delete-data]" >&2; exit 2 ;;
    esac
    [ "$(id -u)" -ne 0 ] || { echo "Run this as your normal user, not as root." >&2; exit 1; }
    data=${XDG_DATA_HOME:-$HOME/.local/share}

    rm -rf "$HOME/.local/lib/f98-control" "$HOME/.local/lib/f98-control.new"
    rm -f "$HOME/.local/bin/f98-control" "$data/applications/f98-control.desktop" \
        "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/f98-control.desktop" \
        "$data"/icons/hicolor/*/apps/f98-control.png "$data/icons/hicolor/scalable/apps/f98-control.svg"
    if command -v update-desktop-database >/dev/null 2>&1; then update-desktop-database -q "$data/applications" || true; fi
    echo "F98 Control is removed."

    if [ "$purge" = yes ]; then
        rm -rf "$data/f98-control"
        echo "Your profiles, macros and clips are deleted."
    elif [ -d "$data/f98-control" ]; then
        echo "Your profiles, macros and clips are kept in $data/f98-control"
    fi
    if [ -e /etc/udev/rules.d/70-aula-f98pro-v2.rules ]; then
        echo "The permission rule is still installed. To remove it: sudo rm /etc/udev/rules.d/70-aula-f98pro-v2.rules"
    fi
    exit 0
}
main "$@"  # a function, so the script is fully read before it deletes its own copy
