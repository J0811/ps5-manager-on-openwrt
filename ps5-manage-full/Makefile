include $(TOPDIR)/rules.mk

PKG_NAME:=ps5-manage-full
PKG_VERSION:=0.3.5
PKG_RELEASE:=1
PKG_LICENSE:=MIT GPL-3.0 ISC
PKG_MAINTAINER:=local

include $(INCLUDE_DIR)/package.mk

define Package/ps5-manage-full
  SECTION:=net
  CATEGORY:=Network
  TITLE:=PS5 Manage with LuCI, policy DNS, storage and web management
  PKGARCH:=all
  # The legacy standalone UI owns the same LuCI paths and must be removed first.
  CONFLICTS:=luci-app-ps5-manage
  # The target feed supplies cryptography, without building Rust in the SDK.
  EXTRA_DEPENDS:=python3-cryptography
  DEPENDS:=+python3 +python3-sqlite3 +python3-openssl \
           +nftables +conntrack +openssl-util +curl +ca-bundle \
           +luci-compat +luci-lua-runtime +luci-lib-nixio +luci-lib-jsonc
endef

define Package/ps5-manage-full/description
  Full ps5-manage stack for OpenWrt:
  - LuCI pages, local API bridge and standalone web UI
  - optional policy DNS on 15353 (DNAT for the PS5 only)
  - nftables gateway policy (patched for nftables-nojson)
  - User's Guide host on 9443 (only for the configured console)
  - payload repository on 8080
  - PS5 file/NAS/game management
  Run ../prepare.sh before copying into the SDK if src/UPSTREAM is missing.
endef

define Package/ps5-manage-full/conffiles
/etc/config/ps5-manage
/etc/ps5-manage/config.toml
endef

define Package/ps5-manage-full/postinst
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] && exit 0
rm -f /tmp/luci-indexcache /tmp/luci-indexcache.*
rm -rf /tmp/luci-modulecache
/etc/init.d/rpcd reload 2>/dev/null
exit 0
endef

Package/ps5-manage-full/postrm = $(Package/ps5-manage-full/postinst)

define Build/Prepare
	@[ -s ./src/UPSTREAM ] || { echo "Run ../prepare.sh to prepare the OpenWrt runtime first"; exit 1; }
	@grep -qF 'admin.plugin_schedule.start(' ./src/server/server.py || { echo "Run ../prepare.sh to refresh OpenWrt patches"; exit 1; }
	mkdir -p $(PKG_BUILD_DIR)/vendor
	$(CP) ./src/server ./src/web ./src/titledb ./src/rulesets ./src/LICENSES $(PKG_BUILD_DIR)/
	$(CP) ./src/vendor/dns $(PKG_BUILD_DIR)/vendor/
	$(CP) ./src/UPSTREAM ./src/LICENSE.ps5-manage ./src/host.py $(PKG_BUILD_DIR)/
	$(CP) ./luci $(PKG_BUILD_DIR)/
	$(SED) 's|@PS5_VERSION@|$(PKG_VERSION)-r$(PKG_RELEASE)|g' $(PKG_BUILD_DIR)/luci/luasrc/view/ps5-manage/*.htm
	python3 ./patches/localize.py $(PKG_BUILD_DIR)
endef

define Build/Compile
endef

define Package/ps5-manage-full/install
	$(INSTALL_DIR) $(1)/usr/lib/lua/luci
	$(CP) $(PKG_BUILD_DIR)/luci/luasrc/. $(1)/usr/lib/lua/luci/
	$(INSTALL_DIR) $(1)/www
	$(CP) $(PKG_BUILD_DIR)/luci/htdocs/. $(1)/www/
	$(INSTALL_DIR) $(1)/usr/share/rpcd/acl.d
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/luci/root/usr/share/rpcd/acl.d/luci-app-ps5-manage.json $(1)/usr/share/rpcd/acl.d/luci-app-ps5-manage.json

	$(INSTALL_DIR) $(1)/usr/lib/ps5-manage
	$(CP) $(PKG_BUILD_DIR)/server $(1)/usr/lib/ps5-manage/
	$(INSTALL_DATA) ./files/openwrt_runtime.py $(1)/usr/lib/ps5-manage/server/openwrt_runtime.py
	$(INSTALL_DATA) ./files/openwrt_proxy.py $(1)/usr/lib/ps5-manage/server/openwrt_proxy.py
	$(INSTALL_DATA) ./files/openwrt_plugin_auto.py $(1)/usr/lib/ps5-manage/server/openwrt_plugin_auto.py
	$(INSTALL_DATA) ./files/openwrt_plugin_sync.py $(1)/usr/lib/ps5-manage/server/openwrt_plugin_sync.py
	$(INSTALL_DATA) ./files/openwrt_proxy_detect.py $(1)/usr/lib/ps5-manage/server/openwrt_proxy_detect.py
	$(INSTALL_DATA) ./files/openwrt_network.py $(1)/usr/lib/ps5-manage/server/openwrt_network.py
	$(INSTALL_DATA) ./files/openwrt_catalog.py $(1)/usr/lib/ps5-manage/server/openwrt_catalog.py
	$(INSTALL_DATA) ./files/ps5-manage-common.sh $(1)/usr/lib/ps5-manage/common.sh
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/UPSTREAM $(1)/usr/lib/ps5-manage/UPSTREAM
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/LICENSE.ps5-manage $(1)/usr/lib/ps5-manage/LICENSE.ps5-manage
	$(CP) $(PKG_BUILD_DIR)/LICENSES $(1)/usr/lib/ps5-manage/
	$(CP) $(PKG_BUILD_DIR)/web $(1)/usr/lib/ps5-manage/
	$(CP) $(PKG_BUILD_DIR)/rulesets $(1)/usr/lib/ps5-manage/
	$(CP) $(PKG_BUILD_DIR)/titledb $(1)/usr/lib/ps5-manage/
	$(INSTALL_DIR) $(1)/usr/lib/ps5-manage/vendor
	$(CP) $(PKG_BUILD_DIR)/vendor/dns $(1)/usr/lib/ps5-manage/vendor/
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/host.py $(1)/usr/lib/ps5-manage/host.py

	$(INSTALL_DIR) $(1)/etc/init.d
	$(INSTALL_BIN) ./files/ps5-manage.init $(1)/etc/init.d/ps5-manage
	$(INSTALL_BIN) ./files/ps5-manage-host.init $(1)/etc/init.d/ps5-manage-host
	$(INSTALL_BIN) ./files/ps5-manage-repo.init $(1)/etc/init.d/ps5-manage-repo

	$(INSTALL_DIR) $(1)/etc/config
	$(INSTALL_CONF) ./files/ps5-manage.uci $(1)/etc/config/ps5-manage
	$(INSTALL_DIR) $(1)/etc/ps5-manage
	$(INSTALL_CONF) ./files/ps5-manage.config.toml $(1)/etc/ps5-manage/config.toml

	$(INSTALL_DIR) $(1)/etc/uci-defaults
	$(INSTALL_BIN) ./files/90-ps5-manage $(1)/etc/uci-defaults/90-ps5-manage

	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) ./files/ps5-manage-doctor $(1)/usr/sbin/ps5-manage-doctor

	$(INSTALL_DIR) $(1)/srv/ps5-manage/payloads
endef

$(eval $(call BuildPackage,ps5-manage-full))
