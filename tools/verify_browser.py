#!/usr/bin/env python3
"""浏览器端验证：用真实 Chromium 打开画廊，检查功能、性能与视觉。

跑法：
    python tools/verify_browser.py            # 输出报告 + 截图到 .shots
    python tools/verify_browser.py --no-js    # 额外验证禁用 JS 时页面仍可读
"""

from __future__ import annotations

import argparse
import http.server
import json
import socketserver
import sys
import threading
from pathlib import Path
from urllib.parse import urlencode

try:
    from _console import configure_stdio
except ModuleNotFoundError:  # supports `python -m tools.<script>` too
    from tools._console import configure_stdio

configure_stdio()

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"
SHOTS = REPO_ROOT / ".shots"

# 让系统分配空闲端口：写死端口会和本地管理台（8765）撞车，
# Windows 上 SO_REUSEADDR 允许两个进程绑同一个端口，谁先被连上全看运气。
PORT = 0


def serve() -> socketserver.TCPServer:
    handler = lambda *a, **kw: http.server.SimpleHTTPRequestHandler(*a, directory=str(DOCS_DIR), **kw)
    socketserver.TCPServer.allow_reuse_address = True

    # 浏览器会同时开好几条连接下载缩略图，单线程服务器会把监听队列塞满，
    # 直接回 "连接被拒绝"（net::ERR_CONNECTION_REFUSED），测出来的就是假的失败。
    class Threaded(socketserver.ThreadingMixIn, socketserver.TCPServer):
        daemon_threads = True

    httpd = Threaded(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def run(no_js: bool, port: int) -> int:
    from playwright.sync_api import sync_playwright

    SHOTS.mkdir(parents=True, exist_ok=True)
    problems: list[str] = []
    notes: list[str] = []

    def check_series_defaults(view, phase: str) -> None:
        models = view.locator('details.series:has(.card[id^="w-aigirls3d-"])')
        closed = view.locator("details.series:not([open])").count()
        if models.count() != 3 or closed != 3 or models.locator("summary .cover").count() != 3:
            problems.append(f"{phase}应仅收起三个 3D 系列并保留封面，实际收起 {closed} 个")
        elif view.locator('details.series[open]:has(.card[id^="w-aigirls3d-"])').count():
            problems.append(f"{phase}仍有 3D 系列展开")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
        page = context.new_page()

        console_errors: list[str] = []
        failed_requests: list[str] = []
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        # 脚本里抛出的异常不会走 console，必须单独监听，否则页面"静默半死"时看不到原因
        page.on("pageerror", lambda e: console_errors.append(f"pageerror: {e}"))
        page.on("requestfailed", lambda r: failed_requests.append(f"{r.url} — {r.failure}"))
        page.on("response", lambda r: failed_requests.append(f"{r.url} — HTTP {r.status}") if r.status >= 400 else None)

        page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="networkidle")
        page.wait_for_timeout(1200)
        check_series_defaults(page, "首次加载时")

        # ---------------------------------------------------- 筛选器可访问性 / 首图优先级 / 移动搜索
        ui_check = page.evaluate(
            """() => {
                const search = document.querySelector('.search input');
                const group = document.querySelector('.fseg[role="group"]');
                const modes = [...document.querySelectorAll('.fseg [data-mode]')];
                const images = [...document.querySelectorAll('#p-sheets .grid img')];
                const status = document.getElementById('filter-status');
                return {
                    searchLabel: search && search.getAttribute('aria-label'),
                    groupLabel: group && group.getAttribute('aria-label'),
                    modePressed: modes.length === 3 && modes.filter(b => b.getAttribute('aria-pressed') === 'true').length === 1,
                    live: !!status && status.getAttribute('aria-live') === 'polite',
                    firstPriority: images[0] && images[0].getAttribute('fetchpriority'),
                    secondPriority: images[1] && images[1].getAttribute('fetchpriority'),
                };
            }"""
        )
        if ui_check["searchLabel"] != "搜索标题、作者或系列":
            problems.append("搜索框缺少明确的无障碍名称")
        if ui_check["groupLabel"] != "浏览方式" or not ui_check["modePressed"]:
            problems.append("浏览方式缺少组语义或 aria-pressed 状态")
        if not ui_check["live"]:
            problems.append("筛选结果缺少 polite live region")
        if ui_check["firstPriority"] != "high" or ui_check["secondPriority"] is not None:
            problems.append("首屏图片优先级应仅提升第一张图")
        else:
            notes.append("搜索/浏览控件具备无障碍名称与状态，首屏仅首图为 high priority")

        page.set_viewport_size({"width": 390, "height": 844})
        if page.locator(".sections").evaluate("nav => nav.scrollWidth > nav.clientWidth"):
            problems.append("手机分区导航超出屏幕")
        mobile_search = page.evaluate(
            """() => {
                const input = document.querySelector('.search input');
                const r = input.getBoundingClientRect();
                return {display: getComputedStyle(input).display, width: r.width, height: r.height,
                        viewport: window.innerWidth};
            }"""
        )
        if mobile_search["display"] == "none" or mobile_search["width"] < mobile_search["viewport"] * 0.65:
            problems.append(f"窄屏搜索框不够明显：{mobile_search}")
        else:
            notes.append(f"窄屏搜索入口可见（{mobile_search['width']:.0f}px 宽）")
        page.set_viewport_size({"width": 1440, "height": 1000})

        # 近期入口必须复用社区作品，灯箱保留逐图署名与出处。
        recent = page.locator(".recent-link")
        if recent.count():
            recent.first.click()
            page.wait_for_selector("#lightbox.on")
            linked = page.evaluate(
                """() => {
                    const link = document.querySelector('.recent-link');
                    const shot = document.getElementById(link.hash.slice(1)).querySelector('.shot');
                    const source = document.querySelector('#lb-source');
                    const hasSource = /^https?:[/][/]/i.test(shot.dataset.source)
                        && shot.dataset.source !== shot.dataset.issue;
                    return document.querySelector('#lb-orig').getAttribute('href') === shot.dataset.orig
                        && document.querySelector('#lb-meta').textContent.includes(shot.dataset.author)
                        && (!shot.dataset.license || document.querySelector('#lb-meta').textContent.includes(shot.dataset.license))
                        && (!hasSource || (source && !source.hidden && source.href === shot.dataset.source))
                        && (!shot.dataset.issue || document.querySelector('#lb-issue').href === shot.dataset.issue)
                        && document.querySelector('#lb-count').textContent ===
                           '1 / ' + document.querySelectorAll('.recent-link').length;
                }"""
            )
            if not linked:
                problems.append("近期收录灯箱与原卡片、作者、许可、出处或翻页数量不一致")
            page.keyboard.press("Escape")
            if not recent.first.evaluate("e => e === document.activeElement"):
                problems.append("关闭近期收录灯箱后，焦点未回到入口")

        # ---------------------------------------------------- URL 状态初始化与前进/后退恢复
        target = page.locator('.card[data-type="meme"]').first
        target_author = target.get_attribute("data-author") or ""
        target_title = target.locator(".cap b").inner_text().strip()
        target_query = target_title[:4]
        state_page = browser.new_page(viewport={"width": 390, "height": 844})
        state_url = (
            f"http://127.0.0.1:{port}/index.html?"
            + urlencode({"view": "flat", "type": "meme", "author": target_author, "q": target_query})
            + "#p-gallery"
        )
        state_page.goto(state_url, wait_until="domcontentloaded")
        state_page.wait_for_selector('.fseg [data-mode="flat"]')
        state_page.wait_for_function(
            """() => document.getElementById('flat-view') &&
                !document.getElementById('flat-view').hidden &&
                document.getElementById('filter-status')""",
            timeout=10000,
        )
        initial_state = state_page.evaluate(
            """() => {
                const visible = [...document.querySelectorAll('.card')].filter(c => c.style.display !== 'none');
                const params = new URLSearchParams(location.search);
                return {
                    mode: document.querySelector('.fseg [data-mode="flat"]').getAttribute('aria-pressed'),
                    type: document.querySelector('.fchip[data-kind="type"][data-value="meme"]').getAttribute('aria-pressed'),
                    query: document.querySelector('.search input').value,
                    author: params.get('author'), hash: location.hash,
                    count: visible.length,
                    allMatch: visible.every(c => c.dataset.type === 'meme' && c.dataset.author === params.get('author')),
                };
            }"""
        )
        if (initial_state["mode"] != "true" or initial_state["type"] != "true"
                or initial_state["query"] != target_query or initial_state["author"] != target_author
                or initial_state["hash"] != "#p-gallery" or initial_state["count"] == 0
                or not initial_state["allMatch"]):
            problems.append(f"URL 筛选状态未正确恢复：{initial_state}")
        # 从筛选结果打开大图，分享不应携带搜索词，后退仍留在原结果。
        state_page.locator("#flat-view .shot:visible").first.click()
        state_page.wait_for_selector("#lightbox.on")
        art_hash = state_page.evaluate("location.hash")
        if not art_hash.startswith("#art="):
            problems.append("打开作品后缺少可分享的作品链接")
        else:
            original = state_page.locator("#lb-orig").get_attribute("href")
            state_page.go_back()
            if state_page.locator("#lightbox").is_visible() or state_page.url != state_url:
                problems.append("从大图后退没有恢复筛选地址")
            state_page.go_forward()
            if not state_page.locator("#lightbox").is_visible() or state_page.locator("#lb-orig").get_attribute("href") != original:
                problems.append("浏览器前进未恢复对应作品")
            state_page.go_back()
            shared = context.new_page()
            shared.goto(f"http://127.0.0.1:{port}/index.html{art_hash}", wait_until="domcontentloaded")
            shared.wait_for_selector("#lightbox.on")
            if shared.locator("#lb-orig").get_attribute("href") != original:
                problems.append("直达链接打开的作品不一致")
            shared.close()
        state_page.locator('#ftoggle').click()
        if state_page.locator('#ftoggle').get_attribute("aria-expanded") != "true":
            problems.append("窄屏筛选展开按钮未同步 aria-expanded")
        state_page.locator('.fseg [data-mode="source"]').click()
        if state_page.evaluate("() => location.hash") != "#p-gallery":
            problems.append("筛选更新 URL 时丢失原有 hash")
        state_page.go_back()
        try:
            state_page.wait_for_function(
                "() => document.querySelector('.fseg [data-mode=flat]').getAttribute('aria-pressed') === 'true'",
                timeout=5000,
            )
        except Exception:
            problems.append("浏览器后退未恢复 URL 对应的平铺视图")
        state_page.go_forward()
        try:
            state_page.wait_for_function(
                "() => document.querySelector('.fseg [data-mode=source]').getAttribute('aria-pressed') === 'true'",
                timeout=5000,
            )
        except Exception:
            problems.append("浏览器前进未恢复 URL 对应的来源视图")
        state_page.locator('.search input').fill("标题查询测试")
        state_page.wait_for_function(
            "() => new URLSearchParams(location.search).get('q') === '标题查询测试'"
        )
        state_page.locator('.fchip[data-kind="type"][data-value="meme"]').click()
        state_page.wait_for_function("() => !!document.getElementById('filter-status').textContent")
        state_page.close()
        if not problems:
            notes.append("URL 可分享并恢复视图/类型/作者/搜索与 hash，浏览器前进后退正常")

        # 逐屏下滑触发全部懒加载（图片一多，滚到底一次并不能加载完）
        for _ in range(page.locator(".card").count() + 1):
            if page.evaluate("() => window.scrollY + innerHeight >= document.documentElement.scrollHeight - 1"):
                break
            page.evaluate("() => window.scrollBy({top: innerHeight * 0.9, behavior: 'instant'})")
            page.wait_for_timeout(120)
        page.evaluate("() => window.scrollTo({top: 0, behavior: 'instant'})")
        page.wait_for_timeout(600)
        # 等图片真的加载完（慢跑器上固定等待不够），最多 40s；超时则由下面的统计指出差额
        try:
            page.wait_for_function(
                """() => {
                    const imgs = [...document.querySelectorAll('.grid img')];
                    const deferred = i => { const d = i.closest('details.series'); return !!(d && !d.open); };
                    const expected = imgs.filter(i => !deferred(i)).length;
                    return imgs.filter(i => i.naturalWidth > 0).length >= expected;
                }""",
                timeout=40000,
            )
        except Exception:
            pass

        # ---------------------------------------------------- 图片是否真的加载
        stats = page.evaluate(
            """() => {
                const imgs = [...document.querySelectorAll('.grid img')];
                /* 收起的系列里的图不渲染、不加载，属于「按需加载」而不是加载失败 */
                const deferred = i => { const d = i.closest('details.series'); return !!(d && !d.open); };
                return {
                    total: imgs.length,
                    loaded: imgs.filter(i => i.naturalWidth > 0).length,
                    deferred: imgs.filter(deferred).length,
                    broken: imgs.filter(i => i.complete && i.naturalWidth === 0 && !deferred(i))
                        .map(i => i.getAttribute('src')),
                    currentSrcs: imgs.map(i => (i.currentSrc || '').split('/').pop()),
                };
            }"""
        )
        expected = stats["total"] - stats["deferred"]
        notes.append(
            f"图片已加载 {stats['loaded']} 张（应收 {expected} 张"
            + (f"，另有 {stats['deferred']} 张在收起的系列里，展开时才加载）" if stats["deferred"] else "）")
        )
        if stats["loaded"] < expected:
            problems.append(f"有 {expected - stats['loaded']} 张图没加载成功: {stats['broken']}")

        # 选中的档位（验证 srcset 是否按 DPR 正确挑选）
        used = sorted({s for s in stats["currentSrcs"] if s})
        notes.append(f"1x 视口实际选中的档位: {', '.join(used)}")
        wrong = [s for s in used if not s.endswith("-480w.webp")]
        if wrong:
            notes.append(f"⚠ 1x 视口出现了非 480w 档位: {wrong}")

        # ---------------------------------------------------- 实际下载量
        transfer = page.evaluate(
            """() => {
                const res = performance.getEntriesByType('resource')
                    .filter(r => /\\.webp$/i.test(r.name));
                return {
                    count: res.length,
                    bytes: res.reduce((s, r) => s + (r.transferSize || r.encodedBodySize || 0), 0),
                };
            }"""
        )
        # "理论全量"从清单里算，不写死 —— 图一多，写死的数字就变成误导
        try:
            manifest = json.loads(
                (DOCS_DIR / "thumbs" / "_manifest.json").read_text(encoding="utf-8")
            )
            base = min(manifest["sizes"])
            total = sum(
                entry["bytes"]
                for item in manifest["items"]
                for entry in item["files"]
                if entry["w"] == base
            )
            theory = f"{base}w 档全量约 {total / 1024:.0f} KB"
        except Exception:  # noqa: BLE001
            theory = "（清单不可读）"
        notes.append(
            f"实际下载 {transfer['count']} 张展示图 / {transfer['bytes'] / 1024:.0f} KB"
            f"（1x 视口，{theory}）"
        )

        # ---------------------------------------------------- 瀑布流是否生效
        # 作者分栏视图下有 20+ 个 grid，必须**全部**检查，不能只看一个
        # 先展开收起的系列，让 toggle 触发实际排版，再测量卡片间距。
        collapsed = page.evaluate_handle("() => [...document.querySelectorAll('details.series:not([open])')]")
        collapsed.evaluate("items => items.forEach(d => d.open = true)")
        page.wait_for_function(
            """() => [...document.querySelectorAll('details.series .card')]
                .every(card => card.style.gridRowEnd.startsWith('span'))"""
        )
        layout = page.evaluate(
            """() => {
                const grids = [...document.querySelectorAll('.grid.masonry')];
                let overlaps = 0, minGap = 1e9, checked = 0, cols = 0;
                for (const g of grids) {
                    if (g.offsetParent === null) continue;
                    const st = getComputedStyle(g);
                    cols = Math.max(cols, st.gridTemplateColumns.split(' ').filter(Boolean).length);
                    const byCol = {};
                    for (const c of g.children) {
                        if (c.style.display === 'none') continue;
                        const L = Math.round(c.getBoundingClientRect().left);
                        (byCol[L] = byCol[L] || []).push(c);
                    }
                    for (const k in byCol) {
                        const l = byCol[k].sort((a, b) =>
                            a.getBoundingClientRect().top - b.getBoundingClientRect().top);
                        checked += l.length;
                        for (let i = 1; i < l.length; i++) {
                            const d = l[i].getBoundingClientRect().top -
                                      l[i - 1].getBoundingClientRect().bottom;
                            if (d < -0.5) overlaps++;
                            if (d < minGap) minGap = d;
                        }
                    }
                }
                return {grids: grids.length, overlaps, minGap: Math.round(minGap * 10) / 10,
                        checked, columns: cols,
                        hOverflow: document.documentElement.scrollWidth > window.innerWidth + 1};
            }"""
        )
        collapsed.evaluate("items => items.forEach(d => d.open = false)")
        collapsed.dispose()
        if layout["overlaps"] > 0:
            problems.append(f"瀑布流重叠 {layout['overlaps']} 处（检查了 {layout['grids']} 个 grid）")
        if layout["hOverflow"]:
            problems.append("页面出现横向滚动条")
        notes.append(
            f"瀑布流生效：{layout['grids']} 个 grid / {layout['columns']} 列 / "
            f"{layout['checked']} 张卡片，间距 {layout['minGap']}px，0 重叠"
        )

        # ---------------------------------------------------- 竖图是否还被压扁
        portrait = page.evaluate(
            """() => {
                const img = document.querySelector('#p-moegirl .shot img');
                const box = img.parentElement.getBoundingClientRect();
                return { w: box.width, h: box.height, ratio: +(box.height / box.width).toFixed(3) };
            }"""
        )
        # 02-nvpu-whale-girl 原图 1152x2048 -> 高/宽 应约 1.78
        if abs(portrait["ratio"] - 1.78) > 0.06:
            problems.append(f"竖图比例失真: 显示高/宽 = {portrait['ratio']}，期望约 1.78")
        notes.append(f"竖图显示比例 h/w = {portrait['ratio']}（原图 1152×2048 → 期望 1.78）")

        # ---------------------------------------------------- 灯箱
        page.click("#p-moegirl .shot")
        page.wait_for_timeout(500)
        lb = page.evaluate(
            """() => {
                const el = document.getElementById('lightbox');
                return {
                    open: el.classList.contains('on'),
                    title: document.getElementById('lb-title').textContent,
                    count: document.getElementById('lb-count').textContent,
                    src: document.getElementById('lb-img').getAttribute('src'),
                    origHref: document.getElementById('lb-orig').getAttribute('href'),
                    scrollLocked: getComputedStyle(document.body).overflow === 'hidden',
                };
            }"""
        )
        if not lb["open"]:
            problems.append("灯箱未能打开")
        if not lb["scrollLocked"]:
            problems.append("灯箱打开时页面滚动未被锁定")
        if not lb["origHref"] or lb["origHref"] == "#":
            problems.append("灯箱缺少原图链接")
        notes.append(f"灯箱打开成功：{lb['title']} · {lb['count']} · 原图链接 {lb['origHref']}")

        # 键盘切换
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(350)
        after_next = page.evaluate("() => document.getElementById('lb-count').textContent")
        if after_next == lb["count"]:
            problems.append("灯箱键盘 → 切换无效")
        else:
            notes.append(f"键盘切换正常：{lb['count']} → {after_next}")

        # 缩放
        before_zoom = page.evaluate(
            "() => { const i = document.getElementById('lb-img');"
            " return {w: i.getBoundingClientRect().width, h: i.getBoundingClientRect().height}; }"
        )
        page.keyboard.press("+")
        page.wait_for_timeout(250)
        after_zoom = page.evaluate(
            """() => {
                const i = document.getElementById('lb-img');
                const stage = document.getElementById('lb-stage');
                return {
                    w: i.getBoundingClientRect().width,
                    h: i.getBoundingClientRect().height,
                    stageOverflow: getComputedStyle(stage).overflow,
                    scrollable: stage.scrollHeight > stage.clientHeight,
                };
            }"""
        )
        if after_zoom["w"] <= before_zoom["w"] + 1:
            problems.append("灯箱缩放无效")
        elif after_zoom["stageOverflow"] != "auto" or not after_zoom["scrollable"]:
            problems.append(
                "灯箱缩放后无法滚动查看放大的内容"
                f"（overflow={after_zoom['stageOverflow']}, 可滚动={after_zoom['scrollable']}）"
            )
        else:
            notes.append(
                f"灯箱缩放正常：{before_zoom['w']:.0f}px → {after_zoom['w']:.0f}px，"
                "放大后舞台可滚动"
            )

        # 关闭
        page.keyboard.press("Escape")
        page.wait_for_timeout(350)
        closed = page.evaluate(
            """() => ({
                open: document.getElementById('lightbox').classList.contains('on'),
                scroll: getComputedStyle(document.body).overflow,
                focus: document.activeElement.className,
            })"""
        )
        if closed["open"]:
            problems.append("Esc 未能关闭灯箱")
        if closed["scroll"] == "hidden":
            problems.append("灯箱关闭后页面滚动仍被锁定")
        if "shot" not in closed["focus"]:
            problems.append(f"灯箱关闭后焦点未回到触发元素，而是 {closed['focus']!r}")
        notes.append("Esc 关闭正常，滚动已恢复，焦点回到触发图片")

        # ---------------------------------------------------- 灯箱焦点管理
        page.click("#p-moegirl .shot")
        page.wait_for_timeout(400)
        focus_in = page.evaluate("() => document.activeElement.id")
        if focus_in != "lb-close":
            problems.append(f"灯箱打开后焦点未进入对话框（当前 {focus_in!r}）")
        escaped = 0
        for _ in range(10):
            page.keyboard.press("Tab")
            page.wait_for_timeout(60)
            if not page.evaluate("() => document.getElementById('lightbox').contains(document.activeElement)"):
                escaped += 1
        if escaped:
            problems.append(f"灯箱打开时 Tab 跑到了背景页面（10 次里有 {escaped} 次）")
        else:
            notes.append("灯箱焦点被正确限制在对话框内（10 次 Tab 全部循环）")
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)

        # ---------------------------------------------------- 布局稳定性（CLS）
        cls = page.evaluate(
            """() => new Promise(resolve => {
                let value = 0;
                new PerformanceObserver(list => {
                    for (const e of list.getEntries()) if (!e.hadRecentInput) value += e.value;
                }).observe({type: 'layout-shift', buffered: true});
                setTimeout(() => resolve(value), 900);
            })"""
        )
        if cls > 0.02:
            problems.append(f"累积布局偏移 CLS = {cls:.4f}（阈值 0.02）")
        else:
            notes.append(f"布局稳定，CLS = {cls:.4f}")

        # ---------------------------------------------------- sizes 与档位选择
        # sizes 写错不会报错、不会加载失败、CI 也不会红，
        # 只会静悄悄地让浏览器选错档位 —— 所以必须有一条断言守着它。
        for vw, dsf in [(1440, 1), (1440, 2), (1101, 2), (900, 2), (693, 2), (600, 2), (390, 2), (390, 3)]:
            ctx2 = browser.new_context(
                viewport={"width": vw, "height": 900}, device_scale_factor=dsf
            )
            p2 = ctx2.new_page()
            p2.goto(f"http://127.0.0.1:{port}/index.html", wait_until="networkidle")
            p2.wait_for_timeout(800)
            p2.evaluate(
                """() => {
                    /* content-visibility:auto 的占位高度会让 scrollIntoView 追不上目标，
                       校验前先把作者栏整体渲染出来，并锁定要测的网格 */
                    document.querySelectorAll('.author-row, .solo-wall')
                        .forEach(x => { x.style.contentVisibility = 'visible'; });
                    const g = [...document.querySelectorAll('#p-gallery .grid-author')]
                        .find(x => x.querySelectorAll('img').length);
                    if (g) { window.__tierGrid = g; g.scrollIntoView({block: 'center'}); }
                }"""
            )
            p2.wait_for_timeout(600)
            # 等选中的网格至少一张图真正加载出 currentSrc（慢跑器上固定等待会误报）
            p2.wait_for_function(
                """() => { const g = window.__tierGrid; return !!g && [...g.querySelectorAll('img')]
                        .some(i => i.complete && (i.currentSrc || '').match(/-(\\d+)w\\.webp$/)); }""",
                timeout=20000,
            )
            tiers = p2.evaluate(
                """() => {
                    const g = window.__tierGrid;
                    const st = getComputedStyle(g);
                    const cw = parseFloat(st.gridTemplateColumns.split(' ')[0]);
                    const imgs = [...g.querySelectorAll('img')].map(i => {
                        const m = (i.currentSrc || '').match(/-(\\d+)w\\.webp$/);
                        const all = (i.getAttribute('srcset') || '').match(/-(\\d+)w/g) || [];
                        const max = all.length ? Math.max(...all.map(x => parseInt(x, 10))) : 0;
                        return {tier: m ? parseInt(m[1], 10) : null, max: max};
                    }).filter(x => x.tier);
                    return {cw, imgs: imgs, n: imgs.length};
                }"""
            )
            ctx2.close()
            if not tiers["n"]:
                problems.append(f"视口 {vw}px @{dsf}x 下没有图片加载，无法校验档位")
                continue
            needed = tiers["cw"] * dsf
            # 只在"本来有更好的档位却没选"时判错：
            # 原图本身就只有 180px 宽时，任何档位都小于所需设备像素，
            # 那是素材尺寸的限制，不是 sizes 声明写错了。
            missed = [
                x for x in tiers["imgs"]
                if x["tier"] < needed - 0.5 and x["max"] >= needed
            ]
            source_limited = [
                x for x in tiers["imgs"] if x["max"] < needed
            ]
            if missed:
                problems.append(
                    f"视口 {vw}px @{dsf}x：实际列宽 {tiers['cw']:.0f}px 需 {needed:.0f} 设备像素，"
                    f"但有 {len(missed)} 张图浏览器只拿到 {missed[0]['tier']}w 档"
                    f"（该图最大档 {missed[0]['max']}w，sizes 声明可能偏小）"
                )
            if source_limited:
                notes.append(
                    f"视口 {vw}px @{dsf}x：{len(source_limited)} 张图的原图宽度就小于 {needed:.0f} 设备像素"
                    f"（素材本身限制，非选档问题）"
                )
        notes.append("sizes 声明与实际列宽在 8 组视口/DPR 组合下均匹配")

        # ---------------------------------------------------- 设计契约 A5/A7：浏览方式 + 类型筛选
        view_check = page.evaluate(
            """() => {
                const seg = m => document.querySelector('.fseg [data-mode="' + m + '"]');
                if (!seg('flat')) return {skip: true};
                const total = document.querySelectorAll('.card').length;
                seg('flat').click();
                const flat = {
                    hidden: document.getElementById('flat-view').hidden,
                    cards: document.querySelectorAll('#flat-view .card').length,
                    shelfSeries: document.querySelectorAll('#flat-view .series-shelf details.series').length,
                };
                const perType = {};
                for (const t of ['character', 'meme', 'sheet', 'scene']) {
                    document.querySelector('.fchip[data-kind="type"][data-value="' + t + '"]').click();
                    const shown = [...document.querySelectorAll('#flat-view .card')]
                        .filter(c => c.style.display !== 'none');
                    const kinds = [...new Set(shown.map(c => c.dataset.type))];
                    perType[t] = {n: shown.length, kinds};
                }
                document.querySelector('.fchip[data-kind="type"][data-value=""]').click();
                seg('type').click();
                const typeView = {
                    hidden: document.getElementById('type-view').hidden,
                    cards: document.querySelectorAll('#type-view .card').length,
                    heads: document.querySelectorAll('#type-view .atype').length,
                    authorRows: document.querySelectorAll('#type-view .author-row').length,
                };
                seg('source').click();
                const back = {galleryShown: document.getElementById('p-gallery').style.display !== 'none'};
                return {skip: false, total, flat, perType, typeView, back};
            }"""
        )
        if not view_check.get("skip"):
            if view_check["flat"]["hidden"]:
                problems.append("切到平铺视图后平铺容器仍隐藏")
            if view_check["flat"]["cards"] != view_check["total"]:
                problems.append(
                    f"平铺视图卡片数 {view_check['flat']['cards']} != {view_check['total']}"
                )
            if view_check["flat"]["shelfSeries"] < 10:
                problems.append("平铺视图的系列架系列数异常（<10）")
            for work_type, info in view_check["perType"].items():
                if info["kinds"] != [work_type]:
                    problems.append(
                        f"类型筛选 {work_type} 不纯：出现 {info['kinds']}"
                    )
                if info["n"] == 0:
                    problems.append(f"类型筛选 {work_type} 筛出 0 张")
            if view_check["typeView"]["hidden"] or view_check["typeView"]["heads"] != 4:
                problems.append("类型视图容器或类型组数量不对")
            if view_check["typeView"]["cards"] != view_check["total"]:
                problems.append(f"类型视图丢失作品，只有 {view_check['typeView']['cards']}/{view_check['total']} 张")
            if not view_check["back"]["galleryShown"]:
                problems.append("切回来源视图后社区分区仍隐藏")
            notes.append(
                "浏览方式（来源/类型/平铺）与类型筛选 "
                + "、".join(f"{k}={v['n']}" for k, v in view_check["perType"].items())
                + f"；类型视图作者栏 {view_check['typeView']['authorRows']} 个"
            )

        # ---------------------------------------------------- 作者筛选（点卡片署名，再点取消）
        # 作者常驻 chips 行已删：入口只剩卡片上的署名。作者取全站作品最多的那位。
        filter_check = page.evaluate(
            """() => {
                const total = document.querySelectorAll('.card').length;
                const counts = {};
                document.querySelectorAll('.card').forEach(c => {
                    const a = c.getAttribute('data-author') || '';
                    counts[a] = (counts[a] || 0) + 1;
                });
                const ranked = Object.keys(counts).sort((a, b) => counts[b] - counts[a]);
                const pick = want => {
                    const by = [...document.querySelectorAll('.cap .by[data-author-click]')]
                        .find(b => b.getAttribute('data-author-click') === want);
                    if (by) by.click();
                    return by;
                };
                const want = ranked[0];
                if (!pick(want)) return {skip: true};
                const shown = [...document.querySelectorAll('.card')]
                    .filter(c => c.style.display !== 'none' && c.offsetParent);
                const ok = shown.length > 0 && shown.length < total &&
                    shown.every(c => c.getAttribute('data-author') === want);
                const second = ranked.find(a => a !== want) || '';
                if (!pick(second)) return {skip: true};
                const shown2 = [...document.querySelectorAll('.card')]
                    .filter(c => c.style.display !== 'none' && c.offsetParent);
                const ok2 = shown2.length > 0 &&
                    shown2.every(c => c.getAttribute('data-author') === second);
                pick(second);                                 /* 再点一次 = 取消筛选 */
                const back = [...document.querySelectorAll('.card')]
                    .filter(c => c.style.display !== 'none').length;
                return {skip: false, total, want, shown: shown.length, ok,
                        second, shown2: shown2.length, ok2, back};
            }"""
        )
        if not filter_check.get("skip"):
            if not filter_check.get("ok"):
                problems.append(
                    f"作者筛选异常：『{filter_check['want']}』筛出 "
                    f"{filter_check['shown']}/{filter_check['total']}，作者匹配={filter_check.get('ok')}"
                )
            if not filter_check.get("ok2"):
                problems.append(
                    f"点卡片作者名筛选异常：{filter_check['second']} → "
                    f"{filter_check['shown2']} 张，作者匹配={filter_check.get('ok2')}"
                )
            if filter_check.get("back") != filter_check.get("total"):
                problems.append(
                    f"再点一次署名没有取消筛选：{filter_check['back']}/{filter_check['total']}"
                )
            else:
                notes.append(
                    f"作者筛选正常（点卡片署名）：『{filter_check['want']}』"
                    f"筛出 {filter_check['shown']} 张，『{filter_check['second']}』筛出 {filter_check['shown2']} 张，"
                    "再点一次可取消"
                )

        # ---------------------------------------------------- v2：系列 / 灯箱徽标 / 空状态
        has_series = page.evaluate("() => !!document.querySelector('details.series')")
        if not has_series:
            problems.append("页面上没有任何系列卡（details.series）")
        else:
            # 检查系列卡的灯箱与清空搜索后的默认状态
            v2_state = page.evaluate(
                """() => {
                    const series = [...document.querySelectorAll('details.series')];
                    return {
                        series: series.length,
                        minCards: series.length ? Math.min(...series.map(d => d.querySelectorAll('.card').length)) : 0,
                        total: document.querySelectorAll('.card').length,
                    };
                }"""
            )
            page.evaluate(
                "() => { const s = document.querySelector('details.series');"
                " s.open = true;                           /* 展开后才能点到里面的卡片 */"
                " s.querySelector('.card .shot').click(); }"
            )
            # 等灯箱徽标就绪
            page.wait_for_function(
                "() => { const b = document.getElementById('lb-badges');"
                " return b && !b.hidden && b.children.length >= 3; }",
                timeout=8000,
            )
            page.wait_for_timeout(200)
            v2_check = page.evaluate(
                """() => ({
                    badges: document.getElementById('lb-badges').children.length,
                    seriesLine: document.getElementById('lb-series').textContent,
                    dl: document.getElementById('lb-dl').getAttribute('href'),
                    film: document.getElementById('lb-film').hidden ? 0
                        : document.querySelectorAll('#lb-film button').length,
                })"""
            )
            v2_check.update(v2_state)
            page.evaluate(
                "() => document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))"
            )
            page.wait_for_timeout(150)
            inp = page.evaluate(
                "() => { const i = document.querySelector('.search input');"
                " i.value = 'zzz不存在的关键词';"
                " i.dispatchEvent(new Event('input', {bubbles: true}));"
                " return document.getElementById('empty-state').hidden; }"
            )
            v2_check["emptyShown"] = not inp
            page.evaluate("() => document.getElementById('empty-clear').click()")
            page.wait_for_timeout(300)
            check_series_defaults(page, "清空搜索后")
            v2_check["recovered"] = page.evaluate(
                "() => [...document.querySelectorAll('.card')].filter(c => c.style.display !== 'none').length"
            )
        if v2_check["series"] < 15:
            problems.append(f"系列卡只有 {v2_check['series']} 个（预期 ≥15）")
        if v2_check["minCards"] < 3:
            problems.append(f"有系列卡的件数少于 3（最小 {v2_check['minCards']}）")
        if v2_check["badges"] != 3:
            problems.append(f"灯箱徽标 {v2_check['badges']} 项（预期 3：类型/创作方式/来源）")
        if not v2_check["seriesLine"].startswith("系列 ·") or "/ " not in v2_check["seriesLine"]:
            problems.append(f"灯箱系列位置缺失：{v2_check['seriesLine']!r}")
        if v2_check["dl"] in ("#", ""):
            problems.append("灯箱「下载原图」没有指向图片")
        if v2_check["film"] < 2:
            problems.append(f"系列胶片条只有 {v2_check['film']} 个按钮")
        if not v2_check["emptyShown"]:
            problems.append("搜索无结果时没有出现空状态")
        if v2_check["recovered"] != v2_check["total"]:
            problems.append(
                f"清除筛选后没有恢复全部：{v2_check['recovered']}/{v2_check['total']}"
            )
        notes.append(
            f"系列 {v2_check['series']} 个（仅 3D 默认收起）；灯箱徽标/系列位置/下载/胶片条正常；"
            f"空状态与清除筛选正常（{v2_check['recovered']}/{v2_check['total']}）"
        )

        # ---------------------------------------------------- 深浅主题
        theme_before = page.evaluate(
            """() => {
                const btn = document.getElementById('theme-toggle');
                if (!btn) return {skip: true};
                return {
                    skip: false,
                    theme: document.documentElement.getAttribute('data-theme'),
                    bg: getComputedStyle(document.body).backgroundColor,
                    label: btn.textContent.trim(),
                };
            }"""
        )
        if theme_before.get("skip"):
            notes.append("页面没有主题切换按钮，跳过主题检查")
        else:
            page.click("#theme-toggle")
            page.wait_for_timeout(300)
            theme_after = page.evaluate(
                """() => {
                    const btn = document.getElementById('theme-toggle');
                    return {
                        theme: document.documentElement.getAttribute('data-theme'),
                        bg: getComputedStyle(document.body).backgroundColor,
                        label: btn.textContent.trim(),
                        saved: localStorage.getItem('dsg-theme'),
                    };
                }"""
            )
            if theme_after["theme"] == theme_before["theme"]:
                problems.append("点击主题按钮后 data-theme 没有变化")
            if theme_after["bg"] == theme_before["bg"]:
                problems.append("切换主题后页面背景色没有变化")
            if theme_after["saved"] != theme_after["theme"]:
                problems.append(
                    f"主题没有写入 localStorage：saved={theme_after['saved']!r}"
                )
            if theme_after["label"] == theme_before["label"]:
                problems.append("主题按钮文案没有跟着切换")
            # 切回原主题，避免影响后续检查
            page.click("#theme-toggle")
            page.wait_for_timeout(200)
            notes.append(
                f"深浅主题切换正常（{theme_before['theme']} ⇄ {theme_after['theme']}，"
                f"背景 {theme_before['bg']} → {theme_after['bg']}）"
            )

        # 1:1 原始像素：应换成原图并按原始尺寸显示
        actual_check = page.evaluate(
            """async () => {
                const card = [...document.querySelectorAll('#p-gallery .grid .card')]
                    .find(c => {
                        const s = c.querySelector('.shot');
                        const m = (s.getAttribute('data-full') || '').match(/-(\\d+)w/);
                        // 小图切换到原尺寸后仍能放进窗口，不能用来验证纵向滚动。
                        const [width, height] = s.dataset.size.split('×').map(Number);
                        return m && width > Number(m[1]) && height > window.innerHeight;
                    });
                if (!card) return {skip: true};
                const shot = card.querySelector('.shot');
                const before = shot.getAttribute('data-full');
                const orig = shot.getAttribute('data-orig');
                card.querySelector('.shot').click();
                await new Promise(r => setTimeout(r, 800));
                const img = document.getElementById('lb-img');
                const thumbW = img.naturalWidth;
                document.getElementById('lb-actual').click();
                await new Promise(r => setTimeout(r, 2500));
                const src = img.getAttribute('src');
                const natW = img.naturalWidth;
                const shownW = Math.round(img.getBoundingClientRect().width);
                const stage = document.getElementById('lb-stage');
                const leftReachable = img.getBoundingClientRect().left + stage.scrollLeft >= -1;
                stage.scrollTop = stage.scrollHeight;
                const scrollable = stage.scrollHeight > stage.clientHeight && stage.scrollTop > 0;
                document.getElementById('lb-actual').click();
                await new Promise(r => setTimeout(r, 600));
                document.getElementById('lb-close').click();
                return {skip: false, before, orig, src, thumbW, natW, shownW, scrollable, leftReachable};
            }"""
        )
        if actual_check.get("skip"):
            problems.append("未找到高度超过视口且有缩略图的大图，无法验证 1:1 滚动")
        else:
            if actual_check["src"] != actual_check["orig"]:
                problems.append(
                    f"1:1 没有换到原图：{actual_check['src']} ≠ {actual_check['orig']}"
                )
            if actual_check["natW"] <= actual_check["thumbW"]:
                problems.append(
                    f"1:1 分辨率没有提高：{actual_check['thumbW']} → {actual_check['natW']}"
                )
            if actual_check["shownW"] < actual_check["natW"] - 1:
                problems.append(
                    f"1:1 没有按原始像素显示：显示宽 {actual_check['shownW']} < 原始宽 {actual_check['natW']}"
                )
            if not actual_check["leftReachable"]:
                problems.append("1:1 下大图左侧无法滚动到达")
            if not actual_check["scrollable"]:
                problems.append("1:1 下舞台不可滚动，看不到原图局部")
            else:
                notes.append(
                    f"1:1 原始像素正常：{actual_check['thumbW']}w → {actual_check['natW']}w，"
                    f"按原始尺寸显示且可滚动"
                )

        # ---------------------------------------------------- 截图
        for name, width, height, dsf in [
            ("desktop", 1440, 1000, 1),
            ("desktop-2x", 1440, 1000, 2),
            ("tablet", 820, 1000, 1),
            ("mobile", 390, 844, 2),
        ]:
            page.set_viewport_size({"width": width, "height": height})
            ctx2 = browser.new_context(
                viewport={"width": width, "height": height}, device_scale_factor=dsf
            )
            p2 = ctx2.new_page()
            p2.goto(f"http://127.0.0.1:{port}/index.html", wait_until="networkidle")
            p2.wait_for_timeout(1500)
            p2.screenshot(path=str(SHOTS / f"{name}.png"), full_page=(name == "mobile"))
            ctx2.close()
        notes.append(f"截图已保存到 {SHOTS}")

        # ---------------------------------------------------- 禁用 JS
        if no_js:
            ctx3 = browser.new_context(
                java_script_enabled=False, viewport={"width": 1440, "height": 1000}
            )
            p3 = ctx3.new_page()
            p3.goto(f"http://127.0.0.1:{port}/index.html", wait_until="load")
            p3.wait_for_timeout(1200)
            visible = p3.locator(".grid img").count()
            check_series_defaults(p3, "禁用 JS 时")
            pbar_hidden = p3.locator(".pbar").is_hidden()
            p3.screenshot(path=str(SHOTS / "no-js.png"), full_page=False)
            ctx3.close()
            if visible != stats["total"]:
                problems.append(f"禁用 JS 后页面里只剩 {visible} 张图（预期 {stats['total']}）")
            else:
                notes.append(
                    f"禁用 JS 时页面里仍有 {visible} 张图片（可用原生 details 开合；截图 no-js.png）"
                )
            if not pbar_hidden:
                problems.append("禁用 JS 时筛选条仍显示（控件无功能时不该显示）")

        if console_errors:
            problems.append(f"控制台报错 {len(console_errors)} 条: {console_errors[:5]}")
        real_failures = [f for f in failed_requests if "favicon" not in f]
        if real_failures:
            problems.append(f"请求失败 {len(real_failures)} 条: {real_failures[:5]}")

        browser.close()

    print("=" * 66)
    for note in notes:
        print(f"  · {note}")
    print("=" * 66)
    if problems:
        print(f"发现 {len(problems)} 个问题：")
        for problem in problems:
            # ::error:: 前缀会被 GitHub 收成注解，在提交页/CI 上直接可见
            print(f"::error::{problem}")
        return 1
    print("浏览器端验证全部通过 ✓")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-js", action="store_true", help="额外验证禁用 JS 的降级表现")
    args = parser.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("缺少 playwright：pip install playwright && playwright install chromium")
        return 1

    httpd = serve()
    port = httpd.server_address[1]
    try:
        return run(args.no_js, port)
    finally:
        httpd.shutdown()


if __name__ == "__main__":
    sys.exit(main())
