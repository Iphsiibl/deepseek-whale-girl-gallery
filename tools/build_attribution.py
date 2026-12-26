#!/usr/bin/env python3
"""从出处文件生成 ATTRIBUTION.md 里的「社区二创全集」署名表。

CC BY 要求**逐图署名**，且署名要能随作品一起看到（页面卡片上已有作者行，
这里负责仓库内的完整台账）。手抄 140+ 行既慢又易错，用生成器保证与
`docs/community/_meta.json` 永远一致。

用法
----
    python tools/build_attribution.py           # 更新 ATTRIBUTION.md
    python tools/build_attribution.py --check   # 只检查（CI 用）
"""

from __future__ import annotations

import argparse
import json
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
META_PATH = DOCS_DIR / "community" / "_meta.json"
TARGET = REPO_ROOT / "ATTRIBUTION.md"

BEGIN_MARK = "<!-- BEGIN:community-table -->"
END_MARK = "<!-- END:community-table -->"

UNKNOWN_AUTHOR = "作者未知（上游未标注）"


def esc(value: object) -> str:
    return str(value if value is not None else "").replace("|", "\\|").replace("\n", " ").strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 ATTRIBUTION.md 的社区署名表")
    parser.add_argument("--check", action="store_true", help="只检查，不修改")
    args = parser.parse_args()

    if not META_PATH.exists():
        sys.exit(f"缺少 {META_PATH}，请先运行 python tools/import_upstream.py")
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    works = meta["works"]

    def key(w: dict) -> tuple:
        issue = w.get("issue")
        return (0 if isinstance(issue, int) else 1, issue if isinstance(issue, int) else 0, w["id"])

    rows = []
    for work in sorted(works.values(), key=key):
        author = work.get("author") or UNKNOWN_AUTHOR
        title = esc(work.get("title") or work["id"])
        issue = work.get("issue")
        issue_link = (
            f"[#{issue}]({work['issueUrl']})" if work.get("issueUrl") else (f"#{issue}" if issue else "—")
        )
        source = esc(work.get("source") or "—")
        if not issue and source.startswith("https://"):
            source = f"[原始出处]({source})"
        creation = esc(work.get("creationType") or "—")
        license_ = esc(work.get("license") or "")
        handmade = "手作" if work.get("handmade") else "AI/未标注"
        file_name = esc(work.get("file") or work["id"])
        rows.append(
            f"| `{file_name}` | {title} | {esc(author)} | {issue_link} | {creation} · {handmade} | "
            f"{source}{(' · ' + license_) if license_ else ''} |"
        )

    table = "\n".join(
        [
            BEGIN_MARK,
            "",
            f"共 {len(rows)} 件，收录自[鲸鱼娘开源资产库](https://github.com/TreapGoGo/deepseek-whale-girl)、哔哩哔哩与各创作者的 GitHub 项目。作品逐件授权，未标注的作者不做推测。",
            "",
            "角色原作「溟月」来自[上善无形](https://www.pixiv.net/users/62155430)，女仆鲸鱼娘由 [ZipZipPipe](https://www.pixiv.net/users/18604994) 再设计。以下来源另有说明。",
            "",
            "- [邦多利素世](https://www.bilibili.com/opus/1255030216066072599) 发布的 AI 服装参考图供非商业取用，单张标题按画面整理。",
            "- [深海女仆工坊](https://github.com/Small-tailqwq/dsh-deep-whale/blob/main/maid-atelier/NOTICE)由 Small-tailqwq 在上述设计上再创作，含 AI 重绘与抠图的启动页立绘及表情原图。",
            "- [晴窗鲸语](https://github.com/suzuran3191027868-bot/dsh-whale-window/blob/main/whale-window/NOTICE.md)由 suzuran3191027868-bot 发布，参考 Small-tailqwq 的深海女仆工坊和 sunmy0619 的[晴空之室](https://github.com/sunmy0619/codex-sunroom-theme)，以 AI 改绘为海边捧饭的四时窗景与头像。",
            "",
            "- [YunYueSama](https://github.com/YunYueSama/codex-deepseek-pet) 制作了桌宠设定图、动作图集和立绘。其新增贡献适用[大肥鱼项目署名许可 1.0 全文](docs/licenses/YunYueSama-ATTRIBUTION-1.0.txt)，第三方参考素材另见[许可范围](https://github.com/YunYueSama/codex-deepseek-pet/blob/15aa825e16c832a049800797789506e639ddba09/ASSET_LICENSE.md)。",
            "- [xiaoweigen](https://github.com/xiaoweigen/deepseek-dafeiyu-assets/tree/main/characters/whale-girl) 参考 YunYueSama 的 Q 版设定，以 AI 辅助改编基础和古风六视图、佩剑和长枪三视图。[原始署名及修改说明](https://github.com/xiaoweigen/deepseek-dafeiyu-assets/blob/main/NOTICE.md)。",
            "- [AI Girls 3D（dora2114）](https://github.com/dora2114/ai-girls-3d/blob/main/NOTICE.md) 以 AI 辅助整理视角，使用 Tripo 建模并渲染鲸鱼女仆的[标准版](https://github.com/dora2114/ai-girls-3d/tree/main/models/deepseek-classic)、[小比例](https://github.com/dora2114/ai-girls-3d/tree/main/models/deepseek-short)和[低模版](https://github.com/dora2114/ai-girls-3d/tree/main/models/deepseek-lowpoly)。",
            "- [JAdpp](https://github.com/JAdpp/dsh-whale-galgame/blob/046b848f244450e6e636335766276bf3343fe84b/NOTICE.md) 以 Small-tailqwq 的[深海女仆工坊](https://github.com/Small-tailqwq/dsh-deep-whale/tree/main/maid-atelier)立绘为基础改编了八种表情。",
            "- [luckui](https://github.com/luckui/dsh-game/blob/a0cf8afa4bf90baf52b3067abe0530175e57f0b9/packages/dsh-game/assets/dafeiyu/LICENSE.md) 参考上善无形、ZipZipPipe、YunYueSama 与 xiaoweigen 的设定，另参考 [xxnb0 角色包](https://github.com/xxnb0/deepseek-chan-fanpack)及[鲸鱼娘开源资产库](https://github.com/TreapGoGo/deepseek-whale-girl)。原片由 Seedream、Seedance 辅助制作，画廊从九段动画中各取中间一帧，保留透明背景。",
            "",
            "上述改编的角色原型为[上善无形的「溟月」](https://www.bilibili.com/opus/1231977657712771073)，女仆二设见 ZipZipPipe 的[《AI娘化》](https://www.pixiv.net/artworks/148186519)与[《大AI和小AI们》](https://www.bilibili.com/video/BV1tE9XBbErS/?t=5)。画廊按需等比缩放、压缩为 WebP 并生成多档展示图。表中标有 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.zh-hans) 的作品及其展示版均须署名、仅供非商业使用，改编后按相同许可分享。",
            "",
            "| 文件 | 作品 | 作者 | 投稿 | 创作类型 | 来源 / 许可 |",
            "| --- | --- | --- | --- | --- | --- |",
            *rows,
            "",
            END_MARK,
        ]
    )

    if not TARGET.exists():
        sys.exit(f"缺少 {TARGET}")
    document = TARGET.read_text(encoding="utf-8")
    if BEGIN_MARK not in document or END_MARK not in document:
        sys.exit(f"{TARGET.name} 里找不到 {BEGIN_MARK} / {END_MARK} 标记")
    start = document.index(BEGIN_MARK)
    end = document.index(END_MARK) + len(END_MARK)
    new_document = document[:start] + table + document[end:]

    if new_document == document:
        print(f"ATTRIBUTION.md 已是最新（{len(rows)} 条）✓")
        return 0
    if args.check:
        print(f"::error::ATTRIBUTION.md 与出处文件不一致（应为 {len(rows)} 条），请运行 python tools/build_attribution.py")
        return 1
    TARGET.write_text(new_document, encoding="utf-8")
    print(f"已更新 {TARGET.name}：{len(rows)} 条社区署名")
    return 0


if __name__ == "__main__":
    sys.exit(main())
