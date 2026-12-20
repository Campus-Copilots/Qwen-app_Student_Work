#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
创新点四 · 阶段四 · 检查数据库里图片的本地文件是否健康

运行：
    python scripts/check_image_files.py
    python scripts/check_image_files.py --db data/tourism_images.db
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.image_database import get_connection  # noqa: E402
from src.image_validator import validate_image_files, write_report  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="检查图片文件是否存在/可读/格式/宽高/sha 一致")
    ap.add_argument("--db", default=None)
    ap.add_argument("--report", default=str(ROOT / "reports" / "image_file_check_report.json"))
    args = ap.parse_args()

    conn = get_connection(args.db)
    try:
        rep = validate_image_files(conn, ROOT)
    finally:
        conn.close()

    write_report(rep, args.report)

    print("=" * 64)
    print("创新点四 · 阶段四：图片文件检查")
    print("=" * 64)
    print(f"检查 {rep['checked']} 张，通过 {rep['ok']} 张；"
          f"错误 {rep['error_count']}，警告 {rep['warning_count']}")
    print("问题类型：", rep["by_code"])
    print("重复 file_path 记录：", rep["duplicate_file_path_records"])
    print("重复 sha256 记录：", rep["duplicate_sha_records"])
    print("孤儿文件（磁盘有、库里没有）：", rep["orphan_files"])
    print("报告：", args.report)

    for it in rep["issues"]:
        print(f"  [{it['severity']}] {it['image_id']} {it['code']}: {it['detail']}")

    return 0 if rep["error_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
