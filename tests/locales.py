"""Exercise the files actually shipped in both OpenWrt UIs, without a browser."""
import io
import json
import re
import subprocess
import sys
import tarfile

LUA = "./usr/lib/lua/luci/"
WEB = "./usr/lib/ps5-manage/web/"
STATIC = "./www/luci-static/resources/ps5-manage/"
VIEWS = LUA + "view/ps5-manage/"


def javascript(scripts):
    test = r"""
const vm = require("node:vm");
const assert = require("node:assert/strict");
const scripts = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
for (const [filename, code] of Object.entries(scripts)) {
    const script = new vm.Script(code, { filename });
    if (!filename.endsWith("language.js")) continue;
    const selectors = ["ja", "ja"].map(lang => ({
        dataset: { ps5Language: lang },
        addEventListener(name, fn) { this.change = fn; }
    }));
    const document = {
        cookie: "other=ja; ps5_language=ja",
        querySelectorAll: s => s.startsWith("select") ? selectors : [],
        addEventListener() {}
    };
    let reloads = 0;
    const window = { location: { reload() { reloads++; } }, addEventListener() {} };
    script.runInNewContext({window, document});
    assert.equal(window.PS5Locale.lang, "ja");
    assert.equal(typeof window.PS5Locale.check, "function");
    for (const el of selectors) {
        assert.equal(el.value, "ja");
        el.value = "en";
        el.change();
        assert.match(document.cookie, /^ps5_language=en; Path=\/; SameSite=Lax; Max-Age=31536000$/);
        el.value = "";
        el.change();
        assert.match(document.cookie, /Max-Age=0$/);
        el.value = "../";
        el.change();
    }
    assert.equal(reloads, 4);
}
"""
    subprocess.run(["node", "-e", test], input=json.dumps(scripts), text=True, check=True)


def check(files):
    scripts = {p: text for p, text in files.items() if p.endswith(".js")}
    for lang, login, title in (("zh", "管理员登录", "网络诊断"),
                               ("en", "Administrator sign-in", "Network diagnostics"),
                               ("ja", "管理者ログイン", "ネットワーク診断")):
        suffix = "" if lang == "zh" else "." + lang
        prefix = "" if lang == "zh" else lang + "/"
        picker = f'data-ps5-language="{lang}"'
        page = files[WEB + "index" + suffix + ".html"]
        assert page.count(picker) == 2 and login in page
        assert "家庭网络已关闭 IPv6" not in page and "systemctl" not in page
        sources = re.findall(r'<script src="/([^"]+)"', page)
        assert sources[:2] == ["ps5-language.js", "core" + suffix + ".js"]
        assert len(sources) == 17 and all(WEB + name in scripts for name in sources)
        assert f'["网络诊断"] = "{title}"' in files[LUA + "ps5manage/labels.lua"] or lang == "zh"
        path = VIEWS + lang + "/"
        assert title in files[path + "network_diag.htm"]
        assert f"/ps5-manage/{prefix}language.js?v=" in files[path + "common.htm"]
        for name, view in files.items():
            if not name.startswith(path):
                continue
            assert "@PS5_VERSION@" not in view
            if name.split("/")[-1] not in ("common.htm", "diagnostics_panel.htm"):
                assert picker in view, name
            for src in re.findall(r'<script src="<%=resource%>/ps5-manage/([^"?]+)', view):
                assert STATIC + src in scripts and src.startswith(prefix), (name, src)
            for i, script in enumerate(re.findall(r"<script>(.*?)</script>", view, re.S)):
                scripts[f"{name}#{i}"] = re.sub(r"<%.*?%>", "placeholder", script)
    javascript(scripts)
    print(f"Three languages, language switching and {len(scripts)} scripts passed")


if __name__ == "__main__":
    with tarfile.open(sys.argv[1], "r:gz") as package:
        payload = package.extractfile("./data.tar.gz").read()
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as data:
        check({m.name: data.extractfile(m).read().decode() for m in data
               if m.isfile() and m.name.startswith((LUA, WEB, STATIC))})
