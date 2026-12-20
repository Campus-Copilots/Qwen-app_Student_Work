#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
创新点四 · 阶段四 · 批量导入图片元数据

运行：
    python scripts/import_images.py                       # 默认读 metadata/image_metadata_examples.csv
    python scripts/import_images.py metadata/image_metadata_examples.csv
    python scripts/import_images.py metadata/image_metadata_examples.json
    python scripts/import_images.py metadata/ --mode skip
    python scripts/import_images.py --dry-run            # 只校验不写库
    python scripts/import_images.py --mode update        # 明确更新已存在 image_id 的记录
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.image_importer import import_metadata  # noqa: E402
from src.image_database import get_db_path  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="把阶段三的图片元数据 CSV/JSON 导入 tourism_images.db")
    ap.add_argument("metadata", nargs="?", default=None,
                    help="CSV / JSON 文件或目录（默认 metadata/image_metadata_examples.csv）")
    ap.add_argument("--db", default=None, help="SQLite 路径（默认 data/tourism_images.db）")
    ap.add_argument("--mode", choices=["skip", "update"], default="skip",
                    help="已存在 image_id 时：skip（默认安全跳过）/ update（明确更新）")
    ap.add_argument("--report", default=None, help="报告路径（默认 reports/image_import_report.json）")
    ap.add_argument("--dry-run", action="store_true", help="只校验，不写库")
    args = ap.parse_args()

    source = args.metadata or str(ROOT / "metadata" / "image_metadata_examples.csv")
    report_path = args.report or str(ROOT / "reports" / "image_import_report.json")

    print("=" * 64)
    print("创新点四 · 阶段四：图片元数据批量导入")
    print("=" * 64)
    print("来源：", source)
    print("数据库：", get_db_path(args.db))

    rep = import_metadata(source, db_path=args.db, mode=args.mode,
                          project_root=ROOT, report_path=report_path, dry_run=args.dry_run)

    s = rep["summary"]
    print("\n—— 导入结果 ——")
    print(f"总记录：{s['total_rows']}  成功插入：{s['inserted']}  更新：{s['updated']}  "
          f"跳过：{s['skipped']}  失败：{s['failed']}  警告：{s['warnings']}")
    print("审核状态分布：", rep["review_status_counts"])
    print("可进正式检索（审核通过 + allow_use=是）：", rep["eligible_for_retrieval"], "张")
    print("未进检索的 image_id：", rep["unreviewed_not_in_retrieval"])
    print("库内图片总数：", rep["total_images_in_db"])
    print("报告：", report_path)

    if s["failed"]:
        print("\n失败明细：")
        for r in rep["results"]:
            if r["status"] == "failed":
                print(f"  {r['image_id']}: {r.get('errors')}")

    return 0 if s["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
