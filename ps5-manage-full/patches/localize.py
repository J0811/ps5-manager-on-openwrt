#!/usr/bin/env python3
"""Render only packaged interface text. Never process live HTML, logs or user data."""
import json
from pathlib import Path
import re
import sys

I18N = Path(__file__).resolve().parents[1] / "i18n"
LANGS = ("zh", "en", "ja")
# Delimiters surrounding HTML text, attributes, JS strings and substitutions.
TEXT = re.compile(r"""[^'"<>$\x60{}\n\r\\]+""")
HAN = re.compile(r"[\u4e00-\u9fff]")


def read(path):
    return path.read_text(encoding="utf-8")


def write(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(value, encoding="utf-8")


def catalog():
    rows = {}
    overrides = json.loads(read(I18N / "openwrt.json"))
    for path in sorted(I18N.glob("*.tsv")):
        for number, line in enumerate(read(path).splitlines(), 1):
            key, en, ja = line.split("\t")
            values = (overrides.get(key, key), en, ja)
            if key in rows or not key or not all(TEXT.fullmatch(t) and t.strip() for t in values):
                raise ValueError(f"{path}:{number}: duplicate key or invalid text {key!r}")
            rows[key] = dict(zip(LANGS, values))
    return rows


def translate(source, lang, rows):
    def render(match):
        text = match[0]
        key = text.strip()
        if key in rows:
            return text.replace(key, rows[key][lang])
        # These regexes identify upstream responses and file names in any locale.
        code = ("// ", "/* ", "fix.replace(/", "/不存在|找不到|not found/i", "/金手指|cheat|trainer/i")
        if HAN.search(key) and not any(token in key for token in code):
            raise ValueError(f"Missing interface translation for {key!r}")
        return text

    return "".join(line if line.lstrip().startswith(("//", "--", "/*", "* ", "<!--"))
                   else TEXT.sub(render, line) for line in source.splitlines(keepends=True))


def selector(lang):
    label, auto, prompt = {
        "zh": ("界面语言", "自动", "切换语言会刷新页面，未保存的更改可能丢失。继续吗？"),
        "en": ("Language", "Auto", "Switching languages reloads the page. Discard unsaved changes?"),
        "ja": ("表示言語", "自動", "言語を変更すると再読み込みされます。未保存の変更を破棄しますか？"),
    }[lang]
    return (f'<select data-ps5-language="{lang}" aria-label="{label}" title="{label}" data-reload="{prompt}">'
            f'<option value="">{auto} · {lang.upper()}</option><option value="zh">简体中文</option>'
            '<option value="en">English</option><option value="ja">日本語</option></select>')


def driver(menu=None):
    return read(I18N / "language.js").replace("__PS5_MENU__", json.dumps(menu)) + read(I18N / "runtime.js")


def luci(root, rows):
    lua = root / "luasrc"
    views = lua / "view/ps5-manage"
    assets = root / "htdocs/luci-static/resources/ps5-manage"
    controller = read(lua / "controller/ps5manage.lua")
    cbi = read(lua / "model/cbi/ps5manage.lua")
    menu = re.findall(r'"ps5-manage", "(\w+)"\},\s+(?:template|cbi)\("[^"]+"\), _\("([^"]+)"\)', controller)
    if len(menu) != 10:
        raise ValueError("Unexpected LuCI menu")
    # LuCI keeps Lua modules across requests. Store static data, never a chosen language.
    keys = sorted({match[0].strip() for match in TEXT.finditer(cbi + controller)
                   if HAN.search(match[0]) and match[0].strip() in rows})
    labels = ['return {']
    for lang in ("en", "ja"):
        labels.append(f'\t{lang} = {{')
        labels.extend(f'\t\t["{key}"] = "{rows[key][lang]}",' for key in keys)
        labels.append('\t},')
    write(lua / "ps5manage/labels.lua", "\n".join(labels + ["}", ""]))

    scripts = list(assets.glob("*.js"))
    for lang in LANGS:
        dest = assets if lang == "zh" else assets / lang
        if lang != "zh":
            for script in scripts:
                write(dest / script.name, translate(read(script), lang, rows))
        write(dest / "language.js", driver({slug: rows[key][lang] for slug, key in menu}))

    for view in views.glob("*.htm"):
        source = read(view)
        if view.stem == "common":
            src = re.search(r'<script src="[^"]+/api\.js\?[^"]+"></script>', source)[0]
            source = src.replace("/api.js", "/language.js") + "\n" + source
        for lang in LANGS:
            result = translate(source, lang, rows)
            if lang != "zh":
                result = result.replace("<%=resource%>/ps5-manage/", f"<%=resource%>/ps5-manage/{lang}/")
            picker = '<div style="text-align:right;margin:0.5em 0">' + selector(lang) + '</div>'
            if view.stem == "network_preview":
                result = picker + "\n" + result
            else:
                result = result.replace("<%+header%>", "<%+header%>\n" + picker)
            write(views / lang / view.name, result)
        # Use literal includes for both legacy and ucode-based LuCI dispatchers.
        write(view, '<% local lang = require("luci.ps5manage.language").current() %>'
              '<% if lang == "en" then %><%+ps5-manage/en/' + view.stem + '%>'
              '<% elseif lang == "ja" then %><%+ps5-manage/ja/' + view.stem + '%>'
              '<% else %><%+ps5-manage/zh/' + view.stem + '%><% end %>\n')


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Unexpected upstream Web source at {old!r}")
    return text.replace(old, new)


def web(root, rows):
    index = read(root / "index.html")
    index = once(index, 'systemctl disable --now ps5-manage-host ps5-manage ps5-manage-repo',
                 '/etc/init.d/ps5-manage stop\n/etc/init.d/ps5-manage disable')
    sources = {path.stem: read(path) for path in root.glob("*.js")}
    sources["core"] = once(sources["core"], 'super(message);', 'super(window.PS5Locale.message(message));')
    sources["settings"] = once(sources["settings"], 'function selfcheckItem(item) {',
                               'function selfcheckItem(item) {\n  item = window.PS5Locale.check(item);')
    info = once(sources["overview"], '[status.last_error, status.gateway_error]',
                '[status.last_error, status.gateway_error].map(window.PS5Locale.message)')
    info = re.sub(r"^  if \(names.length\) .*systemctl disable.*$", "", info, flags=re.M)
    sources["overview"] = re.sub(r"^  .*'info-units'.*$",
                                  "  $('info-units').textContent = '/etc/init.d/ps5-manage';", info, flags=re.M)
    for lang in LANGS:
        suffix = "" if lang == "zh" else "." + lang
        tag = "zh-CN" if lang == "zh" else lang
        for name, source in sources.items():
            result = translate(source, lang, rows).replace("'zh-CN'", f"'{tag}'")
            write(root / f"{name}{suffix}.js", result)
        page = translate(index, lang, rows).replace('lang="zh-CN"', f'lang="{tag}"')
        page = re.sub(r'<script src="/([\w-]+)\.js"', rf'<script src="/\1{suffix}.js"', page)
        page = page.replace('<script src="/core', '<script src="/ps5-language.js" defer></script>\n  <script src="/core')
        for marker in ('<h2 id="login-title">', '<div class="app-bar-actions">'):
            replacement = selector(lang) + marker if marker.startswith('<h2') else marker + selector(lang)
            page = once(page, marker, replacement)
        write(root / f"index{suffix}.html", page)
    write(root / "ps5-language.js", driver())
    css = root / "shell.css"
    write(css, read(css) + """
select[data-ps5-language] { width: auto; max-width: 9rem; min-height: 36px; font: inherit; }
.login-card select[data-ps5-language] { float: right; }
@media (max-width: 640px) {
  .app-bar { flex-wrap: wrap; }
  .app-bar-actions { max-width: 100%; flex-wrap: wrap; }
}
""")


if __name__ == "__main__":
    stage = Path(sys.argv[1])
    if not (stage / "web/index.html").is_file() or not (stage / "luci").is_dir():
        sys.exit("Expected an IPK staging directory")
    translations = catalog()
    luci(stage / "luci", translations)
    web(stage / "web", translations)
    print(f"Built zh/en/ja interfaces from {len(translations)} entries")
