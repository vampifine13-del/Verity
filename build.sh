#!/usr/bin/env bash
# Собирает папку dist/Verity для Windows (запускается на Linux).
set -euo pipefail
ROOT="$PWD"; W="$ROOT/.build"; OUT="$ROOT/dist/Verity"
rm -rf "$W" "$ROOT/dist"; mkdir -p "$W/wh" "$OUT"

# 1. переносимый Python для Windows (с tkinter) из python-build-standalone
gh release download -R astral-sh/python-build-standalone -D "$W" \
  -p 'cpython-3.12.*-x86_64-pc-windows-msvc-install_only_stripped.tar.gz'
tar xzf "$W"/cpython-*.tar.gz -C "$W"
mv "$W/python" "$OUT/runtime"

# шахматный движок Stockfish (GPL-3, лицензия лежит рядом)
ASSETS=$(gh release view -R official-stockfish/Stockfish --json assets -q '.assets[].name')
echo "$ASSETS"
# имя архива меняется от версии к версии: берём Windows x86-64, лучше вариант avx2
SF=$( (grep -i win <<<"$ASSETS" | grep -i x86-64 | grep -i avx2; grep -i win <<<"$ASSETS" | grep -i x86-64) | head -1)
gh release download -R official-stockfish/Stockfish -D "$W/sf" -p "$SF"
(cd "$W/sf" && case "$SF" in *.zip) unzip -q "$SF" ;; *) tar xf "$SF" ;; esac)
mkdir -p "$OUT/engine"
cp "$(find "$W/sf" -iname '*.exe' | head -1)" "$OUT/engine/stockfish.exe"
find "$W/sf" \( -iname 'Copying*' -o -iname 'AUTHORS' \) -exec cp {} "$OUT/engine/" \;

# 2. библиотеки для Windows
python3 -m pip wheel -q --no-deps -w "$W/wh" -r requirements-src.txt
python3 -m pip install -q --no-deps --target "$OUT/lib" --platform win_amd64 --python-version 3.12 \
  --implementation cp --only-binary=:all: --find-links "$W/wh" -r requirements-win.txt

# 3. программа
cp -r app "$OUT/app"
cp "ПРОЧТИ.txt" "$OUT/"
(cd "$OUT/runtime" && rm -rf include libs Lib/test Lib/idlelib Lib/ensurepip)
mkdir -p "$OUT/runtime/Lib/site-packages"
printf '../../../lib\n' > "$OUT/runtime/Lib/site-packages/verity.pth"
find "$OUT" -name __pycache__ -type d -prune -exec rm -rf {} +
find "$OUT" -name '*.pdb' -delete

# 4. Verity.exe
python3 -m pip install -q ziglang
python3 -m ziglang rc launch.rc "$W/launch.res"
python3 -m ziglang cc -target x86_64-windows-gnu -municode -O2 -s -Wl,--subsystem,windows \
  -o "$OUT/Verity.exe" launch.c "$W/launch.res"
rm -f "$OUT"/*.pdb
(cd dist && zip -qr -9 Verity-Windows.zip Verity)
ls -lh dist/Verity-Windows.zip
