#!/bin/sh
# Stage dependencies and adapt the upstream server before replacing the previous build.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PIN=v1.19.1
PIN_COMMIT=1f45d02328d1f199b713f4ee4bba308b6563729c
REF=${PS5_MANAGE_REF:-$PIN}
REPO=${PS5_MANAGE_REPO:-https://github.com/wujiezero/ps5-manage}
DEST="$ROOT/ps5-manage-full/src"

case "${1:-}" in
--check)
    # Read release tags without replacing the runtime or executing upstream code.
    python3 - "$REPO" "$PIN" "$PIN_COMMIT" "$DEST/UPSTREAM" <<'PY'
import pathlib, re, subprocess, sys
repo, pin, commit, marker = sys.argv[1:]
refs = subprocess.check_output(['git', 'ls-remote', '--tags', repo, 'v*'], text=True)
tags = {}
for line in refs.splitlines():
    sha, name = line.split()
    match = re.fullmatch(r'refs/tags/(v[0-9]+\.[0-9]+\.[0-9]+)(\^\{\})?', name)
    if match:
        tag, peeled = match.groups()
        if peeled or tag not in tags:
            tags[tag] = sha
if tags.get(pin) != commit:
    raise SystemExit(f'Pinned tag {pin} missing or changed. Verify upstream before building.')
latest = max(tags, key=lambda tag: tuple(map(int, tag[1:].split('.'))))
print('Pinned:', pin, commit)
if pathlib.Path(marker).is_file():
    print('Prepared:', pathlib.Path(marker).read_text().strip())
print('Latest release tag:', latest, tags[latest])
if latest != pin:
    print(f'New release available. Review {pin}...{latest} before updating the pin.')
PY
    exit 0
    ;;
"") ;;
*) echo "usage: $0 [--check]" >&2; exit 2 ;;
esac

WORK=$(mktemp -d "$ROOT/.prepare.XXXXXXXX")
trap 'rm -rf "$WORK"' EXIT
SRC="$WORK/runtime"

HOST_URL=${PS5_HOST_URL:-https://github.com/itsPLK/ps5-webkit-autoloader/releases/download/v0.8.4/webkit-autoloader-host_v0.8.4.py}
HOST_SHA="753f01f0092542078d8285d80b0c70fdf8b11d80ec6e982358d146e16bb5b108"

mkdir -p "$SRC" "$DEST"

echo "== clone ps5-manage ($REF)"
git clone --depth 1 --branch "$REF" "$REPO" "$WORK/upstream"
REV=$(git -C "$WORK/upstream" rev-parse HEAD)
if [ "$REF" = "$PIN" ] && [ "$REV" != "$PIN_COMMIT" ]; then
    echo "Unexpected upstream $PIN commit: $REV" >&2
    exit 1
fi

echo "== backport selected fixes from wujiezero/ps5-manage 8311f02"
git -C "$WORK/upstream" apply "$ROOT/ps5-manage-full/patches/upstream-ab.patch"

echo "== copy runtime"
cp -r "$WORK/upstream/server" "$WORK/upstream/web" "$WORK/upstream/rulesets" "$WORK/upstream/titledb" "$SRC/"
cp "$WORK/upstream/LICENSE" "$SRC/LICENSE.ps5-manage"
cp -r "$WORK/upstream/LICENSES" "$SRC/"

echo "== fetch host.py"
curl --retry 2 -fsSL -o "$SRC/host.py" "$HOST_URL"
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

echo "== apply OpenWrt integration"
python3 "$ROOT/ps5-manage-full/patches/apply_openwrt.py" "$SRC"
python3 "$ROOT/ps5-manage-full/patches/apply_proxy.py" "$SRC"
python3 "$ROOT/ps5-manage-full/patches/apply_plugin_auto.py" "$SRC"
printf '%s %s\n' "$REF" "$REV" > "$SRC/UPSTREAM"

echo "== vendor dnspython"
python3 -m pip download dnspython==2.7.0 --only-binary=:all: --no-deps -d "$WORK/pip" >/dev/null
python3 - "$WORK/pip" "$SRC/vendor" <<'PY'
import pathlib, sys, zipfile
pipdir, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
wheel = next(pipdir.glob('dnspython-*.whl'))
out.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(wheel) as zf:
    for name in zf.namelist():
        if name.startswith('dns/'):
            zf.extract(name, out)
        elif '.dist-info/' in name and pathlib.Path(name).name.upper().startswith('LICENSE'):
            (out.parent / 'LICENSES' / 'dnspython-ISC.txt').write_bytes(zf.read(name))
print('dnspython vendored')
PY

mkdir "$WORK/previous"
for part in server web rulesets titledb vendor host.py LICENSE.ps5-manage LICENSES UPSTREAM; do
    if [ -e "$DEST/$part" ]; then mv "$DEST/$part" "$WORK/previous/"; fi
    mv "$SRC/$part" "$DEST/"
done
echo "== done: $DEST ($REV)"
echo "Next: run ./build-ipk.sh or build ps5-manage-full (including LuCI) with the OpenWrt SDK."
