#!/usr/bin/env python3
"""从数据源和前端源文件生成 index.html。

背景
----
「社区二创」分区本来就是数据驱动的（``docs/community/_meta.json`` →
``build_cards.py``）。另外 4 个分区（角色设定图 / 萌娘百科 / 换装三视图 /
壁纸）原先是手写在 HTML 里的 —— 增删一张图要手抄 ``<figure>``、``srcset``、
``data-full``、宽高、``alt``，漏一个属性就是一处不一致。

本脚本把这 4 个分区也变成数据源驱动：

    docs/_gallery.json  +  docs/thumbs/_manifest.json  →  docs/index.html

``_gallery.json`` 只存元数据（标题、描述、作者、链接），缩略图档位一律
从 ``_manifest.json`` 算，与 ``sync_srcset.py`` 用的是同一套规则。页面的
CSS / 主交互脚本分别维护在 ``tools/frontend.css``、``tools/frontend.js``，
渲染时仍内联到页面，保持单文件、无外部依赖：

* ``src``       —— 不超过 960w 的最大档（没有则取最大档）
* ``srcset``    —— 全部档位
* ``data-full`` —— 最高档（灯箱大图）

渲染出来的仍是纯静态 HTML：零外部请求、关掉 JS 也能完整浏览。

用法::

    python tools/render.py           # 就地更新 docs/index.html
    python tools/render.py --check   # 只检查不修改（有差异时退出码 1）
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

try:
    from _console import configure_stdio
except ModuleNotFoundError:  # supports `python -m tools.<script>` too
    from tools._console import configure_stdio

configure_stdio()

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
DOCS_DIR = REPO_ROOT / "docs"
PAGE = DOCS_DIR / "index.html"
DATA = DOCS_DIR / "_gallery.json"
MANIFEST = DOCS_DIR / "thumbs" / "_manifest.json"
FRONTEND_CSS = TOOLS_DIR / "frontend.css"
FRONTEND_JS = TOOLS_DIR / "frontend.js"

#: 兜底 src 选用的目标宽度（与 sync_srcset.py 保持一致）
FALLBACK_WIDTH = 960

#: 所有图块共用的 sizes 表达式（≤560px 两列：列宽 = (100vw − 36 − 10) / 2）
SIZES = (
    "(max-width:560px) calc((100vw - 46px) / 2), (max-width:693px) calc(50vw - 25px), "
    "(max-width:1101px) calc(33.33vw - 22px), (max-width:1320px) calc(25vw - 25.5px), 305px"
)

#: 类型 key → 显示名（与 build_cards.TYPE_META 保持一致）
TYPE_LABELS = {
    "character": "立绘与插画",
    "meme": "表情包与梗图",
    "sheet": "设定与参考",
    "scene": "壁纸与场景",
}

SECTION_TEMPLATE = """  <section class="part" id="{anchor}">
    <h2>{heading}<span class="count">{count}</span></h2>
    <p class="note">{note}</p>
    <div class="grid">
{items}    </div>
  </section>"""

CARD_TEMPLATE = """      <figure class="card" data-type="{data_type}" data-author="{data_author}" data-ct="{data_ct}" data-src="{data_src}">
        <a class="shot" href="{orig}" target="_blank" rel="noreferrer"
           data-full="{data_full}"
           data-orig="{orig}"
           data-title="{data_title}"
           data-desc="{data_desc}"
           data-author="{data_author}"
           data-size="{width}×{height}" data-source="{source}">
          <img src="{src}"
               srcset="{srcset}"
               sizes="{sizes}"
               width="{width}" height="{height}" alt="{alt}"{loading_attr}{priority_attr} decoding="async" />
          <i class="type-pill" data-t="{data_type}" title="按类型筛选">{data_type_label}</i>
          <i class="src-badge">{data_src}</i>
        </a>
        <figcaption class="cap">
          <b>{title}</b><em class="by" data-author-click="{data_author}" title="按作者筛选">{author}</em>
        </figcaption>
      </figure>"""


def esc(value: str) -> str:
    return html.escape(value or "", quote=True)


def load_data() -> dict:
    if not DATA.exists():
        sys.exit(f"找不到 {DATA}，请先运行 python tools/extract_static.py --write")
    return json.loads(DATA.read_text(encoding="utf-8"))


def load_manifest() -> dict[str, dict]:
    if not MANIFEST.exists():
        sys.exit(f"找不到 {MANIFEST}，请先运行 python tools/make_thumbs.py")
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return {item["src"]: item for item in data["items"]}


def render_links(links: list[dict], orig: str) -> str:
    """渲染 figcaption 里的链接区；没有链接时给一个「原图」兜底。"""
    if not links:
        links = [{"href": orig, "label": "原图"}]
    out: list[str] = []
    for i, link in enumerate(links):
        prefix = "" if i == 0 else "\n            "
        out.append(
            f'{prefix}<a class="il" href="{esc(link["href"])}" target="_blank" '
            f'rel="noreferrer">{esc(link["label"])}</a>'
        )
    return "".join(out)


def render_card(item: dict, manifest: dict[str, dict], *, eager: bool = False, priority: bool = False,
                default_type: str = "character", src_label: str = "", ct_default: str = "na") -> str:
    orig = item["orig"]
    entry = manifest.get(orig)
    if entry is None:
        raise KeyError(
            f"缩略图清单里没有 {orig}，请先运行 python tools/make_thumbs.py 生成缩略图"
        )

    files = entry["files"]
    widths = [f["w"] for f in files]
    fallback = next((w for w in reversed(widths) if w <= FALLBACK_WIDTH), widths[-1])
    src = next(f["path"] for f in files if f["w"] == fallback)
    data_full = files[-1]["path"]
    srcset = ", ".join(f"{f['path']} {f['w']}w" for f in files)

    width = item.get("width") or entry.get("origW") or 0
    height = item.get("height") or entry.get("origH") or 0

    title = item.get("title", "")
    desc = item.get("desc", "")
    author = item.get("author", "")
    work_type = item.get("type") or default_type
    src_text = item.get("src") or src_label
    ct = item.get("ct") or ct_default
    loading_attr = "" if eager else ' loading="lazy"'
    priority_attr = ' fetchpriority="high"' if priority else ""

    return CARD_TEMPLATE.format(
        orig=esc(orig),
        data_full=esc(data_full),
        src=esc(src),
        srcset=esc(srcset),
        sizes=("(max-width:900px) calc(50vw - 23px), (max-width:1320px) calc(50vw - 33px), 627px"
               if orig.startswith("sheets/") else SIZES),
        source=esc(next((link["href"] for link in item.get("links", [])
                         if link.get("href", "").startswith("https://")), "")),
        width=width,
        height=height,
        title=esc(title),
        author=esc(author),
        data_title=esc(item.get("dataTitle", title)),
        data_desc=esc(item.get("dataDesc", desc)),
        data_author=esc(author),
        data_type=esc(work_type),
        data_type_label=esc(TYPE_LABELS.get(work_type, work_type)),
        data_ct=esc(ct),
        data_src=esc(src_text),
        alt=esc(item.get("alt") or title),
        loading_attr=loading_attr,
        priority_attr=priority_attr,
    )


def render_section(section: dict, manifest: dict[str, dict], *, eager_first: int = 0,
                   default_type: str = "character", src_label: str = "", ct_default: str = "na") -> str:
    items = section.get("items", [])
    cards = "\n".join(
        render_card(
            item, manifest,
            eager=i < eager_first, priority=i == 0 and eager_first > 0,
            default_type=default_type, src_label=src_label, ct_default=ct_default,
        )
        for i, item in enumerate(items)
    )
    count = section.get("count") or f"{len(items)} 张"
    heading = section.get("heading", "").replace("{n}", str(len(items)))
    return SECTION_TEMPLATE.format(
        anchor=section["anchor"],
        heading=esc(heading),
        count=esc(count),
        note=esc(section.get("note", "")),
        items=(cards + "\n") if cards else "",
    )


#: 各静态分区的类型 / 来源 / 创作方式默认值（单项可在 _gallery.json 里覆盖）
SECTION_DEFAULTS = {
    "sheets": ("sheet", "资产库", "ai"),
    "moegirl": ("character", "萌娘百科", "na"),
    "refs": ("sheet", "换装参考", "ai"),
    "wallpaper": ("scene", "官方壁纸", "na"),
}


def apply_sections(document: str, data: dict, manifest: dict[str, dict]) -> tuple[str, list[str]]:
    """按分区 id 替换整段 <section class="part">。"""
    changes: list[str] = []
    for idx, (key, section) in enumerate(data["sections"].items()):
        anchor = section["anchor"]
        pattern = re.compile(
            r'  <section class="part" id="' + re.escape(anchor) + r'">.*?\n  </section>',
            re.S,
        )
        if not pattern.search(document):
            raise KeyError(f"页面里找不到分区 {anchor}")
        default_type, src_label, ct_default = SECTION_DEFAULTS.get(key, ("character", "", "na"))
        eager_first = 2 if idx == 0 else 0   # 首屏前两张非懒加载
        new_html = pattern.sub(
            lambda _: render_section(
                section, manifest,
                eager_first=eager_first,
                default_type=default_type, src_label=src_label, ct_default=ct_default,
            ),
            document,
            count=1,
        )
        if new_html != document:
            changes.append(f"{key}: 已重渲染 {len(section.get('items', []))} 张")
            document = new_html
    return document, changes


#: README 统计表里各行对应的分区 key
README_ROWS = {
    "角色设定图": "sheets",
    "萌娘百科收录图": "moegirl",
    "换装三视图": "refs",
    "社区二创全集": "community",
    "场景壁纸": "wallpaper",
}


def counts(data: dict, community_count: int) -> dict[str, int]:
    """各分区的图数。"""
    result = {key: len(s.get("items", [])) for key, s in data["sections"].items()}
    result["community"] = community_count
    return result


def update_stats(document: str, data: dict, manifest: dict[str, dict], community_count: int,
                 *, check: bool = False) -> tuple[str, list[str]]:
    """同步页面顶部的总图数，以及 README 统计表里的数字。"""
    changes: list[str] = []
    tally = counts(data, community_count)
    total = sum(tally.values())

    # 页面顶部：<b id="stat-count">165</b>
    def replace_count(match: re.Match[str]) -> str:
        old = match.group(1)
        if old != str(total):
            changes.append(f"页面总图数 {old} → {total}")
        return f'<b id="stat-count">{total}</b>'

    document = re.sub(r'<b id="stat-count">(\d+)</b>', replace_count, document)

    # README 统计表
    readme_path = REPO_ROOT / "README.md"
    if readme_path.exists():
        original = readme_path.read_text(encoding="utf-8")
        readme = re.sub(r"<!-- gallery-count -->\d+<!-- /gallery-count -->",
                        f"<!-- gallery-count -->{total}<!-- /gallery-count -->", original)
        if readme != original:
            changes.append(f"README 首页作品数更新为 {total}")
        orig_bytes = sum(item.get("origBytes", 0) for item in manifest.values())

        for label, key in README_ROWS.items():
            if key not in tally:
                continue
            pattern = re.compile(r"(\| " + re.escape(label) + r" \| )(\d+)( \|)")

            def sub_row(m: re.Match[str]) -> str:
                new = str(tally[key])
                if m.group(2) != new:
                    changes.append(f"README {label} {m.group(2)} → {new}")
                return f"{m.group(1)}{new}{m.group(3)}"

            readme = pattern.sub(sub_row, readme, count=1)

        def sub_total(m: re.Match[str]) -> str:
            new = str(total)
            if m.group(1) != new:
                changes.append(f"README 合计 {m.group(1)} → {new}")
            return f"| **合计** | **{new}** |"

        readme = re.sub(r"\| \*\*合计\*\* \| \*\*(\d+)\*\* \|", sub_total, readme, count=1)
        mb_match = re.search(r"原图 ([\d.]+) MB", readme)
        new_mb = f"{orig_bytes / 1024 / 1024:.1f} MB"
        readme = re.sub(r"原图 [\d.]+ MB", f"原图 {new_mb}", readme)
        if mb_match and f"{mb_match.group(1)} MB" != new_mb:
            changes.append(f"README 原图体积 {mb_match.group(1)} MB → {new_mb}")   # 之前这处不入账，--check 验不到
        if not check and readme != original:
            readme_path.write_text(readme, encoding="utf-8")

    return document, changes


def render_header(data: dict, manifest: dict, works: dict) -> str:
    """近期收录只做入口，完整卡片与署名始终由社区分区维护。"""
    recent = []
    # 按入库顺序从新到旧，每位作者先展示一张，避免整栏都是同一个系列。
    newest = list(reversed(works.values()))
    authors = set()
    picks = []
    for work in newest:
        if work.get("author") not in authors:
            picks.append(work)
            authors.add(work.get("author"))
        if len(picks) == 5:
            break
    if len(picks) < 5:
        picks += [w for w in newest if w not in picks][:5 - len(picks)]
    for work in picks:
        item = manifest[work["file"]]
        tiers = item["files"][:2]
        srcset = ", ".join(f"{f['path']} {f['w']}w" for f in tiers)
        title = work["title"].rsplit(" · ", 1)[-1]
        recent.append(
            f'      <a class="recent-link" data-type="{esc(work.get("type", ""))}" href="#w-{esc(work["id"])}">'
            f'<img src="{esc(tiers[0]["path"])}" srcset="{esc(srcset)}" '
            f'sizes="(max-width:700px) 42vw, (max-width:1320px) 19vw, 240px" '
            f'width="{item["origW"]}" height="{item["origH"]}" alt="{esc(work["title"])}" />'
            f'<span><b>{esc(title)}</b><small>{esc(work.get("author") or "作者未知")}</small></span></a>'
        )
    links = [
        f'      <a href="{esc(link["href"])}" target="_blank" rel="noreferrer">'
        f'{esc(link["title"])} · {esc(link["author"])}（{esc(link["platform"])}）↗</a>'
        for link in data.get("communityLinks", [])
    ]
    return (TOOLS_DIR / "header.html").read_text(encoding="utf-8").format(
        total=sum(counts(data, len(works)).values()), recent="\n".join(recent), links="\n".join(links)
    )


def apply_frontend_assets(document: str) -> tuple[str, list[str]]:
    """Inject the maintained CSS/JS sources into the single-page artifact."""
    changes: list[str] = []
    css = FRONTEND_CSS.read_text(encoding="utf-8").rstrip("\n")
    js = FRONTEND_JS.read_text(encoding="utf-8").rstrip("\n")

    styles = list(re.finditer(r"<style>\n.*?\n</style>", document, re.S))
    if len(styles) != 1:
        raise KeyError(f"页面应有一个内联 <style> 块，实际 {len(styles)} 个")
    style = styles[0]
    if style.group(0) != "<style>\n" + css + "\n</style>":
        changes.append("前端 CSS: 已从 tools/frontend.css 同步")
    document = document[:style.start()] + "<style>\n" + css + "\n</style>" + document[style.end():]

    scripts = list(re.finditer(r"<script>\n.*?\n</script>", document, re.S))
    if len(scripts) != 2:
        raise KeyError(f"页面应有两个内联 <script> 块（主题初始化 + 前端逻辑），实际 {len(scripts)} 个")
    script = scripts[-1]
    replacement = "<script>\n" + js + "\n</script>"
    if script.group(0) != replacement:
        changes.append("前端 JS: 已从 tools/frontend.js 同步")
    document = document[:script.start()] + replacement + document[script.end():]
    return document, changes


def main() -> int:
    parser = argparse.ArgumentParser(description="从数据源和前端源文件渲染静态页面")
    parser.add_argument("--check", action="store_true", help="只检查不修改，有差异时退出码 1")
    args = parser.parse_args()

    document = PAGE.read_text(encoding="utf-8")
    data = load_data()
    manifest = load_manifest()

    try:
        new_document, changes = apply_frontend_assets(document)
        works = json.loads((DOCS_DIR / "community/_meta.json").read_text(encoding="utf-8"))["works"]
        start = new_document.index("  <header")
        end = new_document.index('  <main id="main">', start)
        header = render_header(data, manifest, works) + "\n"
        if new_document[start:end] != header:
            changes.append("页头与近期收录")
            new_document = new_document[:start] + header + new_document[end:]
        start = new_document.index("  <footer>")
        end = new_document.index("</footer>", start) + len("</footer>")
        footer = (TOOLS_DIR / "footer.html").read_text(encoding="utf-8").rstrip("\n")
        if new_document[start:end] != footer:
            changes.append("页脚与许可说明")
            new_document = new_document[:start] + footer + new_document[end:]
        new_document, section_changes = apply_sections(new_document, data, manifest)
        changes += section_changes
        new_document, stat_changes = update_stats(
            new_document, data, manifest, len(works), check=args.check
        )
        changes += stat_changes
    except KeyError as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1

    if not changes:
        print("静态分区已是最新 ✓")
        return 0
    if args.check:
        for c in changes:
            print(f"::error::{c}，请运行 python tools/render.py")
        return 1

    PAGE.write_text(new_document, encoding="utf-8")
    for c in changes:
        print(f"已更新 {c}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
