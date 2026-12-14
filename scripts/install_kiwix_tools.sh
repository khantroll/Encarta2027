#!/usr/bin/env bash
# CI helper: install the pinned upstream kiwix-tools (docs/spikes/kiwix-tools.pin.json) on Linux x86_64.
# Verifies SHA256 and every pinned library version. Needs network; run it in the setup phase.
set -euo pipefail
cd "$(dirname "$0")/.."
pin=docs/spikes/kiwix-tools.pin.json
tmp=${RUNNER_TEMP:-$(mktemp -d)}
curl -fsSL -o "$tmp/kiwix-tools.tar.gz" "$(jq -r '."linux-x86_64".url' "$pin")"
echo "$(jq -r '."linux-x86_64".sha256' "$pin")  $tmp/kiwix-tools.tar.gz" | sha256sum -c -
tar xzf "$tmp/kiwix-tools.tar.gz" -C "$tmp"
dir="$tmp/$(jq -r '."linux-x86_64".extract_dir' "$pin")"
v=$("$dir/kiwix-serve" --version)
echo "$v"
for k in kiwix-tools libkiwix libzim libxapian libmicrohttpd; do
  want=$(jq -r --arg k "$k" '.runtime_libraries_linux[$k] // .version' "$pin")
  echo "$v" | grep -Eq "(^| )$k ${want//./\\.}( |\$)" || { echo "version mismatch: $k != $want"; exit 1; }
done
echo "$dir" >> "${GITHUB_PATH:-/dev/null}"
