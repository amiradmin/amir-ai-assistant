#!/usr/bin/env bash
# Register recovery startup for the current desktop user without launching MT5.
set -euo pipefail

prefix="${1:-$HOME/.mt5}"
terminal="${2:-$prefix/drive_c/Program Files/MetaTrader 5/terminal64.exe}"
source_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
config_dir="${XDG_CONFIG_HOME:-$HOME/.config}"
helper_dir="$config_dir/amir-ai-assistant"
helper="$helper_dir/mt5_recovery_login.py"
autostart="$config_dir/autostart/amir-metatrader5.desktop"

python3 "$source_dir/mt5_recovery_login.py" --check "$prefix" "$terminal"
for value in "$helper" "$prefix" "$terminal"; do
    case "$value" in
        *'"'*|*'\'*|*'`'*|*'$'*|*'%'*|*$'\n'*) printf 'Unsupported desktop-entry path: %s\n' "$value" >&2; exit 1 ;;
        /*) ;;
        *) printf 'Use an absolute path: %s\n' "$value" >&2; exit 1 ;;
    esac
done
mkdir -p "$helper_dir" "$(dirname -- "$autostart")"
stage="$(mktemp "$helper_dir/.mt5-entry.XXXXXX")"
trap 'rm -f -- "$stage"' EXIT
cat > "$stage" <<DESKTOP
[Desktop Entry]
Type=Application
Name=MetaTrader 5 recovery
Exec=/usr/bin/python3 "$helper" "$prefix" "$terminal"
Terminal=false
X-GNOME-Autostart-enabled=true
DESKTOP
if [[ -e "$autostart" || -L "$autostart" ]]; then
    if ! cmp -s "$stage" "$autostart"; then
        printf 'Existing autostart entry differs and was preserved: %s\n' "$autostart" >&2
        exit 1
    fi
else
    ln -- "$stage" "$autostart"
fi
install -m 755 -- "$source_dir/mt5_recovery_login.py" "$helper"
printf 'MetaTrader 5 dry-run recovery login autostart: %s\n' "$autostart"
