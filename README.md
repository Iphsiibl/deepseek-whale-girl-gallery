# DeepSeek 鲸鱼娘 · 角色图集

![DeepSeek 鲸鱼娘 · 角色图集](banner.jpg)

「吃白饭的蓝色大肥鱼」——社区共同养出来的 DeepSeek 拟人形象（鲸鱼娘）角色图集。

## 在线预览

**https://iphsiibl.github.io/deepseek-whale-girl-gallery/**

## 目录结构

```
.
├── README.md           # 本文件
├── LICENSE             # CC BY-NC-SA 4.0 全文（适用于本仓库的整理与页面代码）
├── ATTRIBUTION.md      # 每张图片的作者与出处（CC BY 要求署名）
├── banner.jpg          # GitHub 预览图
├── .github/workflows/  # CI：校验页面与图片一致性
├── tools/
│   ├── gallery.py      # 图片管理 CLI：add / remove / list / sync
│   ├── admin.py        # 本地管理台（浏览器里点着管图）：起个本地服务就够
│   ├── admin_ui.html   # 管理台页面（单文件，含上传 / 编辑 / 删除 / 日志）
│   ├── imageopt.py     # 入库前压缩（长边 2560 · WebP q82）
│   ├── make_thumbs.py  # 生成多档展示版 WebP（480 / 960 / 1440 / 1920 宽）
│   ├── import_upstream.py # 从鲸鱼娘开源资产库批量导入社区作品 + 记录出处
│   ├── build_cards.py  # 由出处文件生成页面上的社区卡片
│   ├── render.py       # 由数据源生成其余 4 个分区的图块
│   ├── extract_static.py # 一次性工具：把手写 HTML 抽成数据源（仅首次迁移用）
│   ├── build_attribution.py # 由出处文件生成 ATTRIBUTION.md 署名表
│   ├── sync_srcset.py  # 把清单里的档位同步进页面 srcset / data-full
│   ├── check_gallery.py# 校验页面引用、缩略图清单、原图孤儿
│   ├── check_manifest.py # 比对清单结构（不比字节，避开 libwebp 版本差异）
│   ├── verify_browser.py # Playwright 浏览器端验证（功能 / 性能 / 布局 / 无障碍）
│   └── requirements.txt
├── tools/upstream/     # 上游资产库清单快照（可复现导入的基准）
└── docs/               # GitHub Pages 发布根目录
    ├── index.html      # 画廊页面（单文件，内联 CSS/JS）
    ├── _gallery.json   # 静态分区的数据源（设定图 / 百科 / 换装 / 壁纸）
    ├── .nojekyll       # 关闭 Jekyll 处理，图片原样发布
    ├── thumbs/         # 展示版 WebP（多档，按设备像素比选档）
    ├── sheets/         # 角色设定图原图（Q 版 / 成熟比例三视图）
    ├── moegirl/        # 萌娘百科「DeepSeek娘」条目收录原图
    ├── refs/           # 换装三视图原图
    ├── community/      # 社区二创全集原图
    └── wallpaper/      # 场景壁纸原图
```

## 内容一览

| 分区 | 数量 | 说明 |
| --- | --- | --- |
| 角色设定图 | 2 | Q 版三视图、成熟比例三视图，均附完整生成 Prompt |
| 萌娘百科收录图 | 6 | 含流传最广的「女仆鲸鱼娘」原立绘（1152×2048）与条目头图（2732×4096） |
| 换装三视图 | 7 | 黑礼服人鱼 / 简约短裙 / 长裙 / 细节洛丽塔短裙 / Q 版 / 黑绿 / 黑红 |
| 社区二创全集 | 206 | 来自鲸鱼娘开源资产库，57 位作者署名（另有 36 件上游未标注），逐图署名 + 投稿出处 |
| 场景壁纸 | 3 | 1008×576 静帧 |
| **合计** | **224** | 原图 76.7 MB |

## 角色设定备忘

蓝色渐变长发（发根深海蓝 → 发尾浅青蓝）、头顶呆毛、头侧一对横向展开的**鲸鱼鳍状耳朵**、
深蓝白女仆装（白色蕾丝发箍、深蓝领结 + 椭圆蓝宝石胸针、围裙小鲸鱼刺绣、深蓝玛丽珍鞋）、
身后一条大鲸尾。人设标签为「傲娇嘴甜、聪明但懒、主食白饭、绝对拒绝被叫胖」，管用户叫「鱼片」。

## 形象谱系

1. **2025.06** — B 站 UP「上善无形」AI 创作原创角色「**溟月**」，确立蓝渐变发、呆毛、鲸鳍、鲸尾等基础特征
2. **2026.04** — UP「ZipZipPipe」以 GPT Image 2 融入 DeepSeek 元素，换上深蓝白女仆装，**女仆鲸鱼娘**成型

> 注：该形象并非深度求索官方发布，立绘最初甚至是用竞品模型画的。

## 增删图片

页面上的图片**全部由数据源生成** —— 不要手改 `docs/index.html`，
CI 会把不一致抓出来。

| 分区 | 数据源 | 渲染脚本 |
| --- | --- | --- |
| 社区二创 | `docs/community/_meta.json` | `tools/build_cards.py` |
| 其余 4 个分区 | `docs/_gallery.json` | `tools/render.py` |

### 图形化管理台（推荐）

不想敲命令的话，起一个本地管理台，浏览器里点点就行：

```bash
python -m pip install -r tools/requirements.txt
python tools/admin.py            # 打开 http://127.0.0.1:8765
```

管理台能做这些事：

- **批量加图**：把一个文件夹里的图直接拖进虚线框，一次几十张；填一次标题/作者即可，
  标题支持 `{name}`（文件名）、`{n}`（序号）、`{ext}` 三个占位符
- **入库即压缩**：所有新图先过 `tools/imageopt.py`（长边 2560 · WebP q82），
  压完再生成 480/960/1440/1920 四档展示图，页面永远只加载缩略图
- **改标题 / 作者 / 类型 / 出处**：卡片上点「编辑」，保存即重建
- **删图**：卡片上点「删除」，原图与全部缩略图一起清掉
- **看日志**：右下角实时显示这一轮重建跑了什么、校验有没有过

服务只监听 `127.0.0.1`，不对外网开放；管理台和命令行共用同一套数据层
（`gallery.add_item` / `gallery.remove_item`），两边写出来的数据完全一致。

### 命令行

一条命令连着做完「拷原图 → 压缩 → 算宽高 → 生成多档缩略图 →
重渲染页面 → 更新署名表 → 跑校验」：

```bash
# 看现在有什么
python tools/gallery.py list

# 加一张图（默认入库即压缩）
python tools/gallery.py add ~/Pictures/新图.png --section refs \
    --title "08 新造型" --author "AI 萌图" --desc "蓝白基础款"

# 删一张图（原图与多档缩略图会一起清掉）
python tools/gallery.py remove 01-black-gown --section refs

# 只重建，不改内容（改完元数据之后跑）
python tools/gallery.py sync
```

`--section` 可选值：`sheets`（角色设定图）、`moegirl`（萌娘百科）、
`refs`（换装三视图）、`wallpaper`（壁纸）、`community`（社区二创）。

常用选项：`--id` 自定义 ID（同时决定缩略图文件名）、`--desc` 副标题、
`--source` 出处链接、`--license` 许可标注、`--ai` 标记为 AI 生成、
`--raw` 跳过压缩原样入库、`--dry-run` 只看计划不落盘。

页面顶部的总张数、分区标题里的张数、README 统计表里的数字都会跟着自动更新。

## 页面性能

图一多，页面就容易变卡。这里用的办法：

- **只加载缩略图**：原图再大，页面也只拉 `srcset` 里对应视口的那一档（通常 480w）
- **入库即压缩**：原图统一压到长边 2560 的 WebP，避免仓库和首屏都被大文件拖住
- **算出来的瀑布流**：列宽直接由 CSS 变量算出，不用逐张量 DOM，
  卡片一多也不会出现「排完一遍再重排」的卡顿
- **离屏整块跳过**：作者分栏用 `content-visibility: auto`，屏幕外的分栏不参与渲染
- **单文件页面**：CSS/JS 全内联，零外部请求；关掉 JS 也能完整浏览

浏览器端验证（`python tools/verify_browser.py`）会实际测这些指标：
图片全部加载成功、瀑布流零重叠、`CLS = 0`、灯箱与筛选可用。

同一台机器上对着改造前后的页面各跑 5 次取中位数（224 张图）：

| 指标 | 改造前 | 改造后 |
| --- | --- | --- |
| 首屏 LCP | 776 ms | 736 ms |
| load 事件 | 184 ms | 135 ms |
| 首屏传输字节 | 1023 KB | 486 KB（**−52%**） |
| 首屏请求数 | 23 | 15（**−35%**） |
| 主线程长任务 | 152 ms | 114 ms |

> 2026-11-29 页面体验重构（[设计契约](docs/design/page-ux-redesign.md)）后同法复测
> （1440×900 @1x，load + 2.5s，仅统计 webp transferSize）：首屏 18 张 / **523 KB**，
> 全部来自四个静态分区；社区二创整块在折叠线以下，署名墙与「作者未知」挪到分区末尾后
> 不再进入首轮预取（墙排在社区分区最前面时是 36 张 / 1302 KB）。取舍记录见契约 §3。

## 深浅主题

右上角一键切换，主题记在 `localStorage`（键名 `dsg-theme`），
跟随系统的 `prefers-color-scheme` 首次判定。
颜色全部走 CSS 变量，深色是海蓝色夜航风，浅色是纸白清透风。

## 许可与署名

- 本仓库的**页面代码与整理工作**采用 [CC BY-NC-SA 4.0](LICENSE)（署名 — 非商业性使用 — 相同方式共享）。
- 仓库内的**每一张图片版权归各自作者所有**，许可条件以源站标注为准，详见 [ATTRIBUTION.md](ATTRIBUTION.md)。
- 社区二创全集收录自 [鲸鱼娘开源资产库](https://github.com/TreapGoGo/deepseek-whale-girl)：
  上游明确声明「**收录不把图片变成 MIT 素材**」，每件作品仍按其作者/投稿声明授权，
  逐件记录在 [ATTRIBUTION.md](ATTRIBUTION.md)；上游未标注作者的作品如实记为「作者未知（上游未标注）」，不做推测。
- 整体角色形象源自「溟月」（CC BY-NC-SA 4.0）：需署名、**禁止商用**、衍生作品须以相同协议开放。
- 本仓库为社区同人整理，与深度求索公司无隶属或背书关系。
- 如你是相关权利人并希望移除内容，请提 issue。

## 主要来源

- [鲸鱼娘开源资产库](https://treapgogo.github.io/deepseek-whale-girl/) — 126 张社区画廊、Prompt、ComfyUI 工作流
- [萌娘百科「DeepSeek娘」](https://mzh.moegirl.org.cn/DeepSeek%E5%A8%98) — 条目与图片归档
- [AI 萌图 · 大肥鱼娘三视图设定集](https://aigengtu.com/refs?lang=zh-Hant) — 7 套换装参考
- [dsh-whale-girl-wallpaper](https://github.com/QWEQ-CELL-DEL/dsh-whale-girl-wallpaper) — DeepSeek Harness 社区皮肤壁纸
- [Civitai · DeepSeek 鲸鱼娘 LoRA](https://civitai.red/models/2697171) — Krea 2 / IllustriousXL / Anima 三版本
- [PixAI 作品集](https://pixai.art/uk/artwork/2048994181303798139)
