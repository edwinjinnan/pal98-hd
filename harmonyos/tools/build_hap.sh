#!/usr/bin/env bash
# Build the UNSIGNED HarmonyOS HAP with DevEco's hvigor (no signing, no device).
#   bash harmonyos/tools/build_hap.sh
#   BUNDLE=com.example.pal98 bash harmonyos/tools/build_hap.sh   # another bundle name
#   APP_LABEL="名字"        the name on the home screen
#   BUILD_MODE=release      a release hap (default debug), as AppGallery takes
#   VERSION_CODE=1001       versionCode (default AppScope/app.json5's)
#   VERSION_NAME=1.0.1      versionName
# Stages harmonyos/ into harmonyos/build/stage/ and writes the overrides there, so the
# tracked AppScope/app.json5 never changes. The native code (SDL3, engine, installer)
# is built by hvigor from entry/src/main/cpp/CMakeLists.txt, which points back at the
# repository through PAL_ROOT (a real path, so the stage must stay inside harmonyos/build).
# Output: harmonyos/build/packages/PAL98HD-<bundle>-<commit>-unsigned.hap
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
D="${DEVECO_HOME:-/c/Program Files/Huawei/DevEco Studio}"
bundle="${BUNDLE:-com.jhz.pal98hd}"
mode="${BUILD_MODE:-debug}"
[ "$mode" = debug ] || [ "$mode" = release ] || { echo "BUILD_MODE must be debug or release" >&2; exit 2; }
[[ "$bundle" =~ ^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$ ]] || { echo "BUNDLE must look like org.example.app" >&2; exit 2; }
for m in 3rd/SDL-harmonyos/CMakeLists.txt 3rd/dav1d/src/lib.c 3rd/libwebp/CMakeLists.txt; do
  [ -f "$here/../$m" ] || { echo "missing $m: git submodule update --init 3rd/SDL-harmonyos 3rd/dav1d 3rd/libwebp" >&2; exit 1; }
done
export DEVECO_SDK_HOME="$D/sdk" JAVA_HOME="$D/jbr" PATH="$D/tools/node:$D/tools/ohpm/bin:$D/jbr/bin:$PATH"

stage="$here/build/stage"
mkdir -p "$stage"
# Keep the stage's native build cache between runs (.cxx / build): only sync the sources.
( cd "$here" && tar --exclude='./build' --exclude='./entry/build' --exclude='./entry/.cxx' --exclude='./.hvigor' \
    --exclude='./oh_modules' --exclude='./entry/oh_modules' -cf - . ) | ( cd "$stage" && tar -xf - )
# The stage is one level deeper than harmonyos/: point the native build back at the repository.
sed -i -e 's|^set(PAL_ROOT .*|set(PAL_ROOT ${CMAKE_CURRENT_SOURCE_DIR}/../../../../../../..)|' "$stage/entry/src/main/cpp/CMakeLists.txt"
app="$stage/AppScope/app.json5"
sed -i -e "s/\"bundleName\": *\"[^\"]*\"/\"bundleName\": \"$bundle\"/" "$app"
grep -q "\"bundleName\": \"$bundle\"" "$app"
if [ -n "${VERSION_CODE:-}" ]; then
  [[ "$VERSION_CODE" =~ ^[0-9]+$ ]] || { echo "VERSION_CODE must be a number" >&2; exit 2; }
  sed -i -e "s/\"versionCode\": *[0-9]*/\"versionCode\": $VERSION_CODE/" "$app"
fi
if [ -n "${VERSION_NAME:-}" ]; then
  sed -i -e "s/\"versionName\": *\"[^\"]*\"/\"versionName\": \"$VERSION_NAME\"/" "$app"
fi
if [ -n "${APP_LABEL:-}" ]; then
  APP_LABEL="$APP_LABEL" "$D/tools/node/node.exe" -e '
    const fs = require("fs");
    const names = ["app_name", "EntryAbility_label"];
    for (const file of process.argv.slice(1)) {
      if (!fs.existsSync(file)) continue;
      const json = JSON.parse(fs.readFileSync(file, "utf8"));
      for (const entry of json.string) if (names.includes(entry.name)) entry.value = process.env.APP_LABEL;
      fs.writeFileSync(file, JSON.stringify(json, null, 2));
    }' "$stage"/AppScope/resources/*/element/string.json "$stage"/entry/src/main/resources/*/element/string.json
fi

cd "$stage"
[ -d oh_modules ] && [ -d entry/oh_modules ] || ohpm install --all
"$D/tools/node/node.exe" "$D/tools/hvigor/bin/hvigorw.js" --mode module \
  -p product=default -p module=entry@default -p buildMode="$mode" assembleHap --no-daemon
hap="$stage/entry/build/default/outputs/default/entry-default-unsigned.hap"
[ -f "$hap" ] || { echo "no hap produced" >&2; exit 1; }
rev="$(git -C "$here" rev-parse --short HEAD)$(git -C "$here/.." diff --quiet HEAD -- . || echo -dirty)"
mkdir -p "$here/build/packages"
dest="$here/build/packages/PAL98HD-$bundle-$rev-unsigned.hap"
cp -f "$hap" "$dest"
sha256sum "$dest"
echo "unsigned hap: $dest"
