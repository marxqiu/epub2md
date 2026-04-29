#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST_DIR="$ROOT_DIR/dist"
BUILD_DIR="$(mktemp -d "${TMPDIR:-/tmp}/epub2md-build.XXXXXX")"
APP_PATH="$BUILD_DIR/Epub2md.app"
DIST_APP_PATH="$DIST_DIR/Epub2md.app"
ZIP_PATH="$DIST_DIR/Epub2md-macos.zip"
CONTENTS_DIR="$APP_PATH/Contents"
MACOS_DIR="$CONTENTS_DIR/MacOS"
RESOURCES_DIR="$CONTENTS_DIR/Resources"

cleanup() {
  rm -rf "$BUILD_DIR"
}
trap cleanup EXIT

mkdir -p "$DIST_DIR"
mkdir -p "$MACOS_DIR" "$RESOURCES_DIR"

swiftc -O -o "$MACOS_DIR/Epub2md" "$ROOT_DIR/macos/Epub2mdApp.swift"
cat > "$CONTENTS_DIR/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>en</string>
  <key>CFBundleDisplayName</key>
  <string>Epub2md</string>
  <key>CFBundleExecutable</key>
  <string>Epub2md</string>
  <key>CFBundleIdentifier</key>
  <string>local.epub2md.app</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>Epub2md</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>0.2.0</string>
  <key>CFBundleVersion</key>
  <string>2</string>
  <key>LSMinimumSystemVersion</key>
  <string>12.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>CFBundleDocumentTypes</key>
  <array>
    <dict>
      <key>CFBundleTypeName</key>
      <string>EPUB Book</string>
      <key>CFBundleTypeRole</key>
      <string>Viewer</string>
      <key>LSHandlerRank</key>
      <string>Alternate</string>
      <key>LSItemContentTypes</key>
      <array>
        <string>org.idpf.epub-container</string>
      </array>
    </dict>
  </array>
</dict>
</plist>
PLIST

cp "$ROOT_DIR/epub_to_markdown.py" "$RESOURCES_DIR/epub_to_markdown.py"
cp "$ROOT_DIR/bin/epub2md" "$RESOURCES_DIR/epub2md"
chmod +x "$RESOURCES_DIR/epub2md"
xattr -cr "$APP_PATH" 2>/dev/null || true
codesign --force --deep --sign - "$APP_PATH"
codesign --verify --deep --strict "$APP_PATH"

rm -rf "$DIST_APP_PATH" "$ZIP_PATH"
ditto "$APP_PATH" "$DIST_APP_PATH"
ditto -c -k --norsrc --keepParent "$APP_PATH" "$ZIP_PATH"

echo "$DIST_APP_PATH"
echo "$ZIP_PATH"
