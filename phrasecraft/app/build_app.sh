#!/bin/zsh
# Build PhraseCraft.app : self-contained (Python 3.11 + PyTorch + allin1 + Demucs + model weights + code inside),
# installed in /Applications. Works on any Apple-silicon Mac without this repo; data in ~/Music/PhraseCraft.
# Usage: phrasecraft/app/build_app.sh [--no-install] [--dmg]   (--dmg: also dist/PhraseCraft-<version>.dmg, to publish)
set -e
APPDIR=$(cd "$(dirname "$0")" && pwd)            # phrasecraft/app
TS=$(dirname "$APPDIR")                           # phrasecraft (engine)
ROOT=$(dirname "$TS")                             # repo
export PATH="$HOME/.cargo/bin:$PATH"
export RUSTFLAGS="--remap-path-prefix=$HOME=/build"     # no path of the build machine inside the app
export npm_config_cache="${TMPDIR:-/tmp}/phrasecraft-npm"   # ~/.npm may not be writable

echo "0/6 tests (copies de fichiers, rien n'est modifié)"
"$TS/.venv/bin/python" "$TS/tests/test_phrasecraft.py" > "${TMPDIR:-/tmp}/phrasecraft-tests.log" 2>&1 || { grep -E "ÉCHEC|réussis" "${TMPDIR:-/tmp}/phrasecraft-tests.log"; echo "tests en échec : construction annulée"; exit 1; }
grep "réussis" "${TMPDIR:-/tmp}/phrasecraft-tests.log"

echo "1/6 coquille Tauri"
cd "$APPDIR/tauri" && npm install --silent && npx tauri build > build.log 2>&1 || { tail -20 build.log; exit 1; }
APP="$APPDIR/tauri/src-tauri/target/release/bundle/macos/PhraseCraft.app"
ENG="$APP/Contents/Resources/engine"
rm -rf "$ENG"; mkdir -p "$ENG/code" "$ENG/models/hf"

echo "2/6 Python autonome"
PYHOME=$(sed -n 's/^home = //p' "$TS/.venv/pyvenv.cfg")       # .../cpython-3.11-macos-aarch64-none/bin
PYDIR=$(cd "$PYHOME/.." && pwd -P)
ditto "$PYDIR" "$ENG/python"

echo "3/6 paquets (torch, allin1, demucs, natten…)"
SP="$ENG/python/lib/python3.11/site-packages"
# not shipped: madmom's trained models (CC BY-NC-SA, non-commercial; allin1 only uses madmom's DBN post-processing,
# which loads no model file) and mutagen (GPL; only an old script in legacy/ uses it)
rsync -a --exclude '__pycache__' --exclude 'cmake' --exclude 'cmake-*' --exclude 'ninja' --exclude 'ninja-*' \
      --exclude '/madmom/models/**.pkl' --exclude '/mutagen' --exclude '/mutagen-*.dist-info' \
      "$TS/.venv/lib/python3.11/site-packages/" "$SP/"
# NATTEN was compiled here: its rpath points to the dev venv -> make it relative to the module, re-sign
for so in "$SP"/natten/libnatten*.so; do
  for rp in $(otool -l "$so" | awk '/LC_RPATH/{getline;getline;print $2}' | grep '^/'); do install_name_tool -delete_rpath "$rp" "$so"; done
  otool -l "$so" | grep -q "@loader_path/../torch/lib" || install_name_tool -add_rpath @loader_path/../torch/lib "$so"
  codesign --force -s - "$so"
done

echo "4/6 code"
cd "$ROOT"
git ls-files --cached --others --exclude-standard base phrasecraft | grep -E '^(base/.*\.py|phrasecraft/[^/]+\.py|phrasecraft/app/(engine|server|worker)\.py|phrasecraft/app/ui/.*|phrasecraft/models/.*)$' \
  | rsync -a --files-from=- "$ROOT/" "$ENG/code/"

echo "4b/6 Demucs en Core ML (puce graphique Apple)"
ML="$TS/models/htdemucs-core-fp32.mlpackage"
[ -d "$ML" ] || "$TS/.venv/bin/python" "$TS/coreml_demucs.py" --build "$ML" > /dev/null 2>&1
mkdir -p "$ENG/code/phrasecraft/models" && ditto "$ML" "$ENG/code/phrasecraft/models/htdemucs-core-fp32.mlpackage"

echo "5/6 poids des modèles (allin1 harmonix-fold0, Demucs htdemucs)"
HF=$(cd "$TS" && .venv/bin/python -c "from huggingface_hub import constants; print(constants.HF_HUB_CACHE)")
for repo in models--taejunkim--allinone models--adefossez--HTDemucs; do
  mkdir -p "$ENG/models/hf/$repo"
  cp -R "$HF/$repo/refs" "$ENG/models/hf/$repo/"
  for snap in "$HF/$repo"/snapshots/*; do
    d="$ENG/models/hf/$repo/snapshots/$(basename "$snap")"; mkdir -p "$d"
    for f in "$snap"/*; do
      case "$(basename "$f")" in harmonix-fold[1-7]*) continue;; esac   # only fold0 is used
      cp -L "$f" "$d/"
    done
  done
done

echo "5b/6 traces de la machine de construction"
"$TS/.venv/bin/python" "$APPDIR/scrub_bundle.py" "$ENG" "$PYDIR"

echo "6/6 signature + installation"
codesign --force --deep -s - "$APP"
if find "$APP" -type f -print0 | xargs -0 env LC_ALL=C grep -l -e "$HOME/" > /dev/null; then
  echo "chemin de la machine de construction encore dans l'app :"; find "$APP" -type f -print0 | xargs -0 env LC_ALL=C grep -l -e "$HOME/"; exit 1
fi
du -sh "$APP"
if [[ " $* " != *" --no-install "* ]]; then
  pkill -f "PhraseCraft.app/Contents/MacOS/phrasecraft" || true
  rm -rf /Applications/PhraseCraft.app && ditto "$APP" /Applications/PhraseCraft.app
  echo "installée : /Applications/PhraseCraft.app"
fi

if [[ " $* " == *" --dmg "* ]]; then
  echo "DMG"
  VER=$(sed -n "s/^VERSION = '\(.*\)'/\1/p" "$TS/paths.py")
  mkdir -p "$APPDIR/dist"; DMG="$APPDIR/dist/PhraseCraft-$VER.dmg"; rm -f "$DMG"
  # window with a background (drag arrow + the 3 first-launch steps, dmg/make_background.py) laid out by dmgbuild
  # (MIT, run by uv in its own environment, never shipped in the app)
  (cd "${TMPDIR:-/tmp}" && $(command -v uvx || echo ~/.local/bin/uvx) --from dmgbuild dmgbuild -s "$APPDIR/dmg/dmg_settings.py" \
      -D app="$APP" -D dir="$APPDIR/dmg" "PhraseCraft $VER" "$DMG" > /dev/null)
  du -h "$DMG"; shasum -a 256 "$DMG"
fi
