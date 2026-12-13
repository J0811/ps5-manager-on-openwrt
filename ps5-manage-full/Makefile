include $(TOPDIR)/rules.mk

PKG_NAME:=ps5-manage-full
PKG_VERSION:=0.1.0
PKG_RELEASE:=1
PKG_LICENSE:=MIT GPL-3.0 ISC
PKG_MAINTAINER:=local
PKGARCH:=all

include $(INCLUDE_DIR)/package.mk

define Package/ps5-manage-full
  SECTION:=net
  CATEGORY:=Network
  TITLE:=PS5 Manage Full (policy DNS, gateway, User's Guide, repo)
  # python3-cryptography is installed from the target feed at runtime.
  # Building it in the SDK pulls in Rust, whose host LLVM download is broken
  # in the 24.10.5 feed; the test VM already has 41.0.7.
  DEPENDS:=+python3 +python3-sqlite3 +python3-openssl \
           +nftables-nojson +conntrack +openssl-util +curl +iptables
endef

define Package/ps5-manage-full/description
  Full ps5-manage stack for OpenWrt:
  - policy DNS on 5353 (DNAT for the PS5 only)
  - nftables gateway policy (patched for nftables-nojson)
  - User's Guide host on 9443 (DNAT .5:443 -> 9443)
  - payload repository on 8080
  - PS5 file/NAS/game management
  The upstream source must be prepared with ../prepare.sh before building.
endef

define Package/ps5-manage-full/conffiles
/etc/config/ps5-manage
/etc/ps5-manage/config.toml
endef

define Build/Prepare
	@[ -f ./src/server/server.py ] || { echo "src/server/server.py missing: run ../prepare.sh first"; exit 1; }
	mkdir -p $(PKG_BUILD_DIR)
	$(CP) ./src/. $(PKG_BUILD_DIR)/
endef

define Build/Compile
endef

define Package/ps5-manage-full/install
	$(INSTALL_DIR) $(1)/usr/lib/ps5-manage
	$(CP) $(PKG_BUILD_DIR)/server $(1)/usr/lib/ps5-manage/
	$(CP) $(PKG_BUILD_DIR)/web $(1)/usr/lib/ps5-manage/
	$(CP) $(PKG_BUILD_DIR)/rulesets $(1)/usr/lib/ps5-manage/
	$(CP) $(PKG_BUILD_DIR)/titledb $(1)/usr/lib/ps5-manage/
	$(CP) $(PKG_BUILD_DIR)/vendor $(1)/usr/lib/ps5-manage/
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/host.py $(1)/usr/lib/ps5-manage/host.py

	$(INSTALL_DIR) $(1)/etc/init.d
	$(INSTALL_BIN) ./files/ps5-manage.init $(1)/etc/init.d/ps5-manage
	$(INSTALL_BIN) ./files/ps5-manage-host.init $(1)/etc/init.d/ps5-manage-host
	$(INSTALL_BIN) ./files/ps5-manage-repo.init $(1)/etc/init.d/ps5-manage-repo

	$(INSTALL_DIR) $(1)/etc/config
	$(INSTALL_CONF) ./files/ps5-manage.uci $(1)/etc/config/ps5-manage
	$(INSTALL_DIR) $(1)/etc/ps5-manage
	$(INSTALL_CONF) ./files/ps5-manage.config.toml $(1)/etc/ps5-manage/config.toml
	$(INSTALL_BIN) ./files/ps5-manage-firewall.sh $(1)/etc/ps5-manage/firewall.sh

	$(INSTALL_DIR) $(1)/etc/uci-defaults
	$(INSTALL_BIN) ./files/90-ps5-manage $(1)/etc/uci-defaults/90-ps5-manage

	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) ./files/ps5-manage-doctor $(1)/usr/sbin/ps5-manage-doctor

	$(INSTALL_DIR) $(1)/srv/ps5-manage/payloads

	$(INSTALL_DIR) $(1)/www/cgi-bin
	$(INSTALL_BIN) ./files/ps5-manage-api $(1)/www/cgi-bin/ps5-manage-api
endef

$(eval $(call BuildPackage,ps5-manage-full))
