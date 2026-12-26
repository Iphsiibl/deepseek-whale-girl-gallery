#!/usr/bin/env python3
"""从出处文件生成页面上的「社区二创」分区。

社区作品有 140+ 件，手写 HTML 在这个量级必然失控。这里用生成器保证
「页面 == 出处文件 == 缩略图清单」三者永远一致。

数据来源
--------
* ``docs/community/_meta.json``  —— ``import_upstream.py`` 写出的逐图出处
  （标题 / 作者 / 来源 / 投稿 issue / 创作类型 / 尺寸 / 许可）
* ``docs/thumbs/_manifest.json`` —— ``make_thumbs.py`` 写出的档位清单

设计契约见 ``docs/design/community-redesign.md``：主轴按**内容类型**分流
（解决"角色内容太多"），副轴按**作者**分栏。

用法
----
    python tools/build_cards.py            # 生成/更新 docs/index.html
    python tools/build_cards.py --check    # 只检查是否已是最新（CI 用）
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
from pathlib import Path

try:
    from _console import configure_stdio
    from work_identity import image_id
except ModuleNotFoundError:  # supports `python -m tools.<script>` too
    from tools._console import configure_stdio
    from tools.work_identity import image_id

configure_stdio()

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
DOCS_DIR = REPO_ROOT / "docs"
PAGE = DOCS_DIR / "index.html"
META_PATH = DOCS_DIR / "community" / "_meta.json"
MANIFEST_PATH = DOCS_DIR / "thumbs" / "_manifest.json"

BEGIN_MARK = "<!-- BEGIN:community-section -->"
END_MARK = "<!-- END:community-section -->"

#: 排除项：上游的这张是本站「萌娘百科」原立绘的**低分辨率副本**（750×1344
#: vs 本站 1152×2048），展示低清版会拉低画质，保留本站高清版即可。
EXCLUDE_IDS: dict[str, str] = {
    "community-2026-09-29": "本站 moegirl/02-nvpu-whale-girl.png 为同一作品的高清版，不重复收录",
}

#: 与页面其它卡片一致的 sizes 声明（≤560px 两列：列宽 = (100vw − 36 − 10) / 2）
SIZES_ATTR = (
    "(max-width:560px) calc((100vw - 46px) / 2), (max-width:693px) calc(50vw - 25px), "
    "(max-width:1101px) calc(33.33vw - 22px), (max-width:1320px) calc(25vw - 25.5px), 305px"
)

UNKNOWN_AUTHOR = "作者未知（上游未标注）"
#: 上游没标作者的作品在出处文件里的实际写法（历史数据直接写「作者未知」）
UNKNOWN_AUTHOR_PREFIX = "作者未知"


def is_unknown_author(author: str) -> bool:
    """作者名是否代表「上游未标注」——这类作品统一收到分区末尾。"""
    return author.startswith(UNKNOWN_AUTHOR_PREFIX)

#: 内容类型（主轴）。判定顺序即优先级。
TYPE_META: dict[str, tuple[str, str]] = {
    # type: (显示名, 说明)
    "sheet": ("设定与参考", "三视图与设定集"),
    "character": ("立绘与插画", "单角色插画 / 立绘"),
    "meme": ("表情包与梗图", "梗图与表情包"),
    "scene": ("壁纸与场景", "背景与场景"),
}
#: 全站类型顺序（页面分组、筛选 chips、类型视图、署名墙统一用它）
TYPE_ORDER = ("sheet", "character", "meme", "scene")

#: 同一投稿 ≥ 多少件才算一个系列
SERIES_MIN = 3

#: 创作方式归一化（只改显示，不改数据）
CT_LABEL = {"hand": "手工创作", "ai": "AI 生成", "mixed": "AI + 手工后期", "na": "未说明"}


def esc(value: object) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def stem(title: str) -> str:
    """标题主干：去掉最后一段「· xxx」，再去掉结尾序号。"""
    parts = re.split(r"\s*[·•]\s*", title or "")
    s = " · ".join(parts[:-1]) if len(parts) >= 2 else parts[0]
    return re.sub(r"[\s\-—]*#?\d+$", "", s).strip()


def ct_of(work: dict) -> str:
    """创作方式归一化：hand / ai / mixed / na。"""
    c = work.get("creationType") or ""
    if "AI 生成组件" in c:
        return "mixed"
    if work.get("handmade") or "手工" in c or "纯人工" in c:
        return "hand"
    if re.search(r"\bai\b|AI", c):
        return "ai"
    return "na"


def compute_series_map(works: dict) -> dict:
    """算出每件作品的系列归属。

    键 = (类型, 作者, 投稿 issue)，≥ SERIES_MIN 件；无 issue 的用标题主干兜底。
    手写 `series` 字段的（字符串）按内容分组、同样受阈值约束，空串强制单张。
    返回 {id: {"key","title","n","idx"}}，单张不在其中。
    """
    from collections import Counter

    manual_keys: dict[str, str] = {}
    for wid, w in works.items():
        if "series" in w:
            manual_keys[wid] = str(w["series"] or "")

    groups: dict[str, list[str]] = {}
    for wid, w in works.items():
        work_type = w.get("type") or classify_work(w)
        if wid in manual_keys:
            key = "manual:" + manual_keys[wid] if manual_keys[wid] else ""
        elif isinstance(w.get("issue"), int):
            key = f"issue:{work_type}:{w.get('author')}:{w['issue']}"
        else:
            key = f"stem:{work_type}:{w.get('author')}:{stem(w.get('title', ''))}"
        if key:
            groups.setdefault(key, []).append(wid)

    order = sorted(works.values(), key=sort_key)
    result: dict[str, dict] = {}
    for key, ids in groups.items():
        if len(ids) < SERIES_MIN:
            continue
        idset = set(ids)
        members = [w for w in order if w["id"] in idset]
        titles = Counter(stem(w.get("title", "")) for w in members)
        title = titles.most_common(1)[0][0]
        for idx, w in enumerate(members, 1):
            result[w["id"]] = {"key": key, "title": title, "n": len(members), "idx": idx}
    return result


# ---------------------------------------------------------------- 分类与配色


def classify_work(work: dict) -> str:
    """按 id 形态 → 标题关键词 → 宽高比判定内容类型。

    判定不了的一律归 ``character``（并在灯箱里标「未分类」），不做猜测。
    """
    work_id = work.get("id", "")
    title = work.get("title", "") or ""
    width = work.get("width") or 0
    height = work.get("height") or 0
    if work_id.startswith("meme") or re.search(r"表情包|梗图", title):
        return "meme"
    if re.search(r"三视图|设定图|character.?sheet", title, re.I):
        return "sheet"
    if re.search(r"壁纸|背景|场景", title):
        return "scene"
    if width and height and width / height > 1.5 and width >= 1200:
        return "scene"
    return "character"


def author_hue(author: str) -> int:
    """作者强调色的色相：作者名 md5 → 0..359，跨机器稳定。"""
    digest = hashlib.md5(author.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % 360


def author_color(author: str) -> str:
    return f"hsl({author_hue(author)} 62% 66%)"


def sort_key(work: dict) -> tuple:
    issue = work.get("issue")
    return (0 if isinstance(issue, int) else 1, issue if isinstance(issue, int) else 0, work["id"])


# ---------------------------------------------------------------- 卡片生成


def build_card(work: dict, item: dict, author: str, work_type: str, solo: int = 0) -> str:
    files = item["files"]
    if not files:
        return ""
    # 兜底 src 取"不超过 960w 的最大档"（与 sync_srcset.py 的规则一致）
    fallback = files[0]
    for f in files:
        if f["w"] <= 960:
            fallback = f
    largest = files[-1]
    srcset = ", ".join(f'{f["path"]} {f["w"]}w' for f in files)
    width, height = work.get("width") or 0, work.get("height") or 0

    title = work.get("title") or work["id"]
    # 副标题优先用作者/管理台写的描述，其次回落到创作方式标注
    desc = work.get("desc") or work.get("creationType") or "社区作品"
    source = work.get("source") or ""
    issue = work.get("issue")
    issue_url = work.get("issueUrl") or ""
    license_ = work.get("license") or ""
    s = work.get("_series") or {}
    color = author_color(author)
    ct = ct_of(work)
    src_label = f"社区 #{issue}" if isinstance(issue, int) else "社区投稿"
    if not issue and source.startswith("https://www.bilibili.com/"):
        src_label = "哔哩哔哩"
    elif not issue and source.startswith("https://github.com/"):
        src_label = "GitHub"

    alt = f"{title}（作者：{author}）" if author != UNKNOWN_AUTHOR else title

    return f"""        <figure class="card" id="w-{esc(work['id'])}" data-type="{esc(work_type)}" data-author="{esc(author)}" data-solo="{solo}" style="--ac:{color}"
           data-ct="{esc(ct)}" data-src="{esc(src_label)}"
           data-series-key="{esc(s.get('key', ''))}" data-series-title="{esc(s.get('title', ''))}"
           data-series-idx="{s.get('idx', 0)}" data-series-n="{s.get('n', 0)}">
        <a class="shot" href="{esc(work['file'])}" target="_blank" rel="noreferrer"
           data-full="{esc(largest['path'])}" data-orig="{esc(work['file'])}"
           data-title="{esc(title)}" data-desc="{esc(desc)}" data-author="{esc(author)}"
           data-size="{esc(f'{width}×{height}')}" data-source="{esc(source)}"
           data-issue="{esc(issue_url)}" data-license="{esc(license_)}"
           data-type-label="{esc(TYPE_META.get(work_type, (work_type, ''))[0])}"
           data-handmade="{'true' if work.get('handmade') else 'false'}">
          <img src="{esc(fallback['path'])}"
               srcset="{esc(srcset)}"
               sizes="{esc(SIZES_ATTR)}"
               width="{width}" height="{height}" alt="{esc(alt)}" loading="lazy" decoding="async" />
          <i class="type-pill" data-t="{esc(work_type)}" title="按类型筛选">{esc(TYPE_META.get(work_type, (work_type, ''))[0])}</i>
          <i class="src-badge">{esc(src_label)}</i>
        </a>
        <figcaption class="cap">
          <b>{esc(title)}</b><em class="by" data-author-click="{esc(author)}" title="按作者筛选">{esc(author)}</em>
        </figcaption>
      </figure>"""


def build_cards(meta: dict, manifest: dict) -> tuple[dict[str, str], list[dict]]:
    """返回 {作品id: 卡片HTML} 与统计列表（含系列 / 创作方式 / 封面信息）。"""
    by_src = {item["src"]: item for item in manifest["items"]}
    works = [w for w in meta.values() if w["id"] not in EXCLUDE_IDS]
    works.sort(key=sort_key)

    per_author: dict[tuple[str, str], int] = {}
    prelim = []
    for work in works:
        if work["file"] not in by_src:
            continue
        author = work.get("author") or UNKNOWN_AUTHOR
        work_type = work.get("type") or classify_work(work)
        prelim.append({"work": work, "author": author, "type": work_type})
        key = (work_type, author)
        per_author[key] = per_author.get(key, 0) + 1

    cards: dict[str, str] = {}
    stats: list[dict] = []
    for item in prelim:
        work = item["work"]
        manifest_item = by_src.get(work["file"])
        if manifest_item is None:
            continue
        author, work_type = item["author"], item["type"]
        solo = 1 if per_author[(work_type, author)] == 1 else 0
        card = build_card(work, manifest_item, author, work_type, solo)
        if not card:
            continue
        s = work.get("_series") or {}
        files = manifest_item["files"]
        issue = work.get("issue")
        cards[work["id"]] = card
        stats.append({
            "id": work["id"],
            "author": author,
            "title": work.get("title") or work["id"],
            "type": work_type,
            "issue": issue if isinstance(issue, int) else None,
            "issueUrl": work.get("issueUrl", ""),
            "series_key": s.get("key", ""),
            "series_title": s.get("title", ""),
            "series_idx": s.get("idx", 0),
            "series_n": s.get("n", 0),
            "file": work["file"],
            "width": work.get("width") or 0,
            "height": work.get("height") or 0,
        })
    return cards, stats


# ---------------------------------------------------------------- 分区渲染


def render_author_view(cards: dict, stats: list[dict], by_src: dict) -> str:
    """作者分栏视图：类型 → 作者栏（系列架 + 单张网格）。

    卡片**静态地**写在各自的栏目里 —— 禁 JS 时这一屏就是完整可读的。
    系列使用原生 ``<details>``，无 JS 也能开合；同一作者栏内系列在前
    （按投稿号降序），单张在后（投稿号降序，无投稿的最后）。

    类型分组里只留「投过 ≥ 2 件」的具名作者；另外两类内容统一收到分区末尾，
    免得 36 位单件作者把类型轴冲散：
    ① 「其他创作者（各 1 件）」署名墙（跨类型一面）；
    ② 「作者未知 · 上游未标注」（块内再按类型分块）。
    """

    def issue_num(item: dict) -> int:
        v = item.get("issue")
        return v if isinstance(v, int) else -1

    def cover(item: dict | None, first: dict) -> str:
        if not item:
            return ""
        files = item["files"]
        fallback = next((f for f in reversed(files) if f["w"] <= 960), files[-1])
        srcset = ", ".join(f'{f["path"]} {f["w"]}w' for f in files)
        return (
            f'<img src="{esc(fallback["path"])}" srcset="{esc(srcset)}" sizes="(max-width:560px) 45vw, 196px"'
            f' width="{first["width"]}" height="{first["height"]}" alt="{esc(first["series_title"])}"'
            f' loading="lazy" decoding="async" />'
        )

    def body(lst: list[dict]) -> str:
        """作者栏的内容：系列架（新投稿在前）+ 单张网格。"""
        series_groups: dict[str, list[dict]] = {}
        for s in lst:
            if s["series_key"]:
                series_groups.setdefault(s["series_key"], []).append(s)
        keys = sorted(
            [k for k in series_groups if len(series_groups[k]) >= SERIES_MIN],
            key=lambda k: issue_num(series_groups[k][0]), reverse=True,
        )
        parts: list[str] = []
        if keys:
            shelf = []
            for k in keys:
                members = sorted(series_groups[k], key=issue_num)
                first = members[0]
                # 同款模型的多角度渲染图默认只展示系列封面。
                open_attr = "" if first["id"].startswith("aigirls3d-") else " open"
                shelf.append(
                    f'        <details class="series"{open_attr} data-series-key="{esc(k)}" data-type="{esc(first["type"])}"'
                    f' data-author="{esc(first["author"])}" style="--ac:{author_color(first["author"])}">\n'
                    f"          <summary>\n"
                    f'            <span class="cover">{cover(by_src.get(first["file"]), first)}</span>\n'
                    f'            <span class="n">{len(members)} 张</span>\n'
                    f'            <span class="scap"><b>{esc(first["series_title"])}</b><em>{esc(first["author"])}</em><span class="go"></span></span>\n'
                    f"          </summary>\n"
                    f'          <div class="grid series-grid">\n'
                    + "\n".join(cards[m["id"]] for m in members)
                    + "\n          </div>\n"
                    "        </details>"
                )
            parts.append('        <div class="series-shelf">\n' + "\n".join(shelf) + "\n        </div>")
        singles = sorted([s for s in lst if not s["series_key"]], key=lambda s: (-issue_num(s), s["id"]))
        if singles:
            parts.append(
                '        <div class="grid grid-author">\n'
                + "\n".join(cards[s["id"]] for s in singles)
                + "\n        </div>"
            )
        return "\n".join(parts)

    def author_head(author: str, lst: list[dict]) -> str:
        newest = max(lst, key=issue_num)
        src = (
            f' <a class="src" href="{esc(newest["issueUrl"])}" target="_blank" rel="noreferrer">投稿 ↗</a>'
            if newest["issueUrl"]
            else ""
        )
        return (
            f'<header class="author-h" style="--ac:{author_color(author)}">\n'
            f'          <b>{esc(author)}</b><span class="n">{len(lst)} 件</span>{src}\n'
            f"        </header>"
        )

    def row(author: str, work_type: str, lst: list[dict], head: str, cls: str = "") -> str:
        return (
            f'      <div class="author-row{cls}" data-author="{esc(author)}" data-type="{esc(work_type)}">\n'
            f"        {head}\n"
            + body(lst)
            + "\n      </div>"
        )

    out: list[str] = []
    sections: list[str] = []
    solo_all: list[tuple[str, str, str]] = []
    unknown: dict[str, tuple[str, list[dict]]] = {}
    for work_type in TYPE_ORDER:
        items = [s for s in stats if s["type"] == work_type]
        if not items:
            continue
        by_author: dict[str, list[dict]] = {}
        for s in items:
            by_author.setdefault(s["author"], []).append(s)
        # 「作者未知」整块抽走，类型分组里只留具名作者
        for author in [a for a in by_author if is_unknown_author(a)]:
            unknown[work_type] = (author, by_author.pop(author))
        if not by_author:
            continue
        rows = sorted(
            [a for a, lst in by_author.items() if len(lst) >= 2],
            key=lambda a: (-len(by_author[a]), a),
        )
        solo = sorted([a for a, lst in by_author.items() if len(lst) == 1])
        label = TYPE_META.get(work_type, (work_type, ""))[0]
        blocks = [row(a, work_type, by_author[a], author_head(a, by_author[a])) for a in rows]
        for a in solo:
            solo_all.append((work_type, a, cards[by_author[a][0]["id"]]))
        known_n = sum(len(by_author[a]) for a in rows)
        sections.append(
            f'    <section class="atype" data-type="{esc(work_type)}">\n'
            f'      <h3 class="atype-h"><i class="dot" data-t="{esc(work_type)}"></i>{esc(label)}'
            f'<span class="n">{known_n} 件 · {len(rows)} 位创作者</span></h3>\n'
            + "\n".join(blocks)
            + "\n    </section>"
        )

    out.extend(sections)

    # 末尾 ①：所有类型的单件作者合并成一面墙（跨类型）。
    # 排序：先按类型（与全站类型顺序一致），同类型内按作者名。
    if solo_all:
        solo_all.sort(key=lambda t: (TYPE_ORDER.index(t[0]), t[1]))
        out.append(
            '    <div class="solo-wall">\n'
            f'      <div class="solo-h">其他创作者（各 1 件）· {len(solo_all)} 位</div>\n'
            '      <div class="grid grid-solo">\n'
            + "\n".join(html for _, _, html in solo_all)
            + "\n      </div>\n    </div>"
        )

    # 末尾 ②：上游未标注作者的作品，块内按类型分块（顺序同全站）。
    if unknown:
        blocks = []
        total = 0
        for work_type in TYPE_ORDER:
            hit = unknown.get(work_type)
            if not hit:
                continue
            author, lst = hit
            total += len(lst)
            label = TYPE_META.get(work_type, (work_type, ""))[0]
            head = (
                f'<header class="author-h" style="--ac:{author_color(author)}">\n'
                f'          <b>{esc(label)}</b><span class="n">{len(lst)} 件</span>\n'
                f"        </header>"
            )
            blocks.append(row(author, work_type, lst, head, " author-row-unknown"))
        out.append(
            '    <section class="atype atype-unknown" data-type="unknown">\n'
            '      <h3 class="atype-h"><i class="dot"></i>作者未知 · 上游未标注'
            f'<span class="n">{total} 件 · {len(unknown)} 个类型</span>'
            ' <a class="src" href="https://github.com/TreapGoGo/deepseek-whale-girl/issues" target="_blank"'
            ' rel="noreferrer" title="这些作品来自上游投稿、作者未标注；点此查看上游 Issues">投稿 ↗</a></h3>\n'
            + "\n".join(blocks)
            + "\n    </section>"
        )

    return "\n".join(out)


def render_section(cards: dict, stats: list[dict], by_src: dict) -> str:
    total = len(stats)
    authors = len({s["author"] for s in stats if not is_unknown_author(s["author"])})
    return f"""{BEGIN_MARK}
    <h2>社区二创<span class="count">{total} 张</span></h2>
    <p class="note">收录自哔哩哔哩和 GitHub 社区，共 {authors} 位署名创作者。点击作者名筛选，打开图片查看出处和许可。</p>
    <div class="gallery-views" id="view-author">
{render_author_view(cards, stats, by_src)}
    </div>
{END_MARK}"""


LATEST_MARK_BEGIN = "<!-- BEGIN:latest-strip -->"
LATEST_MARK_END = "<!-- END:latest-strip -->"


def main() -> int:
    parser = argparse.ArgumentParser(description="生成社区二创分区")
    parser.add_argument("--check", action="store_true", help="只检查，不修改（不一致时退出码 1）")
    args = parser.parse_args()

    if not PAGE.exists():
        sys.exit(f"缺少页面: {PAGE}")
    if not META_PATH.exists():
        sys.exit(f"缺少 {META_PATH}，请先运行 python tools/import_upstream.py")
    if not MANIFEST_PATH.exists():
        sys.exit(f"缺少 {MANIFEST_PATH}，请先运行 python tools/make_thumbs.py")

    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    works = meta["works"]
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    # 分类与系列的记忆规则一致：页面里已有（人工改过）就尊重，没有才算并写回
    series_map = compute_series_map(works)
    changed = False
    for wid, work in works.items():
        key = image_id(work)
        if work.get("imageId") != key:
            work["imageId"] = key
            changed = True
        computed = classify_work(work)
        if work.get("type") != computed:
            if "type" in work:
                continue  # 人工改过，尊重它
            work["type"] = computed
            changed = True
        s = series_map.get(wid)
        if "series" not in work:
            work["series"] = s["key"] if s else ""
            changed = True
        # 元数据保留原系列键，页面分组时才加 manual: 前缀。
        work["_series"] = {**s, "key": work["series"]} if s else {}
    if changed:
        if args.check:
            sys.exit("::error::图片 ID 或分类未同步，请运行 python tools/build_cards.py")
        META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        series_map = compute_series_map(works)
    for wid, work in works.items():
        work["_series"] = series_map.get(wid, {})

    cards, stats = build_cards(works, manifest)
    by_src = {item["src"]: item for item in manifest["items"]}
    section = render_section(cards, stats, by_src)

    original = PAGE.read_text(encoding="utf-8")
    document = original
    for mark_b, mark_e, content, what in (
        (BEGIN_MARK, END_MARK, section, "社区分区"),
    ):
        if mark_b not in document or mark_e not in document:
            sys.exit(f"页面里找不到 {mark_b} / {mark_e} 标记")
        start = document.index(mark_b)
        end = document.index(mark_e) + len(mark_e)
        document = document[:start] + content + document[end:]

    if document == original:
        print(f"社区分区已是最新（{len(stats)} 件）✓")
        return 0
    if args.check:
        print(f"::error::页面与出处文件不一致（社区 {len(stats)} 件），请运行 python tools/build_cards.py")
        return 1
    PAGE.write_text(document, encoding="utf-8")
    print(f"已更新 {PAGE.relative_to(REPO_ROOT)}：社区二创 {len(stats)} 件")
    return 0


if __name__ == "__main__":
    sys.exit(main())
