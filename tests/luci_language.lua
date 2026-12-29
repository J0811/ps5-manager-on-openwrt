-- Test both kinds of LuCI request context without loading a system catalog.
local lang = dofile("ps5-manage-full/luci/luasrc/ps5manage/language.lua")
local context = { lang = "zh-cn" }
package.loaded["luci.i18n"] = { context = context }
package.loaded["luci.ps5manage.labels"] = {
	en = { ["设置"] = "Settings" }, ja = { ["设置"] = "設定" }
}
assert(lang.current() == "zh")
assert(lang.translator()("设置") == "设置")
context.lang = "ja"
assert(lang.translator()("设置") == "設定")
_G.L = { dispatcher = { lang = "en" } }
assert(lang.translator()("设置") == "Settings")
for code, expected in pairs({
	zh_cn = "zh", ["zh-TW"] = "zh", ["JA-jp"] = "ja", ["en-US"] = "en",
	auto = "ja", de = "en", ["../../ja"] = "en"
}) do
	L.dispatcher.lang = code
	assert(lang.current() == expected, code)
end
_G.L = nil
context.lang = nil
assert(lang.current() == "en")
print("LuCI language follows the current dispatcher or legacy catalog")
