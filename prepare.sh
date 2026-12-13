#!/bin/sh
# Fetch upstream ps5-manage, the GPL manual host and dnspython, then patch
# policy.py for nftables-nojson.  Run this once before building the package.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REF=${PS5_MANAGE_REF:-main}
REPO=${PS5_MANAGE_REPO:-https://github.com/wujiezero/ps5-manage}
WORK="$ROOT/.prepare"
SRC="$ROOT/ps5-manage-full/src"

HOST_URL=${PS5_HOST_URL:-https://github.com/itsPLK/ps5-webkit-autoloader/releases/download/v0.8.4/webkit-autoloader-host_v0.8.4.py}
HOST_SHA="753f01f0092542078d8285d80b0c70fdf8b11d80ec6e982358d146e16bb5b108"

rm -rf "$WORK"
mkdir -p "$WORK" "$SRC"

echo "== clone ps5-manage ($REF)"
git clone --depth 1 --branch "$REF" "$REPO" "$WORK/upstream"

echo "== copy runtime"
rm -rf "$SRC/server" "$SRC/web" "$SRC/rulesets" "$SRC/titledb" "$SRC/vendor"
cp -r "$WORK/upstream/server" "$WORK/upstream/web" "$WORK/upstream/rulesets" "$WORK/upstream/titledb" "$SRC/"
cp "$WORK/upstream/LICENSE" "$SRC/LICENSE.ps5-manage" 2>/dev/null || true
cp -r "$WORK/upstream/LICENSES" "$SRC/" 2>/dev/null || true

echo "== fetch host.py"
curl -fsSL -o "$SRC/host.py" "$HOST_URL"
if command -v sha256sum >/dev/null 2>&1; then
    echo "$HOST_SHA  $SRC/host.py" | sha256sum -c -
else
    python3 - "$HOST_SHA" "$SRC/host.py" <<'PY'
import hashlib, sys
want, path = sys.argv[1], sys.argv[2]
got = hashlib.sha256(open(path, 'rb').read()).hexdigest()
if got != want:
    raise SystemExit(f'host.py sha256 mismatch: {got}')
print('host.py sha256 OK')
PY
fi

echo "== vendor dnspython"
python3 -m pip download dnspython==2.7.0 --no-deps -d "$WORK/pip" >/dev/null
python3 - "$WORK/pip" "$SRC/vendor" <<'PY'
import pathlib, sys, zipfile
pipdir, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
wheel = next(pipdir.glob('dnspython-*.whl'))
out.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(wheel) as zf:
    for name in zf.namelist():
        if name.startswith('dns/'):
            zf.extract(name, out)
        elif name.endswith('.dist-info/LICENSE'):
            (out / 'dnspython-LICENSE').write_bytes(zf.read(name))
print('dnspython vendored')
PY

echo "== patch policy.py for nftables-nojson"
python3 "$ROOT/ps5-manage-full/patches/apply_nojson.py" "$SRC"
python3 "$ROOT/ps5-manage-full/patches/apply_trust_local.py" "$SRC"

rm -rf "$WORK"
echo "== done: $SRC"
echo "Next: copy ps5-manage-full and luci-app-ps5-manage into the OpenWrt SDK, then build."
