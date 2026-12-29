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
    const standalone = filename.endsWith("/ps5-language.js");
    const match = filename.match(/ps5-manage\/(en|ja)\/language\.js$/);
    const active = match ? match[1] : "zh";
    for (const tag of ["ja", "en", "zh-CN"]) {
        const document = {
            documentElement: {lang: tag},
            querySelectorAll() { return []; },
            addEventListener() {},
            get cookie() { throw Error("Language must ignore cookies"); },
            set cookie(value) { throw Error("Unexpected cookie write"); }
        };
        const window = { addEventListener() {} };
        script.runInNewContext({window, document});
        assert.equal(window.PS5Locale.lang, standalone ? tag.split("-")[0] : active);
        assert.equal(typeof window.PS5Locale.check, "function");
    }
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
        page = files[WEB + "index" + suffix + ".html"]
        assert "data-ps5-language" not in page and login in page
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
            assert "data-ps5-language" not in view, name
            for src in re.findall(r'<script src="<%=resource%>/ps5-manage/([^"?]+)', view):
                assert STATIC + src in scripts and src.startswith(prefix), (name, src)
            for i, script in enumerate(re.findall(r"<script>(.*?)</script>", view, re.S)):
                scripts[f"{name}#{i}"] = re.sub(r"<%.*?%>", "placeholder", script)
    javascript(scripts)
    print(f"Three languages, router preferences and {len(scripts)} scripts passed")


if __name__ == "__main__":
    with tarfile.open(sys.argv[1], "r:gz") as package:
        payload = package.extractfile("./data.tar.gz").read()
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as data:
        check({m.name: data.extractfile(m).read().decode() for m in data
               if m.isfile() and m.name.startswith((LUA, WEB, STATIC))})
