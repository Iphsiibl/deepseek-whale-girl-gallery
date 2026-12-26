"""社区作品的元数据索引。建立索引时不打开任何图片。"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import unicodedata
from urllib.parse import urlsplit


def image_id(work: dict) -> str:
    """同一作者、同一附件即同图。多图稿不能只用帖子 URL 去重。"""
    author = unicodedata.normalize("NFKC", work.get("author") or "").strip().casefold()
    asset = (work.get("attachment") or "").strip()
    if asset:
        url = urlsplit(asset)
        if (url.hostname or "").endswith(".hdslb.com") and url.path.startswith("/bfs/"):
            asset = "bili:" + url.path.split("@", 1)[0]
        elif url.hostname == "github.com" and url.path.startswith("/user-attachments/assets/"):
            asset = "github:" + url.path
    else:
        asset = "id:" + work["id"]
    return "img-" + sha256(f"{author}\0{asset}".encode()).hexdigest()[:24]


def existing_images(works: dict, docs: Path) -> dict[str, str]:
    """只索引文件仍在库中的条目，允许重新导入缺失的文件。"""
    return {image_id(w): wid for wid, w in works.items()
            if w.get("file") and (docs / w["file"]).is_file()}
