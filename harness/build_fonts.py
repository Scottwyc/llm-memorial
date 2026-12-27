# -*- coding: utf-8 -*-
"""Build the self-hosted font subsets the stylesheet already asks for.

Why this exists as a build step rather than a one-off: the stylesheet has
always named "Noto Serif SC" and "JetBrains Mono" first in its stacks, and with
nothing installed locally every page silently fell through to a system font.
The intended typography was never actually rendering.

Design decisions worth knowing before you change this:

* Source fonts are NOT committed. Noto Serif SC alone is 11 MB. They are
  fetched into fonts-src/ (gitignored) and checked against a pinned SHA256, so
  a build cannot quietly start shipping somebody else's binary.
* The subset is built from the characters the shipped site actually renders:
  the static files under site/ plus every string in data/site.json. A static
  site may do this. It means the subset must be rebuilt whenever the data
  changes -- run this right after build_data.py.
* Whole-site coverage costs 440 KB woff2 for ~2.3k glyphs. Measured, not
  estimated. Per-glyph figures taken from a small subset overstate large ones
  by more than an order of magnitude, because fixed table overhead dominates.
* Both fonts are SIL OFL. The licence text and provenance go in
  THIRD_PARTY_NOTICES/INDEX.md; shipping a subset without them is a licence
  violation, not a formality.

Usage:  python harness/build_fonts.py
"""
import hashlib
import io
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")
ASSETS = os.path.join(SITE, "assets")
FONTS_DIR = os.path.join(ASSETS, "fonts")
SRC_DIR = os.path.join(ROOT, "fonts-src")
CSS_PATH = os.path.join(ASSETS, "memorial.css")
DATA = os.path.join(ROOT, "data", "site.json")

UA = {"User-Agent": "llm-memorial/0.1 font-build"}

# Pinned by content hash. If an upstream file changes, this build fails loudly
# instead of shipping a different typeface under the same name.
FONTS = [
    {
        "name": "NotoSerifSC-Regular",
        "family": "Noto Serif SC",
        "weight": 400,
        "out": "noto-serif-sc-400.woff2",
        "sha256": "e8f396decc1f0963a016a989c3d8852e863d1350996f573860a80767c83a1cd3",
        "suffix": ".otf",
        "urls": [
            "https://raw.githubusercontent.com/notofonts/noto-cjk/main/"
            "Serif/SubsetOTF/SC/NotoSerifSC-Regular.otf",
        ],
        "licence": "SIL Open Font License 1.1",
    },
    {
        "name": "JetBrainsMono",
        "family": "JetBrains Mono",
        "weight": 400,
        "out": "jetbrains-mono-400.woff2",
        "sha256": "48715a42ec242c21e9f02692891e147d022299a52e48d5e413e1a942193ffeda",
        "suffix": ".ttf",
        "variable": True,
        "urls": [
            "https://raw.githubusercontent.com/google/fonts/main/"
            "ofl/jetbrainsmono/JetBrainsMono%5Bwght%5D.ttf",
        ],
        "licence": "SIL Open Font License 1.1",
    },
]

# A codepoint needs a glyph somewhere in the CSS stack, not in every subset.
# JetBrains Mono is Latin-only by design and CJK in a metadata line falls to the
# next family; that is the design, not a defect. So the invariant is per role:
# the serif subset, which carries all body text, must cover Chinese. Anything
# outside these blocks that no subset carries is reported and left to the
# platform font, which is what readers of emoji and subscripts expect anyway.
REQUIRED_OF_SERIF = (
    (0x2018, 0x201D),   # curly quotes
    (0x2013, 0x2014),   # en and em dash
    (0x2026, 0x2026),   # ellipsis
    (0x3000, 0x303F),   # CJK punctuation and symbols
    (0x3400, 0x4DBF),   # extension A
    (0x4E00, 0x9FFF),   # unified
    (0xF900, 0xFAFF),   # compatibility ideographs
    (0xFF00, 0xFFEF),   # half and full width forms
)
SERIF_OUT = "noto-serif-sc-400.woff2"


def required_block(c):
    return any(lo <= c <= hi for lo, hi in REQUIRED_OF_SERIF)


def log(msg):
    print(msg, flush=True)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_source(spec):
    os.makedirs(SRC_DIR, exist_ok=True)
    dest = os.path.join(SRC_DIR, spec["name"] + spec["suffix"])
    if os.path.isfile(dest):
        got = sha256(dest)
        if got == spec["sha256"]:
            log("  源文件已就位 %s" % os.path.basename(dest))
            return dest
        log("  !! 本地源文件哈希不符，重新取回（期望 %s…，实得 %s…）"
            % (spec["sha256"][:12], got[:12]))
        os.remove(dest)
    for url in spec["urls"]:
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=240) as r:
                data = r.read()
        except (urllib.error.URLError, OSError) as exc:
            log("  取回失败 %s :: %s" % (url[:78], exc.__class__.__name__))
            continue
        got = hashlib.sha256(data).hexdigest()
        if got != spec["sha256"]:
            log("  !! 拒绝采用：哈希不符 期望 %s 实得 %s" % (spec["sha256"], got))
            continue
        with open(dest, "wb") as fh:
            fh.write(data)
        log("  取回 %s  %.1f MB  sha256 校验通过"
            % (os.path.basename(dest), len(data) / 1048576.0))
        return dest
    raise SystemExit("FATAL: 取不到 %s 的可信源文件" % spec["name"])


def strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            for s in strings(v):
                yield s
    elif isinstance(obj, list):
        for v in obj:
            for s in strings(v):
                yield s


def build_charset():
    """Every character the shipped site can render, and nothing more."""
    chars = set()
    n_files = 0
    for root, dirs, files in os.walk(SITE):
        dirs[:] = [d for d in dirs if d not in ("_dev", "fonts")]
        for fn in files:
            if fn.endswith((".html", ".js", ".css")):
                text = io.open(os.path.join(root, fn), encoding="utf-8").read()
                chars.update(text)
                n_files += 1
    if not os.path.isfile(DATA):
        raise SystemExit("FATAL: 没有 data/site.json，先跑 build_data.py")
    site = json.load(io.open(DATA, encoding="utf-8"))
    n_ans = len(site.get("answers") or [])
    for s in strings(site):
        chars.update(s)
    # Always present regardless of data: ASCII, and the CJK punctuation the
    # interface uses for separators. Cheap insurance against a data rebuild
    # dropping a glyph the chrome needs.
    chars.update(chr(c) for c in range(0x20, 0x7F))
    chars.update("，。、：；！？（）《》【】…—·％℃")
    log("  来源 %d 个静态文件 + site.json（%d 条回答）" % (n_files, n_ans))
    return "".join(sorted(chars))


def instance_if_variable(path, weight, tag):
    from fontTools import ttLib
    from fontTools.varLib import instancer
    probe = ttLib.TTFont(path, fontNumber=0, lazy=True)
    variable = "fvar" in probe
    probe.close()
    if not variable:
        return path
    out = os.path.join(SRC_DIR, "%s-%d%s"
                       % (tag, weight, os.path.splitext(path)[1]))
    f = ttLib.TTFont(path, fontNumber=0)
    instancer.instantiateVariableFont(f, {"wght": weight}, inplace=True)
    f.save(out)
    f.close()
    log("  可变字体实例化 wght=%d -> %s" % (weight, os.path.basename(out)))
    return out


def subset(src, text_file, out):
    cmd = [sys.executable, "-m", "fontTools.subset", src,
           "--text-file=%s" % text_file,
           "--output-file=%s" % out,
           "--flavor=woff2",
           "--layout-features=*",
           "--name-IDs=1,2,3,4,5,6",
           "--desubroutinize",
           "--no-hinting"]
    r = subprocess.run(cmd, capture_output=True, cwd=ROOT)
    if r.returncode != 0:
        raise SystemExit("FATAL pyftsubset: "
                         + r.stderr.decode("utf-8", "replace")[-600:])
    return os.path.getsize(out)


def coverage(out, want):
    from fontTools.ttLib import TTFont
    f = TTFont(out)
    have = set()
    for t in f["cmap"].tables:
        have.update(t.cmap.keys())
    f.close()
    return set(ord(c) for c in want) - have


def write_face(specs):
    """Replace the generated @font-face block inside memorial.css.

    Inlined rather than a second stylesheet: this is a zero-build site with
    seven pages and one render-blocking request already. A second one for a
    dozen lines is not worth the round trip.
    """
    begin = "/* == fonts:begin 由 harness/build_fonts.py 生成，勿手改 =="
    end = "/* == fonts:end == */"
    body = [begin + " */"]
    for s in specs:
        body.append('@font-face {')
        body.append('  font-family: "%s";' % s["family"])
        body.append('  font-style: normal;')
        body.append('  font-weight: %d;' % s["weight"])
        body.append('  font-display: swap;')
        body.append('  src: url("fonts/%s") format("woff2");' % s["out"])
        body.append('}')
    body.append(end)
    block = "\n".join(body)

    css = io.open(CSS_PATH, encoding="utf-8").read()
    i = css.find(begin)
    j = css.find(end)
    if i >= 0 and j > i:
        j += len(end)
        css = css[:i] + block + css[j:]
    else:
        # Anchor after the :root block so the tokens above stay readable.
        marker = "* { box-sizing: border-box; }"
        if marker not in css:
            raise SystemExit("FATAL: memorial.css 里找不到插入点")
        css = css.replace(marker, block + "\n\n" + marker, 1)
    io.open(CSS_PATH, "w", encoding="utf-8").write(css)
    log("  @font-face 已写入 %s" % os.path.relpath(CSS_PATH, ROOT))


def check_only():
    """Verify the committed subsets against the current text. No download, no
    write, non-zero exit when the shipped fonts cannot render the site.

    This is the check CI runs. A data rebuild adds characters, and a subset
    that was not rebuilt afterwards fails silently in the browser, so the
    invariant has to be machine-checked.
    """
    log("=" * 66)
    log("build_fonts --check")
    log("=" * 66)
    charset = build_charset()
    missing = coverage(os.path.join(FONTS_DIR, SERIF_OUT), charset)
    hard = sorted(c for c in missing if required_block(c))
    log("  %s 覆盖 %d / %d 个码位"
        % (SERIF_OUT, len(charset) - len(missing), len(charset)))
    if hard:
        log("  必须覆盖而缺失 %d 个：%s"
            % (len(hard), " ".join("U+%04X(%s)" % (c, chr(c)) for c in hard[:20])))
        raise SystemExit("FATAL: 已提交的字形子集渲染不了当前文本。"
                         "重跑 python harness/build_fonts.py 并把产物一起提交。")
    log("  无必须覆盖而缺失的码位，检查通过")
    return 0


def main():
    if "--check" in sys.argv:
        sys.exit(check_only())
    os.makedirs(FONTS_DIR, exist_ok=True)
    log("=" * 66)
    log("build_fonts")
    log("=" * 66)
    log("[1/4] 字符集")
    charset = build_charset()
    cjk = [c for c in charset if 0x4E00 <= ord(c) <= 0x9FFF]
    log("  %d 个字符，其中汉字 %d" % (len(charset), len(cjk)))
    text_file = os.path.join(SRC_DIR, "charset.txt")
    io.open(text_file, "w", encoding="utf-8").write(charset)

    log("[2/4] 源文件")
    for spec in FONTS:
        spec["src"] = ensure_source(spec)

    log("[3/4] 子集")
    tmp_charset = text_file
    for spec in FONTS:
        src = instance_if_variable(spec["src"], spec["weight"], spec["name"])
        out = os.path.join(FONTS_DIR, spec["out"])
        n = subset(src, tmp_charset, out)
        spec["bytes"] = n
        log("  %-28s %7.1f KB" % (spec["out"], n / 1024.0))

    log("[4/4] 覆盖检查")
    serif_missing = coverage(os.path.join(FONTS_DIR, SERIF_OUT), charset)
    hard = sorted(c for c in serif_missing if required_block(c))
    soft = sorted(c for c in serif_missing if not required_block(c))
    log("  %s 覆盖 %d / %d 个码位"
        % (SERIF_OUT, len(charset) - len(serif_missing), len(charset)))
    log("  必须覆盖而缺失：%d" % len(hard))
    if hard:
        log("     %s" % " ".join("U+%04X(%s)" % (c, chr(c)) for c in hard[:20]))
    log("  交给平台字体：%d（emoji、符号、下标，按字族栈回退，非缺陷）" % len(soft))
    if soft:
        log("     %s" % " ".join("U+%04X" % c for c in soft[:24]))
    for spec in FONTS:
        if spec["out"] == SERIF_OUT:
            continue
        m = coverage(os.path.join(FONTS_DIR, spec["out"]), charset)
        ascii_missing = [c for c in m if 0x20 <= c < 0x7F]
        log("  %s 缺 ASCII %d 个（拉丁字形字体，中文由字族栈下一档承担）"
            % (spec["out"], len(ascii_missing)))
    if hard:
        raise SystemExit("FATAL: 正文字体缺中文字形，上线会出豆腐块")

    write_face(FONTS)
    total = sum(s["bytes"] for s in FONTS)
    log("")
    log("完成。字体合计 %.1f KB" % (total / 1024.0))
    log("提示：data/site.json 变了就要重跑本脚本，否则新出现的汉字会掉回系统字体。")


if __name__ == "__main__":
    main()
