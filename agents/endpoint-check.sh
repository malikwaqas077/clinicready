#!/usr/bin/env bash
# Reports the state of a macOS or Linux device as JSON for the ClinicReady register.
# Read-only: it changes nothing and sends nothing. Review the output, then paste it into the console.
# Usage: ./endpoint-check.sh ASSET-TAG
set -euo pipefail
tag="${1:?Usage: $0 ASSET-TAG}"
[[ "$tag" =~ ^[A-Za-z0-9][A-Za-z0-9\ _-]{1,23}$ ]] || { echo "Asset tag: 2 to 24 letters, digits, spaces, - or _" >&2; exit 2; }
encrypted=false; lock=false; managed=false; form=desktop

case "$(uname -s)" in
  Darwin)
    os=macOS; version="$(sw_vers -productVersion)"
    fdesetup status 2>/dev/null | grep -q "FileVault is On" && encrypted=true
    sysadminctl -screenLock status 2>&1 | grep -qiE "screenLock (delay is|is immediate)" && lock=true
    profiles status -type enrollment 2>/dev/null | grep -q "MDM enrollment: Yes" && managed=true
    system_profiler SPHardwareDataType 2>/dev/null | grep -q "MacBook" && form=laptop ;;
  Linux)
    os=Linux; version="$(uname -r | grep -oE '^[0-9]+(\.[0-9]+){0,3}')"
    # Is there an encrypted layer between the root filesystem and the disk?
    root="$(findmnt -no SOURCE / 2>/dev/null | sed 's/\[.*//')"
    [[ -n "$root" ]] && lsblk -sno TYPE "$root" 2>/dev/null | grep -q '^.*crypt' && encrypted=true
    [[ "$(gsettings get org.gnome.desktop.screensaver lock-enabled 2>/dev/null || true)" == true ]] && lock=true
    # An installed management agent. Extend this list for the tools a site uses.
    for agent in intune-portal landscape-client puppet salt-minion; do command -v "$agent" >/dev/null 2>&1 && managed=true; done
    compgen -G "/sys/class/power_supply/BAT*" >/dev/null && form=laptop ;;
  *) echo "Use endpoint-check.ps1 on Windows." >&2; exit 2 ;;
esac

printf '{"asset_tag":"%s","form":"%s","os":"%s","os_version":"%s","encrypted":%s,"screen_lock":%s,"managed":%s}\n' \
  "$tag" "$form" "$os" "$version" "$encrypted" "$lock" "$managed"
