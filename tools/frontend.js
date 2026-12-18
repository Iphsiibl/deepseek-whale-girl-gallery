(function () {
  "use strict";

  var doc = document;
  var shots = Array.prototype.slice.call(doc.querySelectorAll(".shot"));
  var grids = Array.prototype.slice.call(doc.querySelectorAll(".grid:not(.grid-solo)"));
  var parts = Array.prototype.slice.call(doc.querySelectorAll("section.part"));

  /* ---------------------------------------------------------- 统计 */

  function setStat(id, value) {
    var el = doc.getElementById(id);
    if (el) el.textContent = String(value);
  }
  setStat("stat-count", shots.length);
  setStat("stat-parts", parts.length);
  parts.forEach(function (part) {
    var badge = part.querySelector(".count");
    if (badge) {
      var n = part.querySelectorAll(".shot").length;
      badge.textContent = n + " 张";
    }
  });

  // 实际下载量（Resource Timing）—— 仅作展示，不影响布局
  function updateLive() {
    try {
      var res = performance.getEntriesByType("resource");
      var bytes = 0, images = 0;
      res.forEach(function (r) {
        if (/\.webp$/i.test(r.name)) { bytes += r.transferSize || r.encodedBodySize || 0; images++; }
      });
      setStat(
        "stat-live",
        bytes > 0 ? " · 本次已加载 " + (bytes / 1024).toFixed(0) + " KB / " + images + " 张展示图" : ""
      );
    } catch (e) { /* Resource Timing 不可用时静默跳过 */ }
  }

  // load 事件时懒加载的图片往往还没开始下载，Resource Timing 里一张图都没有。
  // 用 PerformanceObserver 盯着资源完成事件，才能实时反映"已加载多少"。
  function watchDownloads() {
    try {
      var po = new PerformanceObserver(function () { updateLive(); });
      po.observe({ type: "resource", buffered: true });
    } catch (e) { /* 浏览器不支持则退回 load 时的单次采样 */ }
  }

  /* ---------------------------------------------------------- 主题 */

  var THEME_KEY = "dsg-theme";

  function themeNow() {
    return doc.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
  }

  /* 只改 DOM，不写 localStorage —— 启动时同步一次，免得把「跟随系统」的
     默认值当成用户的选择存下来。 */
  function paintTheme(theme) {
    var t = theme === "light" ? "light" : "dark";
    doc.documentElement.setAttribute("data-theme", t);
    var btn = doc.getElementById("theme-toggle");
    if (btn) {
      var ico = btn.querySelector(".ico");
      var txt = btn.querySelector(".txt");
      if (ico) ico.textContent = t === "dark" ? "☀" : "☾";
      if (txt) txt.textContent = t === "dark" ? "浅色" : "深色";
      var label = t === "dark" ? "切换到浅色主题" : "切换到深色主题";
      btn.setAttribute("aria-label", label);
      btn.setAttribute("title", label);
    }
    var meta = doc.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", t === "dark" ? "#0a1428" : "#e9f0f9");
  }

  var themeBtn = doc.getElementById("theme-toggle");
  if (themeBtn) {
    themeBtn.addEventListener("click", function () {
      var next = themeNow() === "dark" ? "light" : "dark";
      paintTheme(next);
      try { localStorage.setItem(THEME_KEY, next); } catch (e) { /* 无痕模式忽略 */ }
    });
  }
  paintTheme(themeNow());

  /* ---------------------------------------------------------- 瀑布流布局 */

  /* 行高 1px、row-gap 0，竖直间距靠 span 多留的行数制造 */
  var ROW_GAP_PX = 18;
  var MAX_WRAP = 1320;

  /* 列宽完全由 CSS 变量算出来：脚本读 --grid-min / --grid-gap / --grid-cols /
     --wrap-pad，样式表读同一组变量，两边永远对得上。
     旧实现用 getBoundingClientRect() 量每张卡片说明区的高度，一页要量几百次，
     是首屏卡顿的主因；而且给离屏内容加 content-visibility:auto 之后，
     被跳过的子树根本没有盒子，量不出来 —— 改成纯算术，零 DOM 读取。 */
  function layoutMetrics() {
    var cs = window.getComputedStyle(doc.documentElement);
    function num(name, fallback) {
      var v = parseFloat(cs.getPropertyValue(name));
      return isNaN(v) ? fallback : v;
    }
    var min = num("--grid-min", 250);
    var gap = num("--grid-gap", 18);
    var pad = num("--wrap-pad", 48);
    var colsVar = (cs.getPropertyValue("--grid-cols") || "auto").trim();
    var width = Math.min(MAX_WRAP, doc.documentElement.clientWidth) - pad;
    if (!(width > 0)) width = Math.min(MAX_WRAP, doc.documentElement.clientWidth) || 320;
    var cols;
    if (colsVar !== "auto") {
      cols = parseInt(colsVar, 10) || 1;
    } else {
      cols = Math.max(1, Math.floor((width + gap) / (min + gap)));
    }
    var colW = (width - gap * (cols - 1)) / cols;
    return { colW: colW, cols: cols };
  }

  /* 说明区高度是固定值（--cap-h），卡片占位就能直接算出来：
     图片高 = 内容宽 / 宽高比；卡片 = 1px 上边框 + 图片 + 1px 图片下边框
     + 说明区 + 1px 下边框；行跨度再留 ROW_GAP_PX 作为视觉间距。 */
  function layoutAll(force) {
    var m = layoutMetrics();
    var colW = m.colW;
    if (!(colW > 0)) return;
    var contentW = colW - 2;              // 卡片左右各 1px 边框
    if (contentW <= 0) contentW = colW;

    // --- 读：所有网格的说明区高度（固定值，一次读完） ---
    var metas = [];
    for (var g = 0; g < grids.length; g++) {
      var grid = grids[g];
      var capH = parseFloat(window.getComputedStyle(grid).getPropertyValue("--cap-h"));
      if (isNaN(capH) || capH <= 0) capH = 161;
      metas.push([grid, capH]);
    }

    // --- 写：aspect-ratio 与跨行数 ---
    for (var g2 = 0; g2 < metas.length; g2++) {
      var grid2 = metas[g2][0];
      var capH2 = metas[g2][1];
      grid2.classList.add("masonry");
      var cards = grid2.children;
      for (var i = 0; i < cards.length; i++) {
        var card = cards[i];
        if (card.style.display === "none") continue;   // 被筛选隐藏的卡片不参与瀑布流
        var img = card.querySelector("img");
        if (!img) continue;
        var w = parseInt(img.getAttribute("width"), 10) || 0;
        var h = parseInt(img.getAttribute("height"), 10) || 0;
        if (!w || !h) continue;
        img.style.aspectRatio = w + " / " + h;
        var shotH = contentW / (w / h);
        card.style.gridRowEnd = "span " + (Math.ceil(shotH + capH2 + 3) + ROW_GAP_PX);
      }
    }
  }

  /* 合并同一帧内的多次重排请求 */
  function schedule() {
    if (window.requestAnimationFrame) requestAnimationFrame(function () { layoutAll(false); });
    else layoutAll(false);
  }

  var resizeTimer = null;
  window.addEventListener("resize", function () {
    if (resizeTimer) clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () {
      layoutAll(true);
      // 灯箱开着的话，按新视口重新适配图片尺寸
      if (lb.classList.contains("on") && lbImg.naturalWidth) {
        baseW = baseH = 0;
        fitSize();
        applyZoom();
      }
    }, 120);
  });

  // 字体加载完成会改变 caption 高度，需要重排
  if (doc.fonts && doc.fonts.ready && doc.fonts.ready.then) {
    doc.fonts.ready.then(schedule);
  }
  window.addEventListener("load", function () {
    schedule();
    updateLive();
  });
  watchDownloads();
  var liveTimer = null;
  window.addEventListener("scroll", function () {
    if (liveTimer) clearTimeout(liveTimer);
    liveTimer = setTimeout(updateLive, 400);
  }, { passive: true });
  schedule();

  /* ---------------------------------------------------------- 视图 / 筛选（v2 · 契约 page-ux-redesign） */
  /* 页面级筛选：来源 / 类型 / 平铺三种浏览方式 + 类型 + 创作方式 + 作者 + 搜索。
     无 JS 时：只有来源分区（系列是原生 <details open>，可开合），控件不显示。 */

  var body = doc.body;
  var TYPE_LABEL = { character: "立绘与插画", meme: "表情包与梗图", sheet: "设定与参考", scene: "壁纸与场景" };
  var TYPE_KEYS = ["sheet", "character", "meme", "scene"];
  var CT_LABEL = { hand: "手工创作", ai: "AI 生成", mixed: "AI + 手工后期", na: "未说明" };

  function $all(s, r) { return Array.prototype.slice.call((r || doc).querySelectorAll(s)); }
  function el2(tag, cls, text) { var e = doc.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function kidsOf(node, cls) { return Array.prototype.filter.call(node.children, function (n) { return n.classList.contains(cls); }); }
  function fileOf(card) { var s = card.querySelector(".shot"); return s ? (s.getAttribute("data-orig") || "") : ""; }

  var allCards = $all(".card");
  var viewAuthor = doc.getElementById("view-author");
  var mainEl = doc.getElementById("main");
  function readUrlState() {
    var params = new URLSearchParams(window.location.search);
    var mode = params.get("view");
    var type = params.get("type") || "";
    return {
      mode: mode === "type" || mode === "flat" ? mode : "source",
      type: TYPE_KEYS.indexOf(type) >= 0 ? type : "",
      author: (params.get("author") || "").slice(0, 180),
      query: (params.get("q") || "").trim().slice(0, 120)
    };
  }
  var initialUrlState = readUrlState();
  var requestedMode = initialUrlState.mode;
  var queryText = initialUrlState.query;
  var fstate = { mode: "source", type: initialUrlState.type, author: initialUrlState.author, q: queryText.toLowerCase() };
  var searchInput = null, resultStatus = null, searchEditStarted = false;
  var myGrids = [];
  var totop, seriesToggle, lastQ = "";

  function syncUrl(replace) {
    var url = new URL(window.location.href);
    var values = { view: fstate.mode === "source" ? "" : fstate.mode, type: fstate.type, author: fstate.author, q: queryText };
    Object.keys(values).forEach(function (key) {
      if (values[key]) url.searchParams.set(key, values[key]);
      else url.searchParams.delete(key);
    });
    var next = url.pathname + url.search + url.hash;
    var current = window.location.pathname + window.location.search + window.location.hash;
    if (next === current) return;
    window.history[replace ? "replaceState" : "pushState"](window.history.state, "", next);
  }

  function restoreUrlState() {
    var state = readUrlState();
    if (fstate.mode !== "source") restore();
    fstate.mode = "source";
    fstate.type = state.type;
    fstate.author = state.author;
    queryText = state.query;
    fstate.q = queryText.toLowerCase();
    searchEditStarted = false;
    if (searchInput) searchInput.value = queryText;
    setMode(state.mode, { history: false, scroll: false, announce: true });
  }

  /* 检索字段：标题 + 作者 + 系列名 */
  allCards.forEach(function (card) {
    var shot = card.querySelector(".shot"); if (!shot) return;
    if (!card.getAttribute("data-title")) card.setAttribute("data-title", shot.getAttribute("data-title") || "");
    card.setAttribute("data-hay", ((card.getAttribute("data-title") || "") + " " + (card.getAttribute("data-author") || "") + " " + (card.getAttribute("data-series-title") || "")).toLowerCase());
  });

  /* 类型视图 / 平铺视图容器（JS 增强；来源分区是无 JS 的兜底） */
  var typeView = el2("div", "gallery-views"); typeView.id = "type-view"; typeView.hidden = true;
  var flatView = el2("div", "gallery-views"); flatView.id = "flat-view"; flatView.hidden = true;
  var flatShelf = el2("div", "series-shelf"), flatGrid = el2("div", "grid grid-flat-all");
  flatView.appendChild(flatShelf); flatView.appendChild(flatGrid); myGrids.push(flatGrid);
  mainEl.parentNode.insertBefore(typeView, mainEl.nextSibling);
  mainEl.parentNode.insertBefore(flatView, typeView.nextSibling);
  TYPE_KEYS.forEach(function (t) {
    var sec = el2("section", "atype"); sec.id = "t-" + t; sec.setAttribute("data-type", t);
    var h = el2("h3", "atype-h");
    h.appendChild(el2("i", "dot")).setAttribute("data-t", t);
    h.appendChild(doc.createTextNode(TYPE_LABEL[t]));
    h.appendChild(el2("span", "n", ""));
    sec.appendChild(h); typeView.appendChild(sec);
  });

  /* 搬家记录：单元 → 家。还原时按记录顺序 append，次序不变 */
  var home = new Map(), homeNext = new Map(), homeOrder = [];
  $all("#view-author .author-row, #view-author .solo-wall, details.series, .card").forEach(function (u) {
    home.set(u, u.parentNode);
    homeNext.set(u, u.nextElementSibling);
    homeOrder.push(u);
  });
  function restore() {
    /* 倒序插回：先还原靠后的单元，后面的才有可用的锚点 */
    for (var i = homeOrder.length - 1; i >= 0; i--) {
      var u = homeOrder[i], p = home.get(u);
      if (!p || !p.isConnected) continue;
      var nx = homeNext.get(u);
      if (nx && nx.parentNode === p) p.insertBefore(u, nx); else p.appendChild(u);
    }
  }

  var staticRowsBuilt = false;
  function buildStaticRows() {
    if (staticRowsBuilt) return; staticRowsBuilt = true;
    var groups = {};
    allCards.forEach(function (c) {
      if (c.closest("#p-gallery")) return;   /* 社区卡片随作者栏整栏搬 */
      var k = c.getAttribute("data-type") + "|" + c.getAttribute("data-author");
      (groups[k] = groups[k] || []).push(c);
    });
    Object.keys(groups).forEach(function (k) {
      var i = k.indexOf("|"), t = k.slice(0, i), a = k.slice(i + 1), cards2 = groups[k], sec = doc.getElementById("t-" + t);
      if (!sec) return;
      var row = el2("div", "author-row");
      row.setAttribute("data-author", a); row.setAttribute("data-type", t);
      var h = el2("header", "author-h");
      h.appendChild(el2("b", null, a)); h.appendChild(el2("span", "n", cards2.length + " 件"));
      row.appendChild(h);
      var g = el2("div", "grid grid-author"); row.appendChild(g); myGrids.push(g);
      cards2.forEach(function (c) { g.appendChild(c); });
      sec.appendChild(row);
    });
  }
  function enterType() {
    buildStaticRows();
    /* 作者栏可能在类型分组里，也可能在末尾「作者未知」块里 —— 一律按 data-type 归位 */
    $all("#view-author .author-row").forEach(function (row) {
      var dst = doc.getElementById("t-" + row.getAttribute("data-type"));
      if (dst) dst.appendChild(row);
    });
    $all("#type-view .atype").forEach(function (sec) {
      var rows = $all(".author-row", sec), walls = $all(".solo-wall", sec);
      rows.sort(function (a, b) { return $all(".card", b).length - $all(".card", a).length; });
      rows.forEach(function (r) { sec.appendChild(r); });
      walls.forEach(function (w) { sec.appendChild(w); });
      var authors = {};
      $all(".card", sec).forEach(function (c) { authors[c.getAttribute("data-author")] = 1; });
      var n = sec.querySelector(".atype-h .n");
      if (n) n.textContent = $all(".card", sec).length + " 件 · " + Object.keys(authors).length + " 位创作者";
    });
  }
  function enterFlat() {
    allCards.forEach(function (c) { if (!c.closest("#p-gallery")) flatGrid.appendChild(c); });
    $all("#view-author .author-row").forEach(function (row) {
      $all(".series", row).forEach(function (d) { flatShelf.appendChild(d); });
      var g = row.querySelector(".grid-author");
      if (g) kidsOf(g, "card").forEach(function (c) { flatGrid.appendChild(c); });
    });
    $all("#view-author .solo-wall .card").forEach(function (c) { flatGrid.appendChild(c); });
  }

  /* ---------------- 筛选 ---------------- */
  function match(card) {
    if (fstate.type && card.getAttribute("data-type") !== fstate.type) return false;
    if (fstate.author && card.getAttribute("data-author") !== fstate.author) return false;
    if (fstate.q && (card.getAttribute("data-hay") || "").indexOf(fstate.q) < 0) return false;
    return true;
  }
  function anyVisible(node) { return $all(".card", node).some(function (c) { return c.style.display !== "none"; }); }
  var lastQ = "";
  function syncSeriesToggle() {
    if (!seriesToggle) return;
    var anyOpen = $all("details.series").some(function (d) { return d.open && d.style.display !== "none"; });
    seriesToggle.textContent = anyOpen ? "收起系列" : "展开系列";
  }

  var emptyState = doc.getElementById("empty-state");
  function apply(scroll, announce) {
    var shown = 0, wasQ = !!lastQ;
    allCards.forEach(function (c) { var ok = match(c); c.style.display = ok ? "" : "none"; if (ok) shown++; });
    $all("details.series").forEach(function (d) {
      var v = anyVisible(d); d.style.display = v ? "" : "none";
      if (v && fstate.q) d.open = true;                    /* 搜索命中自动展开 */
      else if (wasQ && !fstate.q) d.open = true;           /* 清空搜索回到默认（默认展开） */
    });
    lastQ = fstate.q;
    $all(".author-row").forEach(function (r) { r.style.display = anyVisible(r) ? "" : "none"; });
    $all(".solo-wall").forEach(function (w) { w.style.display = anyVisible(w) ? "" : "none"; });
    $all(".atype-unknown").forEach(function (s) { s.style.display = anyVisible(s) ? "" : "none"; });
    $all(".series-shelf").forEach(function (s) { s.style.display = anyVisible(s) ? "" : "none"; });
    $all("section.part").forEach(function (s) { s.style.display = (fstate.mode === "source" && anyVisible(s)) ? "" : "none"; });
    $all("#type-view .atype").forEach(function (s) { s.style.display = anyVisible(s) ? "" : "none"; });
    flatShelf.style.display = anyVisible(flatShelf) ? "" : "none";

    var filtering = !!(fstate.type || fstate.author || fstate.q);
    body.classList.toggle("show-type", fstate.mode === "flat" || !!fstate.q);
    body.classList.toggle("show-src", fstate.mode !== "source");
    if (emptyState) emptyState.hidden = !(filtering && shown === 0);
    if (announce && resultStatus) resultStatus.textContent = filtering
      ? (shown ? "找到 " + shown + " 张符合条件的图片" : "没有找到符合条件的图片")
      : "显示全部 " + shown + " 张图片";
    relayout();
    if (scroll) {
      if (fstate.mode === "source" && !filtering) {
        window.scrollTo({ top: 0, behavior: "smooth" });
      } else {
        var t = null;
        if (fstate.mode === "type") t = $all("#type-view .atype").filter(function (s) { return s.style.display !== "none"; })[0] || null;
        else if (fstate.mode === "source") t = $all("section.part").filter(function (s) { return s.style.display !== "none"; })[0] || null;
        if (!t) t = $all("details.series, .author-row, .solo-wall, #flat-view .card").filter(function (u) { return u.style.display !== "none" && u.offsetParent; })[0] || null;
        if (t) t.scrollIntoView({ block: "start", behavior: "smooth" });
      }
    }
  }
  function setMode(mode, options) {
    options = options || {};
    if (fstate.mode !== "source") restore();
    fstate.mode = mode;
    typeView.hidden = mode !== "type"; flatView.hidden = mode !== "flat";
    if (mode === "type") enterType();
    if (mode === "flat") enterFlat();
    $all(".fseg [data-mode]").forEach(function (b) {
      var active = b.getAttribute("data-mode") === mode;
      b.classList.toggle("on", active); b.setAttribute("aria-pressed", active ? "true" : "false");
    });
    syncChips(); apply(options.scroll !== false, options.announce !== false); spy(); syncSeriesToggle();
    if (options.history !== false) syncUrl(false);
  }
  function setFilter(kind, value) {
    fstate[kind] = value; syncChips(); apply(true, true); spy(); syncSeriesToggle(); syncUrl(false);
  }
  function syncChips() {
    $all(".fchip[data-kind]").forEach(function (b) {
      var k = b.getAttribute("data-kind"), v = b.getAttribute("data-value");
      var on = v ? fstate[k] === v : !fstate[k];
      b.classList.toggle("on", on); b.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }

  /* ---------------- 自己的瀑布流（类型视图 / 平铺视图的新网格） ---------------- */
  function layoutMine(list) {
    var m = layoutMetrics(), colW = m.colW; if (!(colW > 0)) return;
    var contentW = Math.max(colW - 2, 1);
    list.forEach(function (grid) {
      if (!grid.isConnected || !grid.offsetWidth) return;
      grid.classList.add("masonry");
      var capH = parseFloat(window.getComputedStyle(grid).getPropertyValue("--cap-h"));
      if (isNaN(capH) || capH <= 0) capH = 87;
      var cs = Array.prototype.slice.call(grid.children);
      cs.forEach(function (k) { if (k.classList.contains("series")) k.style.gridRowEnd = "span 1"; });
      cs.forEach(function (k) {
        if (k.style.display === "none") return;
        if (k.classList.contains("series")) { k.style.gridRowEnd = "span " + (Math.ceil(k.getBoundingClientRect().height) + ROW_GAP_PX); return; }
        var img = k.querySelector("img"); if (!img) return;
        var w = parseInt(img.getAttribute("width"), 10) || 0, h = parseInt(img.getAttribute("height"), 10) || 0; if (!w || !h) return;
        img.style.aspectRatio = w + " / " + h;
        k.style.gridRowEnd = "span " + (Math.ceil(contentW / (w / h) + capH + 3) + ROW_GAP_PX);
      });
    });
  }
  function relayout() {
    window.dispatchEvent(new Event("resize"));            /* 复用原 resize → layoutAll(true) */
    requestAnimationFrame(function () { layoutMine(myGrids); });
  }

  /* ---------------- 吸顶栏：筛选区（分区胶囊行已按用户要求移除） ---------------- */
  var jump2 = doc.querySelector(".jump");
  jump2.innerHTML = "";   /* 拆掉静态兜底胶囊（无 JS 时不运行到这里，兜底仍在） */
  function spy() {
    totop.classList.toggle("on", window.scrollY > window.innerHeight * 0.8);
    doc.documentElement.style.scrollPaddingTop = (jump2.offsetHeight + 10) + "px";
  }

  var pbar = el2("div", "pbar"); pbar.id = "pbar"; jump2.appendChild(pbar);
  function grp(label) { var g = el2("div", "grp"); if (label) g.appendChild(el2("span", "lbl", label)); return g; }
  function chip(group, kind, value, label, count, dotType) {
    var b = el2("button", "fchip"); b.type = "button"; b.setAttribute("data-kind", kind); b.setAttribute("data-value", value);
    b.title = label;
    if (dotType) b.appendChild(el2("i", "dot")).setAttribute("data-t", dotType);
    b.appendChild(el2("span", "l", label));
    if (count != null) b.appendChild(el2("span", "n", String(count)));
    b.addEventListener("click", function () { setFilter(kind, value); });
    group.appendChild(b); return b;
  }
  (function buildBar() {
    /* 作者筛选行已删（用户定）：筛选条只有一行。
       作者仍可筛——点卡片上的署名即筛选（再点一次取消）。 */
    var prow1 = el2("div", "prow main");
    pbar.appendChild(prow1);
    var gMode = grp(); prow1.appendChild(gMode);
    var seg = el2("div", "fseg"); seg.setAttribute("role", "group"); seg.setAttribute("aria-label", "浏览方式");
    [["source", "按来源"], ["type", "按类型"], ["flat", "全部平铺"]].forEach(function (o) {
      var b = el2("button", null, o[1]); b.type = "button"; b.setAttribute("data-mode", o[0]); b.setAttribute("aria-pressed", "false");
      b.addEventListener("click", function () { setMode(o[0]); });
      seg.appendChild(b);
    });
    gMode.appendChild(seg);
    /* 窄屏只留「筛选 / 浏览方式 / 展开系列」，其余收进「筛选」面板 */
    var ft = el2("button", "tbtn", "筛选"); ft.type = "button"; ft.id = "ftoggle"; ft.style.flex = "none";
    ft.setAttribute("aria-expanded", "false"); ft.setAttribute("aria-controls", "type-filter-group");
    ft.addEventListener("click", function () {
      pbar.classList.toggle("expanded");
      var expanded = pbar.classList.contains("expanded");
      ft.classList.toggle("on", expanded); ft.setAttribute("aria-expanded", expanded ? "true" : "false");
    });
    prow1.insertBefore(ft, gMode);
    var sep1 = el2("span", "sep hide-narrow"); prow1.appendChild(sep1);
    var gType = grp("类型"); gType.id = "type-filter-group"; gType.setAttribute("role", "group");
    gType.setAttribute("aria-label", "按类型筛选"); gType.classList.add("hide-narrow"); prow1.appendChild(gType);
    chip(gType, "type", "", "全部");
    TYPE_KEYS.forEach(function (t) {
      chip(gType, "type", t, TYPE_LABEL[t], null, t);
    });
    var se = el2("label", "search"), inp = el2("input"); inp.type = "search";
    inp.placeholder = "搜索标题 / 作者 / 系列"; inp.setAttribute("aria-label", "搜索标题、作者或系列");
    inp.maxLength = 120; searchInput = inp; inp.value = queryText;
    se.appendChild(inp);
    resultStatus = el2("span", "sr-only"); resultStatus.id = "filter-status";
    resultStatus.setAttribute("role", "status"); resultStatus.setAttribute("aria-live", "polite");
    resultStatus.setAttribute("aria-atomic", "true"); pbar.appendChild(resultStatus);
    seriesToggle = el2("button", "tbtn", "展开系列"); seriesToggle.type = "button";
    seriesToggle.addEventListener("click", function () {
      var anyOpen = $all("details.series").some(function (d) { return d.open && d.style.display !== "none"; });
      $all("details.series").forEach(function (d) { if (d.style.display !== "none") d.open = !anyOpen; });
      relayout(); syncSeriesToggle();
    });
    prow1.appendChild(seriesToggle);   /* 放在搜索框前面：行内横向滚动时它始终可见 */
    prow1.appendChild(se);
    inp.addEventListener("input", function () {
      queryText = inp.value.trim(); fstate.q = queryText.toLowerCase();
      syncUrl(searchEditStarted); searchEditStarted = true;
      apply(!!fstate.q, true);
    });
    inp.addEventListener("blur", function () { searchEditStarted = false; });
  })();

  totop = el2("button", "totop", "↑ 顶部"); totop.type = "button"; totop.setAttribute("aria-label", "回到顶部");
  totop.addEventListener("click", function () { window.scrollTo({ top: 0, behavior: "smooth" }); });
  body.appendChild(totop);

  /* 卡片上的作者名 / 类型标签点击即筛选 */
  doc.addEventListener("click", function (event) {
    var by = event.target.closest("[data-author-click]");
    if (by) {
      var a = by.getAttribute("data-author-click");
      setFilter("author", fstate.author === a ? "" : a);
      return;
    }
    var tp = event.target.closest(".type-pill");
    if (tp) {
      event.preventDefault(); event.stopPropagation();
      var t = tp.getAttribute("data-t");
      setFilter("type", fstate.type === t ? "" : t);
    }
  });
  if (emptyState) {
    doc.getElementById("empty-clear").addEventListener("click", function () {
      fstate.type = fstate.author = fstate.ct = fstate.q = ""; queryText = "";
      if (searchInput) searchInput.value = "";
      syncChips(); apply(true, true); syncUrl(false);
    });
  }
  /* 系列开合后重排内部网格 */
  $all("details.series").forEach(function (d) {
    d.addEventListener("toggle", function () {
      var g = d.querySelector(".series-grid"); if (g) layoutMine([g]);
      syncSeriesToggle();
    });
  });

  var spyTimer = null;
  window.addEventListener("scroll", function () {
    if (spyTimer) clearTimeout(spyTimer);
    spyTimer = setTimeout(spy, 90);
  }, { passive: true });
  var rt2 = null;
  window.addEventListener("resize", function () {
    if (rt2) clearTimeout(rt2);
    rt2 = setTimeout(function () { layoutMine(myGrids); spy(); }, 160);
  });
  setMode(requestedMode, { history: false, scroll: false, announce: false });
  window.addEventListener("popstate", restoreUrlState);
  window.addEventListener("load", function () { setTimeout(function () { layoutMine(myGrids); spy(); }, 250); });

  /* ---------------------------------------------------------- 灯箱 */
  /* ---------------------------------------------------------- 灯箱 */

  var lb = doc.getElementById("lightbox");
  var lbImg = doc.getElementById("lb-img");
  var lbStage = doc.getElementById("lb-stage");
  var lbTitle = doc.getElementById("lb-title");
  var lbDesc = doc.getElementById("lb-desc");
  var lbMeta = doc.getElementById("lb-meta");
  var lbCount = doc.getElementById("lb-count");
  var lbOrig = doc.getElementById("lb-orig");
  var lbOpen = doc.getElementById("lb-open");
  var current = -1;
  var zoom = 1;
  var baseW = 0;
  var baseH = 0;
  var actual = false;   // 是否 1:1 显示原始像素
  var lastFocused = null;

  /* 缩放用 width/height 而不是 transform：transform 只是视觉变换，
     不会撑开布局盒，缩放后超出视口的部分就永远滚不到。 */
  function fitSize() {
    var nw = lbImg.naturalWidth || 1;
    var nh = lbImg.naturalHeight || 1;
    var maxW = Math.max(200, lbStage.clientWidth - 152);
    var maxH = Math.max(160, lbStage.clientHeight - 196);
    var s = Math.min(maxW / nw, maxH / nh, 1);
    baseW = nw * s;
    baseH = nh * s;
  }

  function applyZoom() {
    // 1:1 模式：按原始像素尺寸显示（不缩放到窗口），靠舞台滚动查看局部
    if (actual) {
      var nw = lbImg.naturalWidth;
      var nh = lbImg.naturalHeight;
      lbImg.style.width = (nw ? nw * zoom : baseW) + "px";
      lbImg.style.height = (nh ? nh * zoom : baseH) + "px";
      return;
    }
    if (!baseW) fitSize();
    lbImg.style.width = baseW * zoom + "px";
    lbImg.style.height = baseH * zoom + "px";
  }

  /* 1:1 原始像素：加载真正的原图并按自然尺寸显示。
     平时灯箱用最大档缩略图（几百 KB，秒开），放大到像素级再看原图。 */
  function setActual(on) {
    if (current < 0) return;
    var shot = shots[current];
    var orig = shot.getAttribute("data-orig") || "";
    var full = shot.getAttribute("data-full") || "";
    actual = !!on && !!orig;
    zoom = 1;
    baseW = baseH = 0;
    lbImg.onload = function () { fitSize(); applyZoom(); };
    var src = actual ? orig : (full || orig);
    if (src) lbImg.src = src;
    var btn = doc.getElementById("lb-actual");
    if (btn) {
      btn.setAttribute("aria-pressed", actual ? "true" : "false");
      btn.classList.toggle("on", actual);
      btn.title = actual ? "当前：原始像素（点击切回适应窗口）" : "点击查看原始像素 1:1";
    }
    lbOpen.href = (actual ? orig : (full || orig)) || "#";
  }

  function focusables() {
    return Array.prototype.slice.call(
      lb.querySelectorAll('button, a[href], [tabindex]:not([tabindex="-1"])')
    ).filter(function (el) {
      return el.offsetWidth > 0 || el.offsetHeight > 0 || el === document.activeElement;
    });
  }

  function trapFocus(event) {
    // 焦点在灯箱内循环：对话框打开时 Tab 不该跑到背后的页面去
    if (event.key !== "Tab") return;
    var items = focusables();
    if (!items.length) return;
    var first = items[0];
    var last = items[items.length - 1];
    if (event.shiftKey && (document.activeElement === first || !lb.contains(document.activeElement))) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  function show(index) {
    if (index < 0 || index >= shots.length) return;
    current = index;
    zoom = 1;
    var shot = shots[index];
    var full = shot.getAttribute("data-full") || "";
    var title = shot.getAttribute("data-title") || "";
    var desc = shot.getAttribute("data-desc") || "";
    var author = shot.getAttribute("data-author") || "";
    var size = shot.getAttribute("data-size") || "";
    var orig = shot.getAttribute("data-orig") || "";

    lbImg.setAttribute("alt", title);
    zoom = 1;
    baseW = baseH = 0;
    actual = false;
    lbImg.onload = function () { fitSize(); applyZoom(); };
    // 预载相邻两张，切换时不闪
    if (full) lbImg.src = full;
    lbTitle.textContent = title;
    lbDesc.textContent = desc;
    lbMeta.textContent = [author, size].filter(Boolean).join(" · ");
    lbCount.textContent = (index + 1) + " / " + shots.length;
    lbOrig.href = orig || "#";
    lbOpen.href = full || orig || "#";
    // 出处链接（CC BY 署名在灯箱里也要能直达）
    var issueUrl = shot.getAttribute("data-issue") || "";
    var srcText = shot.getAttribute("data-source") || "";
    var lic = shot.getAttribute("data-license") || "";
    lbMeta.title = [srcText, lic ? "许可：" + lic : ""].filter(Boolean).join("　");
    var issueLink = doc.getElementById("lb-issue");
    if (issueLink) {
      if (issueUrl) {
        issueLink.href = issueUrl;
        issueLink.hidden = false;
        issueLink.textContent = "投稿出处 ↗";
      } else {
        issueLink.hidden = true;
      }
    }
    var actualBtn = doc.getElementById("lb-actual");
    if (actualBtn) {
      actualBtn.setAttribute("aria-pressed", "false");
      actualBtn.classList.remove("on");
      actualBtn.title = "点击查看原始像素 1:1";
    }

    lb.classList.add("on");
    doc.body.style.overflow = "hidden";
    // 焦点移进对话框，否则 Tab 会遍历整页（实测要 60+ 次才够到关闭按钮）
    doc.getElementById("lb-close").focus();

    [index - 1, index + 1].forEach(function (i) {
      if (i < 0 || i >= shots.length) return;
      var preload = new Image();
      preload.src = shots[i].getAttribute("data-full") || "";
    });
  }

  function hide() {
    lb.classList.remove("on");
    doc.body.style.overflow = "";
    lbImg.removeAttribute("src");
    lbImg.style.width = "";
    lbImg.style.height = "";
    current = -1;
    if (lastFocused && lastFocused.focus) lastFocused.focus();
  }

  function step(delta) {
    if (current < 0) return;
    var next = current + delta;
    if (next < 0) next = shots.length - 1;
    if (next >= shots.length) next = 0;
    show(next);
  }

  shots.forEach(function (shot, index) {
    shot.addEventListener("click", function (event) {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
      event.preventDefault();
      lastFocused = shot;
      show(index);
    });
  });

  doc.getElementById("lb-close").addEventListener("click", hide);
  doc.getElementById("lb-actual").addEventListener("click", function () { setActual(!actual); });
  doc.getElementById("lb-prev").addEventListener("click", function () { step(-1); });
  doc.getElementById("lb-next").addEventListener("click", function () { step(1); });
  doc.getElementById("lb-stage").addEventListener("click", function (event) {
    if (event.target === doc.getElementById("lb-stage") || event.target === lbImg) hide();
  });

  doc.addEventListener("keydown", function (event) {
    if (!lb.classList.contains("on")) return;
    if (event.key === "Escape") { hide(); }
    else if (event.key === "ArrowLeft") { step(-1); }
    else if (event.key === "ArrowRight") { step(1); }
    else if (event.key === "Home") { show(0); }
    else if (event.key === "End") { show(shots.length - 1); }
    else if (event.key === "+" || event.key === "=") {
      zoom = Math.min(3, zoom * 1.25);
      applyZoom();
    } else if (event.key === "-" || event.key === "_") {
      zoom = Math.max(1, zoom / 1.25);
      applyZoom();
    }
    trapFocus(event);
  });

  // 触摸左右滑动切换
  var touchX = null, touchY = null;
  lb.addEventListener("touchstart", function (event) {
    if (event.touches.length !== 1) return;
    touchX = event.touches[0].clientX;
    touchY = event.touches[0].clientY;
  }, { passive: true });
  lb.addEventListener("touchend", function (event) {
    if (touchX === null) return;
    var t = event.changedTouches[0];
    var dx = t.clientX - touchX;
    var dy = t.clientY - touchY;
    if (Math.abs(dx) > 55 && Math.abs(dx) > Math.abs(dy)) {
      step(dx < 0 ? 1 : -1);
    } else if (Math.abs(dy) > 90 && Math.abs(dy) > Math.abs(dx)) {
      hide();
    }
    touchX = touchY = null;
  }, { passive: true });
  /* ---------------------------------------------------------- 灯箱增强：徽标 / 系列位置 / 下载 / 胶片条 / 双指缩放 */
  var lbBadges = doc.getElementById("lb-badges");
  var lbSeriesLine = doc.getElementById("lb-series");
  var lbFilm = doc.getElementById("lb-film");
  var lbDl = doc.getElementById("lb-dl");
  var lbCountEl = doc.getElementById("lb-count");

  function isCommunityCard(card) { return fileOf(card).indexOf("community/") === 0; }

  function syncLightboxExtra() {
    var m = /^\s*(\d+)\s*\/\s*(\d+)/.exec(lbCountEl.textContent || "");
    if (!m) return;
    var idx = +m[1] - 1;
    var shot = shots[idx];
    if (!shot) return;
    var card = shot.closest(".card");
    var t = card ? card.getAttribute("data-type") : "";
    var ct = card ? (card.getAttribute("data-ct") || "na") : "na";
    var src = card ? (card.getAttribute("data-src") || "") : "";
    lbBadges.innerHTML = "";
    lbBadges.appendChild(el2("span", "bt", TYPE_LABEL[t] || t));
    lbBadges.appendChild(el2("span", null, CT_LABEL[ct] || ct));
    if (src) lbBadges.appendChild(el2("span", null, src));
    lbBadges.hidden = false;
    var st = card ? card.getAttribute("data-series-title") : "";
    if (st) {
      lbSeriesLine.textContent = "系列 · " + st + " · 第 " + card.getAttribute("data-series-idx") + " / " + card.getAttribute("data-series-n") + " 张";
      lbSeriesLine.hidden = false;
    } else lbSeriesLine.hidden = true;
    /* 社区卡片的 data-desc 是创作方式原始值，统一成归一化标签 */
    if (card && isCommunityCard(card) && lbDesc) lbDesc.textContent = CT_LABEL[ct] || lbDesc.textContent;
    var orig = shot.getAttribute("data-orig") || "", full = shot.getAttribute("data-full") || "";
    lbDl.href = orig || full || "#";
    lbDl.hidden = !(orig || full);
    /* 胶片条：当前系列的缩略图，点击跳转 */
    var key = card ? card.getAttribute("data-series-key") : "";
    if (st && key) {
      var d = doc.querySelector('details.series[data-series-key="' + key.replace(/"/g, '\\"') + '"]');
      if (d) {
        lbFilm.innerHTML = "";
        $all(".shot", d).forEach(function (s2) {
          var i2 = shots.indexOf(s2);
          if (i2 < 0) return;
          var b = doc.createElement("button"); b.type = "button";
          if (i2 === idx) b.classList.add("on");
          var im = s2.querySelector("img");
          if (im) { var c2 = im.cloneNode(false); c2.setAttribute("alt", ""); b.appendChild(c2); }
          b.addEventListener("click", function () { show(i2); });
          lbFilm.appendChild(b);
        });
        lbFilm.hidden = lbFilm.children.length < 2;
        var act = lbFilm.querySelector("button.on");
        if (act) act.scrollIntoView({ block: "nearest", inline: "center" });
      }
    } else lbFilm.hidden = true;
  }
  new MutationObserver(syncLightboxExtra).observe(doc.getElementById("lb-title"), { childList: true, characterData: true, subtree: true });

  /* 双指缩放：缩放后舞台可滚动平移；单指左右滑动仍是切换 */
  var pinch = null;
  lb.addEventListener("touchmove", function (event) {
    if (event.touches.length === 2) {
      var dx = event.touches[0].clientX - event.touches[1].clientX;
      var dy = event.touches[0].clientY - event.touches[1].clientY;
      var dist = Math.sqrt(dx * dx + dy * dy);
      if (pinch) {
        zoom = Math.min(3, Math.max(1, pinch.base * dist / pinch.dist));
        applyZoom();
      } else pinch = { base: zoom, dist: dist };
      touchX = touchY = null;    /* 抬起时不当作滑动 */
      if (event.cancelable) event.preventDefault();
    }
  }, { passive: false });
  lb.addEventListener("touchend", function () { pinch = null; }, { passive: true });
})();
