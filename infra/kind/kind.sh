#!/usr/bin/env bash
set -euo pipefail
# Install only into the caller's temporary directory.
dest=${1:?supply a temporary bin directory}
mkdir -p "$dest"
curl --retry 3 --fail --silent --show-error --location \
  https://github.com/kubernetes-sigs/kind/releases/download/v0.30.0/kind-linux-amd64 -o "$dest/kind"
echo "517ab7fc89ddeed5fa65abf71530d90648d9638ef0c4cde22c2c11f8097b8889  $dest/kind" | sha256sum --check
chmod +x "$dest/kind"
