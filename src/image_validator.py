# -*- coding: utf-8 -*-
"""
创新点四 · 阶段四：图片文件检查

放置位置：<项目根>/src/image_validator.py

检查数据库里每条 image 的本地文件：
  存在 / 可打开 / 格式 / 宽高 / 大小 / sha256 / 是否重复引用 / 孤儿文件

不修改数据库（只报告）；需要"把坏图改状态"的话是下一阶段的事。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from PIL import Image

_EXT_TO_FMT = {".jpg": "jpg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp", ".avif": "avif"}
_PIL_TO_FMT = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "AVIF": "avif"}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_image_files(conn, project_root: Optional[str | Path] = None) -> dict:
    """逐张检查；返回报告 dict（不写库）。"""
    root = Path(project_root).resolve() if project_root else Path(__file__).resolve().parents[1]
    rows = conn.execute(
        "SELECT image_id,file_path,file_format,width,height,file_size_bytes,sha256 "
        "FROM image ORDER BY image_id").fetchall()

    issues = []
    ok = 0

    def add(iid, fp, code, detail, severity="error"):
        issues.append({"image_id": iid, "file_path": fp, "code": code,
                       "detail": detail, "severity": severity})

    for r in rows:
        iid, fp = r["image_id"], r["file_path"]
        if not fp:
            add(iid, fp, "path_empty", "数据库里 file_path 为空")
            continue
        full = (root / fp).resolve()
        try:
            full.relative_to(root)
        except ValueError:
            add(iid, fp, "path_outside_project", str(full))
            continue

        if not full.exists():
            add(iid, fp, "file_missing", "文件不存在")
            continue
        if not full.is_file():
            add(iid, fp, "not_a_file", "不是文件")
            continue
        size = full.stat().st_size
        if size == 0:
            add(iid, fp, "empty_file", "文件 0 字节")
            continue

        if r["file_size_bytes"] is not None and r["file_size_bytes"] != size:
            add(iid, fp, "size_mismatch", f"DB={r['file_size_bytes']} 磁盘={size}", "warning")
        if r["sha256"]:
            try:
                actual = _sha256(full)
                if actual != r["sha256"]:
                    add(iid, fp, "sha256_mismatch", "DB 的 sha256 与磁盘文件不一致")
            except OSError as exc:
                add(iid, fp, "read_error", str(exc))
                continue

        try:
            with Image.open(full) as im:
                fmt = (im.format or "").upper()
                w, h = im.size
                im.load()
        except Exception as exc:  # PIL.UnidentifiedImageError 等
            add(iid, fp, "invalid_image", f"打不开/损坏：{exc}")
            continue

        detected = _PIL_TO_FMT.get(fmt, fmt.lower())
        if (r["file_format"] or "").lower() != detected:
            add(iid, fp, "format_mismatch",
                f"DB 记 {r['file_format']}，实际 {detected}", "warning")
        if r["width"] is not None and r["width"] != w:
            add(iid, fp, "width_mismatch", f"DB={r['width']} 实际={w}", "warning")
        if r["height"] is not None and r["height"] != h:
            add(iid, fp, "height_mismatch", f"DB={r['height']} 实际={h}", "warning")

    # 数据库中指向同一个路径 / 同一个哈希的多条记录（正常应被 UNIQUE 拦住）
    dup_path = [dict(r) for r in conn.execute(
        "SELECT file_path, COUNT(*) AS n, GROUP_CONCAT(image_id) AS ids "
        "FROM image GROUP BY file_path HAVING COUNT(*) > 1")]
    dup_sha = [dict(r) for r in conn.execute(
        "SELECT sha256, COUNT(*) AS n, GROUP_CONCAT(image_id) AS ids "
        "FROM image GROUP BY sha256 HAVING COUNT(*) > 1")]

    # 磁盘上有、数据库里没有的图（孤儿文件，提示用）
    known = set()
    for r in rows:
        if r["file_path"]:
            known.add(str((root / r["file_path"]).resolve()))
    orphan = []
    images_dir = root / "images"
    if images_dir.exists():
        for p in images_dir.rglob("*"):
            if p.is_file() and p.suffix.lower() in _EXT_TO_FMT and str(p.resolve()) not in known:
                orphan.append(str(p.relative_to(root)))

    error_count = sum(1 for x in issues if x["severity"] == "error")
    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "project_root": str(root),
        "checked": len(rows),
        "ok": len(rows) - len({x["image_id"] for x in issues if x["severity"] == "error"}),
        "error_count": error_count,
        "warning_count": sum(1 for x in issues if x["severity"] == "warning"),
        "by_code": _count_by(issues, "code"),
        "issues": issues,
        "duplicate_file_path_records": dup_path,
        "duplicate_sha_records": dup_sha,
        "orphan_files": orphan,
    }


def _count_by(issues, key):
    out = {}
    for x in issues:
        out[x[key]] = out.get(x[key], 0) + 1
    return out


def write_report(report: dict, path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    from src.image_database import get_connection

    with get_connection() as c:
        rep = validate_image_files(c)
    print(json.dumps({k: rep[k] for k in
                      ("checked", "ok", "error_count", "warning_count", "by_code",
                       "duplicate_file_path_records", "duplicate_sha_records")},
                     ensure_ascii=False, indent=2))
    if rep["issues"]:
        print("有问题的图片：")
        for it in rep["issues"]:
            print(" ", it)
    else:
        print("✅ 所有图片文件检查通过")
