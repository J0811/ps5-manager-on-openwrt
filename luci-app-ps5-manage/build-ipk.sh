#!/bin/sh
# Build luci-app-ps5-manage as an architecture-independent .ipk without the OpenWrt SDK.
set -eu
cd "$(dirname "$0")"

PKG=luci-app-ps5-manage
VER=0.1.0
REL=1
ARCH=all
OUT="$(cd .. && pwd)/out"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

mkdir -p "$STAGE/data/www/luci-static/resources" \
         "$STAGE/data/usr/lib/lua/luci/controller" \
         "$STAGE/data/usr/lib/lua/luci/view" \
         "$STAGE/data/usr/share/luci/menu.d" \
         "$STAGE/data/usr/share/rpcd/acl.d" \
         "$STAGE/control"

cp -a htdocs/luci-static/resources/ps5-manage "$STAGE/data/www/luci-static/resources/"
cp -a luasrc/controller/ps5manage.lua "$STAGE/data/usr/lib/lua/luci/controller/"
cp -a luasrc/view/ps5-manage "$STAGE/data/usr/lib/lua/luci/view/"
cp -a root/usr/share/luci/menu.d/luci-app-ps5-manage.json "$STAGE/data/usr/share/luci/menu.d/"
cp -a root/usr/share/rpcd/acl.d/luci-app-ps5-manage.json "$STAGE/data/usr/share/rpcd/acl.d/"

SIZE="$(du -sk "$STAGE/data" | awk '{print $1}')"

cat > "$STAGE/control/control" <<EOF
Package: $PKG
Version: $VER-r$REL
Depends: ps5-manage-full
Section: luci
Architecture: $ARCH
Installed-Size: $SIZE
Maintainer: ps5-manage-openwrt
Description: Native LuCI pages for PS5 Manage on OpenWrt (Lua LuCI).
EOF

cat > "$STAGE/control/postinst" <<'EOF'
#!/bin/sh
[ -n "$IPKG_INSTROOT" ] && exit 0
rm -rf /tmp/luci-* /tmp/luci-indexcache* 2>/dev/null
/etc/init.d/rpcd restart 2>/dev/null
/etc/init.d/uhttpd restart 2>/dev/null
exit 0
EOF

cat > "$STAGE/control/prerm" <<'EOF'
#!/bin/sh
[ -n "$IPKG_INSTROOT" ] && exit 0
rm -rf /tmp/luci-* /tmp/luci-indexcache* 2>/dev/null
exit 0
EOF

chmod 755 "$STAGE/control/postinst" "$STAGE/control/prerm"

( cd "$STAGE/data" && tar --owner=0 --group=0 --numeric-owner -czf "$STAGE/data.tar.gz" . )
( cd "$STAGE/control" && tar --owner=0 --group=0 --numeric-owner -czf "$STAGE/control.tar.gz" . )
printf '2.0\n' > "$STAGE/debian-binary"

mkdir -p "$OUT"
IPK="$OUT/${PKG}_${VER}-r${REL}_${ARCH}.ipk"
rm -f "$IPK"
( cd "$STAGE" && ar rc "$IPK" debian-binary control.tar.gz data.tar.gz )
echo "built: $IPK"
ls -l "$IPK"
