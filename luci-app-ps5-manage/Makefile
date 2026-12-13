include $(TOPDIR)/rules.mk

# luci.mk defaults to $(notdir $(CURDIR)); when the app is mounted directly in
# package/ (not package/feeds/luci), set it explicitly so the target name matches.
LUCI_NAME:=luci-app-ps5-manage
LUCI_TITLE:=LuCI app for PS5 Manage Full
LUCI_DEPENDS:=+ps5-manage-full
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk
