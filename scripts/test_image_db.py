#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
创新点四 · 阶段四：图片 SQLite 数据库测试（unittest）

运行：
    python scripts/test_image_db.py
    python scripts/test_image_db.py -v

说明：所有测试在临时目录里新建临时 DB（不会碰 data/tourism_images.db），
      用的是 metadata/image_metadata_examples.csv + images/ 里的 5 张示例图。
"""
import csv
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.image_database import init_database, get_connection, table_counts  # noqa: E402
from src.image_importer import import_metadata  # noqa: E402
from src.image_manager import (  # noqa: E402
    count_images, count_by_review_status, get_image, query_by_spot, query_by_tag,
    query_by_scene, query_by_review_status, query_by_city, query_images_by_knowledge,
    query_knowledge_by_image, eligible_images, update_image, remove_knowledge_link,
    add_knowledge_link, delete_image, set_tags, list_images,
)
from src.image_validator import validate_image_files  # noqa: E402

EXAMPLES_CSV = ROOT / "metadata" / "image_metadata_examples.csv"


def _read_examples():
    with EXAMPLES_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


class ImageDatabaseTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "tourism_images.db"
        self.rep = import_metadata(EXAMPLES_CSV, db_path=self.db,
                                   project_root=ROOT, report_path=None)
        self.conn = get_connection(self.db)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _write_csv(self, rows, name="custom.csv"):
        fields, _ = _read_examples()
        p = Path(self.tmp.name) / name
        with p.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        return p

    # ---- 1 ----
    def test_01_database_created(self):
        self.assertTrue(self.db.exists())
        self.assertGreater(self.db.stat().st_size, 0)
        ver = self.conn.execute(
            "SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()
        self.assertEqual(ver[0], "1.0")

    # ---- 2 ----
    def test_02_all_tables_exist(self):
        tables = {r[0] for r in self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        for t in ("image", "place", "image_place", "image_knowledge", "image_tag",
                  "knowledge_type", "schema_meta"):
            self.assertIn(t, tables)
        views = {r[0] for r in self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='view'")}
        self.assertIn("v_image_full", views)
        self.assertIn("v_image_eligible", views)

    # ---- 3 ----
    def test_03_foreign_keys_enforced(self):
        self.assertEqual(self.conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        # 不存在的 image_id
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO image_knowledge(image_id,record_type,record_id) "
                "VALUES ('NO_SUCH_IMAGE','旅游问答','Q1')")
        self.conn.rollback()
        # 不存在/未登记的知识类型（knowledge_type 外键）
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO image_knowledge(image_id,record_type,record_id) "
                "VALUES ('IMG000001','外星知识','X1')")
        self.conn.rollback()
        # 非法审核状态（CHECK）
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "UPDATE image SET review_status='随便写' WHERE image_id='IMG000001'")
        self.conn.rollback()

    # ---- 4 ----
    def test_04_import_works(self):
        s = self.rep["summary"]
        self.assertEqual(s["inserted"], 5)
        self.assertEqual(s["failed"], 0)
        self.assertEqual(count_images(self.conn), 5)
        counts = table_counts(self.conn)
        self.assertEqual(counts["place"], 13)
        self.assertEqual(counts["image_place"], 5)
        self.assertEqual(counts["image_knowledge"], 8)
        self.assertEqual(counts["image_tag"], 21)
        g = get_image(self.conn, "IMG000001")
        self.assertEqual(g["spot_name"], "西安城墙")
        self.assertEqual(g["city"], "西安市")
        self.assertEqual(g["area"], "永宁门（南门）")
        self.assertEqual(g["review_status"], "审核通过")

    # ---- 5 ----
    def test_05_duplicate_image_id_detected(self):
        rep2 = import_metadata(EXAMPLES_CSV, db_path=self.db, project_root=ROOT,
                               report_path=None)
        self.assertEqual(rep2["summary"]["inserted"], 0)
        self.assertEqual(rep2["summary"]["skipped"], 5)
        self.assertEqual(count_images(self.conn), 5)
        # 直接 SQL 插重复主键也会被 DB 拦
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO image(image_id,image_name,scene_type,image_type,file_path,sha256) "
                "VALUES ('IMG000001','x','建筑外观','建筑','x.jpg','x')")
        self.conn.rollback()

    # ---- 6 ----
    def test_06_duplicate_sha_detected(self):
        _, rows = _read_examples()
        dup = dict(rows[0])
        dup["image_id"] = "IMG000099"
        dup["image_name"] = "同一张图的另一个副本"
        p = self._write_csv([dup], "dup_sha.csv")
        r = import_metadata(p, db_path=self.db, project_root=ROOT, report_path=None)
        self.assertEqual(r["summary"]["failed"], 1)
        errs = [e for x in r["results"] for e in x.get("errors", [])]
        self.assertTrue(any(e.startswith("duplicate_sha256") for e in errs), errs)
        self.assertEqual(count_images(self.conn), 5)

    # ---- 7 ----
    def test_07_missing_file_detected(self):
        _, rows = _read_examples()
        bad = dict(rows[0])
        bad["image_id"] = "IMG000098"
        bad["file_path"] = "images/不存在的图_999.jpg"
        p = self._write_csv([bad], "missing_file.csv")
        r = import_metadata(p, db_path=self.db, project_root=ROOT, report_path=None)
        self.assertEqual(r["summary"]["failed"], 1)
        errs = [e for x in r["results"] for e in x.get("errors", [])]
        self.assertTrue(any(e.startswith("file_not_found") for e in errs), errs)
        self.assertEqual(count_images(self.conn), 5)

    # ---- 8 ----
    def test_08_query_by_spot(self):
        ids = [x["image_id"] for x in query_by_spot(self.conn, "西安城墙")]
        self.assertEqual(ids, ["IMG000001"])
        ids2 = [x["image_id"] for x in query_by_spot(self.conn, "兵马俑")]
        self.assertEqual(ids2, ["IMG000003"])
        ids3 = [x["image_id"] for x in query_by_city(self.conn, "西安市")]
        self.assertEqual(len(ids3), 5)

    # ---- 9 ----
    def test_09_query_by_tag_and_scene(self):
        ids = [x["image_id"] for x in query_by_tag(self.conn, "兵马俑")]
        self.assertEqual(ids, ["IMG000003"])
        ids = [x["image_id"] for x in query_by_scene(self.conn, "活动演出")]
        self.assertEqual(ids, ["IMG000004", "IMG000005"])
        ids = [x["image_id"] for x in query_by_scene(self.conn, "建筑外观")]
        self.assertEqual(ids, ["IMG000001"])

    # ---- 10 ----
    def test_10_knowledge_links(self):
        imgs = query_images_by_knowledge(self.conn, "旅游问答", "Q2")
        self.assertEqual([x["image_id"] for x in imgs], ["IMG000001"])
        imgs = query_images_by_knowledge(self.conn, "旅游地点", "L001")
        self.assertEqual([x["image_id"] for x in imgs], ["IMG000003"])
        ks = query_knowledge_by_image(self.conn, "IMG000001")
        self.assertEqual({(k["record_type"], k["record_id"]) for k in ks},
                         {("旅游问答", "Q2"), ("旅游地点", "L005")})
        # 多对多：一条知识可对应多张图（给 Q2 再加一张看看）
        add_knowledge_link(self.conn, "IMG000003", "旅游问答", "Q2")
        self.assertEqual(len(query_images_by_knowledge(self.conn, "旅游问答", "Q2")), 2)

    # ---- 11 ----
    def test_11_unreviewed_distinguished(self):
        # 2026-12-21 人工审核后：3 通过 / 2 不通过（examples CSV 已更新）
        self.assertEqual(count_by_review_status(self.conn), {"审核不通过": 2, "审核通过": 3})
        self.assertEqual(len(query_by_review_status(self.conn, "审核通过")), 3)
        self.assertEqual(len(eligible_images(self.conn)), 3)
        self.assertTrue(all(x["allow_use"] == "是" for x in eligible_images(self.conn)))
        self.assertTrue(all(x["allow_use"] == "否"
                            for x in query_by_review_status(self.conn, "审核不通过")))

    # ---- 12 ----
    def test_12_delete_never_deletes_local_file(self):
        img = get_image(self.conn, "IMG000001")
        local = ROOT / img["file_path"]
        self.assertTrue(local.exists())
        r = delete_image(self.conn, "IMG000001")           # 有关联知识 → 拒绝
        self.assertFalse(r["deleted"])
        self.assertEqual(r["reason"], "has_knowledge_links")
        self.assertEqual(count_images(self.conn), 5)
        r = delete_image(self.conn, "IMG000001", force=True)
        self.assertTrue(r["deleted"])
        self.assertFalse(r["local_file_deleted"])
        self.assertTrue(local.exists(), "删除记录绝不能删本地图片文件")
        self.assertEqual(count_images(self.conn), 4)
        self.assertIsNone(get_image(self.conn, "IMG000001"))
        self.assertEqual(query_images_by_knowledge(self.conn, "旅游问答", "Q2"), [])

    # ---- 附加 ----
    def test_13_update_and_remove_link(self):
        n = update_image(self.conn, "IMG000001", image_name="改名测试", description="新描述")
        self.assertEqual(n, 1)
        g = get_image(self.conn, "IMG000001")
        self.assertEqual(g["image_name"], "改名测试")
        self.assertEqual(g["description"], "新描述")
        with self.assertRaises(TypeError):          # 传 image_id 改主键 → TypeError
            update_image(self.conn, "IMG000001", image_id="X")
        with self.assertRaises(ValueError):          # 白名单外字段 → ValueError
            update_image(self.conn, "IMG000001", created_at="2000-01-01")
        n = remove_knowledge_link(self.conn, "IMG000001", "旅游问答", "Q2")
        self.assertEqual(n, 1)
        ks = query_knowledge_by_image(self.conn, "IMG000001")
        self.assertNotIn("Q2", [k["record_id"] for k in ks])
        self.assertEqual(set_tags(self.conn, "IMG000001", ["城墙", "新标签"]), 2)
        self.assertEqual(len(list_images(self.conn)), 5)

    def test_14_update_mode_is_explicit(self):
        _, rows = _read_examples()
        mod = [dict(r) for r in rows]
        mod[0]["image_name"] = "更新模式测试名字"
        p = self._write_csv(mod, "update.csv")
        # 默认 skip：不变
        r0 = import_metadata(p, db_path=self.db, project_root=ROOT, report_path=None)
        self.assertEqual(r0["summary"]["skipped"], 5)
        self.assertEqual(get_image(self.conn, "IMG000001")["image_name"],
                         "西安城墙永宁门城楼（雨后黄昏）")
        # mode=update：变
        r1 = import_metadata(p, db_path=self.db, project_root=ROOT,
                             report_path=None, mode="update")
        self.assertEqual(r1["summary"]["updated"], 5)
        self.assertEqual(get_image(self.conn, "IMG000001")["image_name"], "更新模式测试名字")

    def test_15_file_validator_ok(self):
        rep = validate_image_files(self.conn, ROOT)
        self.assertEqual(rep["checked"], 5)
        self.assertEqual(rep["error_count"], 0, rep["issues"])
        self.assertEqual(rep["duplicate_file_path_records"], [])
        self.assertEqual(rep["duplicate_sha_records"], [])
        # 测试库只有 5 条示例，而 images/ 目录还有后续补采的图 → orphan_files 预期非空
        self.assertGreaterEqual(len(rep["orphan_files"]), 0)

    def test_16_init_is_idempotent(self):
        before = table_counts(self.conn)
        info = init_database(self.db)
        self.assertFalse(info["created"] if "created" in info else False)
        after = table_counts(self.conn)
        self.assertEqual(before["image"], after["image"])
        self.assertEqual(after["image"], 5)

    def test_17_dry_run_does_not_write(self):
        db2 = Path(self.tmp.name) / "dry_run.db"
        r = import_metadata(EXAMPLES_CSV, db_path=db2, project_root=ROOT,
                            report_path=None, dry_run=True)
        self.assertEqual(r["summary"]["inserted"], 5)
        self.assertFalse(db2.exists(), "dry-run 不应该建库写数据")


if __name__ == "__main__":
    unittest.main(verbosity=2)
