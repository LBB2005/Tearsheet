#!/bin/bash
# Builds app/build/icon.icns (the packaged app's icon) and app/build/icon.png (the Dock icon in
# development) from the PNGs in AppIcon.iconset, the "Midnight" icon: a white torn sheet with a
# rising blue line on a navy tile. icon.svg beside it is the same drawing as one vector file (the
# in-app mark is drawn from the same shapes, src/renderer/mark/drawing.ts). iconutil comes with
# macOS. Run it again after changing a PNG.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
build="$(dirname "$here")"

iconutil -c icns "$here/AppIcon.iconset" -o "$build/icon.icns"
cp "$here/AppIcon.iconset/icon_512x512@2x.png" "$build/icon.png"
echo "Wrote $build/icon.icns and $build/icon.png"
