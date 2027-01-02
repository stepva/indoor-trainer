#!/bin/bash
# Installs the latest Cranker on an Apple Silicon Mac:
#
#   curl -fsSL https://raw.githubusercontent.com/stepva/indoor-trainer/main/install.sh | bash
#
# Downloads the .dmg from GitHub, compares its checksum and copies the app to Applications.
# The app isn't signed with an Apple certificate. macOS only warns about that for browser downloads.

set -euo pipefail

NAME="Cranker"
OLD_NAME="Indoor Trainer" # until January 2027; an app with this name is replaced
RELEASE_URL="${INDOOR_TRAINER_RELEASE_URL:-https://api.github.com/repos/stepva/indoor-trainer/releases/latest}"

fail() {
  echo "Error: $1" >&2
  exit 1
}

field() { plutil -extract "$1" raw -o - "$tmp/release.json" 2>/dev/null; }

has_app() { [ -d "$1/$NAME.app" ] || [ -d "$1/$OLD_NAME.app" ]; }

clean_up() {
  hdiutil detach "$tmp/mount" -force >/dev/null 2>&1 || true
  rm -rf "$tmp" ${new:+"$new"}
}

# In a function, so nothing runs if the download of this script is cut short.
main() {
  [ "$(uname -s)" = Darwin ] || fail "This installer is for Macs. See the README for Windows."
  [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = 1 ] || fail "$NAME needs a Mac with Apple Silicon (M1 or later)."

  new=""
  tmp="$(mktemp -d)"
  trap clean_up EXIT

  curl -fsSL "$RELEASE_URL" -o "$tmp/release.json" || fail "Couldn't find a release on GitHub. Are you online?"
  local i=0 asset url digest
  while asset="$(field "assets.$i.name")"; do
    case "$asset" in *.dmg) break ;; esac
    i=$((i + 1))
  done
  [ -n "$asset" ] || fail "The latest release has no Mac version yet."
  url="$(field "assets.$i.browser_download_url")"
  digest="$(field "assets.$i.digest")" || fail "The release has no checksum, so it can't be checked."

  echo "Downloading $NAME $(field tag_name)..."
  curl -fL --progress-bar "$url" -o "$tmp/app.dmg" || fail "The download didn't work. Please try again."
  [ "sha256:$(shasum -a 256 "$tmp/app.dmg" | cut -d ' ' -f 1)" = "$digest" ] ||
    fail "The download was damaged. Please try again."

  mkdir "$tmp/mount"
  hdiutil attach "$tmp/app.dmg" -nobrowse -readonly -noautoopen -mountpoint "$tmp/mount" >/dev/null ||
    fail "Couldn't open the disk image."
  [ -d "$tmp/mount/$NAME.app" ] || NAME="$OLD_NAME" # a release from before the new name

  local folder="/Applications"
  if [ ! -w "$folder" ] || { has_app "$HOME/Applications" && ! has_app "$folder"; }; then
    folder="$HOME/Applications"
    mkdir -p "$folder"
  fi
  local app="$folder/$NAME.app" old="$folder/$OLD_NAME.app" open_app
  for open_app in "$app" "$old"; do
    if pgrep -f "$open_app/Contents/MacOS/" >/dev/null; then
      fail "$(basename "$open_app" .app) is open. Quit it and run this again."
    fi
  done

  echo "Installing to $folder..."
  new="$folder/.$NAME.app.installing"
  rm -rf "$new"
  ditto "$tmp/mount/$NAME.app" "$new" || fail "Couldn't copy the app to $folder."
  rm -rf "$app" || fail "Couldn't replace the old version in $folder."
  mv "$new" "$app"
  if [ "$app" != "$old" ] && [ -d "$old" ]; then
    rm -rf "$old" || echo "Couldn't remove $old. You can delete it yourself."
  fi

  echo "Done. Allow Bluetooth when it asks, so it can find your trainer."
  [ -n "${INDOOR_TRAINER_NO_OPEN:-}" ] || open "$app"
}

main
