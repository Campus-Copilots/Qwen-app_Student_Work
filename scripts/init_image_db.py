#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
创新点四 · 阶段四 · 第一步：初始化 SQLite 图片数据库

运行：
    python scripts/init_image_db.py
    python scripts/init_image_db.py --db data/tourism_images.db
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.image_database import init_database, get_connection, table_counts  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="初始化旅游图片 SQLite 数据库（幂等）")
    ap.add_argument("--db", default=None, help="数据库路径（默认 data/tourism_images.db）")
    args = ap.parse_args()

    print("=" * 64)
    print("创新点四 · 阶段四：初始化旅游图片数据库")
    print("=" * 64)

    info = init_database(args.db)
    print(f"数据库：{info['db_path']}")
    print(f"是否新建：{'是（之前不存在）' if info['created'] else '否（已有库，本次只补缺）'}")
    print(f"表（{len(info['tables'])}）：{', '.join(info['tables'])}")
    print(f"索引：{info['indexes']} 个  |  schema_version：{info['schema_version']}")

    conn = get_connection(args.db)
    try:
        counts = table_counts(conn)
        print("各表行数：", counts)
        if counts.get("image", 0) > 0:
            print("⚠️ 库里已有图片数据，请勿删除 data/tourism_images.db，重复运行不会覆盖。")
    finally:
        conn.close()

    print("\n✅ 初始化完成。下一步：python scripts/import_images.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
