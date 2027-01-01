#!/usr/bin/env bash
# Собирает папку dist/Verity для Windows (запускается на Linux).
set -euo pipefail
ROOT="$PWD"; W="$ROOT/.build"; OUT="$ROOT/dist/Verity"
rm -rf "$W" "$ROOT/dist"; mkdir -p "$W/mm" "$W/wh" "$OUT"

# 1. Python с tkinter для Windows из conda-forge
B=https://conda.anaconda.org/conda-forge
curl -fsSL "$B/linux-64/current_repodata.json" -o "$W/rd.json"
PKG=$(python3 - "$W/rd.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
p = {**d.get("packages", {}), **d.get("packages.conda", {})}
print(max((v.get("timestamp", 0), k) for k, v in p.items()
          if v["name"] == "micromamba" and k.endswith(".tar.bz2"))[1])
PY
)
curl -fsSL "$B/linux-64/$PKG" | tar xj -C "$W/mm"
"$W/mm/bin/micromamba" create -y -q --platform win-64 -r "$W/root" -p "$OUT/runtime" \
  -c conda-forge --override-channels python=3.12 tk ca-certificates

# 2. библиотеки для Windows
python3 -m pip wheel -q --no-deps -w "$W/wh" -r requirements-src.txt
python3 -m pip install -q --no-deps --target "$OUT/lib" --platform win_amd64 --python-version 3.12 \
  --implementation cp --only-binary=:all: --find-links "$W/wh" -r requirements-win.txt

# 3. программа
cp -r app "$OUT/app"
cp "ПРОЧТИ.txt" "$OUT/"
(cd "$OUT/runtime" && rm -rf conda-meta include Library/include libs Tools Lib/test Lib/idlelib Lib/ensurepip Library/lib/*.lib)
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
