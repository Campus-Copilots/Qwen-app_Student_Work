# -*- coding: utf-8 -*-
"""
创新点四 · 阶段四：旅游图片 SQLite 数据库 —— 连接 / 初始化

放置位置：<项目根>/src/image_database.py

职责：
  1. 统一数据库路径（默认 <项目根>/data/tourism_images.db，可用环境变量 TOURISM_IMAGE_DB 覆盖）
  2. 建表 / 索引 / 视图（幂等：CREATE ... IF NOT EXISTS，重复执行不会破坏已有数据）
  3. 每次连接自动开启 PRAGMA foreign_keys = ON

本模块不读写 knowledge/faq.json，也不碰 Chroma。
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Iterable, List, Optional, Union

# ---------------------------------------------------------------
# 路径
# ---------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "tourism_images.db"
SCHEMA_VERSION = "1.0"

# 允许的取值（和阶段三 taxonomy 一致，写进 CHECK 约束）
REVIEW_STATUS = ("待审核", "待核实", "审核通过", "审核不通过", "暂不可用")
ALLOW_USE = ("是", "否", "待定")
SOURCE_TYPE = ("官方来源", "授权开放平台", "其他可核实来源", "来源不明")
VECTOR_STATUS = ("none", "pending", "indexed", "failed", "stale")
FILE_FORMAT = ("jpg", "jpeg", "png", "webp", "avif")
PLACE_LEVEL = ("city", "district", "spot", "area")
RELATION_TYPE = ("直接配图", "补充佐证", "相关参考")


def get_db_path(db_path: Optional[Union[str, Path]] = None) -> Path:
    """解析数据库路径：显式参数 > 环境变量 TOURISM_IMAGE_DB > data/tourism_images.db。"""
    if db_path:
        return Path(db_path).expanduser().resolve()
    env = os.environ.get("TOURISM_IMAGE_DB")
    if env:
        return Path(env).expanduser().resolve()
    return DEFAULT_DB_PATH


# ---------------------------------------------------------------
# 建库 SQL
# ---------------------------------------------------------------
SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

-- 元信息：schema 版本
CREATE TABLE IF NOT EXISTS schema_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
INSERT OR IGNORE INTO schema_meta(key, value) VALUES ('schema_version', '1.0');

-- 知识类型字典表：多态关联的"类型约束"由它负责，以后加新知识类型只要 INSERT 一行
CREATE TABLE IF NOT EXISTS knowledge_type (
    record_type TEXT PRIMARY KEY,
    id_prefix   TEXT,
    description TEXT
);
INSERT OR IGNORE INTO knowledge_type(record_type, id_prefix, description) VALUES
    ('旅游问答', 'Q', '01 旅游问答'),
    ('旅游地点', 'L', '02 旅游地点'),
    ('地点关联', 'R', '03 地点关联'),
    ('交通信息', 'T', '04 交通信息'),
    ('消费信息', 'C', '05 消费信息');

-- 地点层级树：城市 → 区 → 景点 → 景点内部区域
CREATE TABLE IF NOT EXISTS place (
    place_id     TEXT PRIMARY KEY,
    parent_id    TEXT REFERENCES place(place_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    level        TEXT NOT NULL CHECK (level IN ('city','district','spot','area')),
    name         TEXT NOT NULL,
    aliases      TEXT,
    kb_record_id TEXT,
    created_at   TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at   TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_place_parent_name
    ON place(COALESCE(parent_id, ''), name);
CREATE INDEX IF NOT EXISTS idx_place_parent ON place(parent_id);
CREATE INDEX IF NOT EXISTS idx_place_kb ON place(kb_record_id);

-- 图片主表（字段是阶段三定稿；阶段二的 category/theme 已被 image_type/scene_type 等替代）
CREATE TABLE IF NOT EXISTS image (
    image_id          TEXT PRIMARY KEY,
    image_name        TEXT NOT NULL,
    scene_type        TEXT NOT NULL,
    image_type        TEXT NOT NULL,
    time_of_day       TEXT,
    season            TEXT,
    purpose           TEXT,
    description       TEXT,
    file_path         TEXT NOT NULL UNIQUE,
    file_format       TEXT NOT NULL DEFAULT 'jpg'
                      CHECK (file_format IN ('jpg','jpeg','png','webp','avif')),
    width             INTEGER CHECK (width IS NULL OR width > 0),
    height            INTEGER CHECK (height IS NULL OR height > 0),
    file_size_bytes   INTEGER CHECK (file_size_bytes IS NULL OR file_size_bytes >= 0),
    sha256            TEXT NOT NULL UNIQUE,
    duplicate_of      TEXT REFERENCES image(image_id) ON DELETE SET NULL,
    source_type       TEXT NOT NULL DEFAULT '来源不明'
                      CHECK (source_type IN ('官方来源','授权开放平台','其他可核实来源','来源不明')),
    source_platform   TEXT,
    source_url        TEXT,
    source_page_title TEXT,
    author_credit     TEXT,
    license_name      TEXT,
    license_url       TEXT,
    fetched_at        TEXT,
    review_status     TEXT NOT NULL DEFAULT '待审核'
                      CHECK (review_status IN ('待审核','待核实','审核通过','审核不通过','暂不可用')),
    review_method     TEXT,
    review_note       TEXT,
    reviewed_by       TEXT,
    reviewed_at       TEXT,
    allow_use         TEXT NOT NULL DEFAULT '待定'
                      CHECK (allow_use IN ('是','否','待定')),
    vector_id         TEXT,
    vector_model      TEXT,
    vector_status     TEXT NOT NULL DEFAULT 'none'
                      CHECK (vector_status IN ('none','pending','indexed','failed','stale')),
    vector_updated_at TEXT,
    created_at        TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_image_review   ON image(review_status);
CREATE INDEX IF NOT EXISTS idx_image_scene    ON image(scene_type);
CREATE INDEX IF NOT EXISTS idx_image_type     ON image(image_type);
CREATE INDEX IF NOT EXISTS idx_image_source   ON image(source_type);
CREATE INDEX IF NOT EXISTS idx_image_created  ON image(created_at);

-- 图片 ↔ 地点（多对多；每张图最多一个 is_primary=1）
CREATE TABLE IF NOT EXISTS image_place (
    image_id   TEXT NOT NULL REFERENCES image(image_id) ON DELETE CASCADE,
    place_id   TEXT NOT NULL REFERENCES place(place_id) ON DELETE CASCADE,
    is_primary INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0,1)),
    caption    TEXT,
    PRIMARY KEY (image_id, place_id)
);
CREATE INDEX IF NOT EXISTS idx_ip_place ON image_place(place_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_ip_primary ON image_place(image_id) WHERE is_primary = 1;

-- 图片 ↔ 知识记录（多对多、多态；record_type 由 knowledge_type 外键约束）
CREATE TABLE IF NOT EXISTS image_knowledge (
    image_id      TEXT NOT NULL REFERENCES image(image_id) ON DELETE CASCADE,
    record_type   TEXT NOT NULL REFERENCES knowledge_type(record_type) ON UPDATE CASCADE,
    record_id     TEXT NOT NULL,
    relation_type TEXT NOT NULL DEFAULT '直接配图'
                  CHECK (relation_type IN ('直接配图','补充佐证','相关参考')),
    created_at    TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    PRIMARY KEY (image_id, record_type, record_id)
);
CREATE INDEX IF NOT EXISTS idx_ik_record ON image_knowledge(record_type, record_id);

-- 图片 ↔ 标签
CREATE TABLE IF NOT EXISTS image_tag (
    image_id TEXT NOT NULL REFERENCES image(image_id) ON DELETE CASCADE,
    tag      TEXT NOT NULL,
    PRIMARY KEY (image_id, tag)
);
CREATE INDEX IF NOT EXISTS idx_tag_tag ON image_tag(tag);

-- 地点树展开视图（每个节点一行，带 city/district/spot/area 四个名字）
CREATE VIEW IF NOT EXISTS v_image_place_path AS
WITH RECURSIVE tree(place_id, city, district, spot, area) AS (
    SELECT place_id,
           CASE WHEN level='city'     THEN name END,
           CASE WHEN level='district' THEN name END,
           CASE WHEN level='spot'     THEN name END,
           CASE WHEN level='area'     THEN name END
    FROM place WHERE parent_id IS NULL
    UNION ALL
    SELECT p.place_id,
           COALESCE(t.city,     CASE WHEN p.level='city'     THEN p.name END),
           COALESCE(t.district, CASE WHEN p.level='district' THEN p.name END),
           COALESCE(t.spot,     CASE WHEN p.level='spot'     THEN p.name END),
           COALESCE(t.area,     CASE WHEN p.level='area'     THEN p.name END)
    FROM place p JOIN tree t ON p.parent_id = t.place_id
)
SELECT place_id, city, district, spot, area FROM tree;

-- 图片主表 + 主地点四级路径
CREATE VIEW IF NOT EXISTS v_image_full AS
SELECT i.*,
       p.city, p.district, p.spot AS spot_name, p.area
FROM image i
LEFT JOIN image_place ip ON ip.image_id = i.image_id AND ip.is_primary = 1
LEFT JOIN v_image_place_path p ON p.place_id = ip.place_id;

-- "允许进入正式检索"的唯一口径
CREATE VIEW IF NOT EXISTS v_image_eligible AS
SELECT * FROM image
WHERE review_status = '审核通过' AND allow_use = '是';
"""


# ---------------------------------------------------------------
# 连接 / 初始化
# ---------------------------------------------------------------
def get_connection(db_path: Optional[Union[str, Path]] = None) -> sqlite3.Connection:
    """打开连接：row_factory=Row，外键开，busy_timeout。

    注意：SQLite 的 PRAGMA foreign_keys 是"每连接"生效，所以每次连接都要设。
    """
    p = get_db_path(db_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def init_database(db_path: Optional[Union[str, Path]] = None) -> dict:
    """幂等建库：已有表/索引/数据不动；返回结果摘要。

    返回: {"db_path": str, "created": bool, "tables": [...], "indexes": n, "schema_version": "1.0"}
    """
    p = get_db_path(db_path)
    existed = p.exists() and p.stat().st_size > 0
    p.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(p))
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA_SQL)
        conn.commit()
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name")]
        indexes = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%'"
        ).fetchone()[0]
        ver = conn.execute(
            "SELECT value FROM schema_meta WHERE key='schema_version'"
        ).fetchone()
    finally:
        conn.close()

    return {
        "db_path": str(p),
        "created": not existed,
        "tables": tables,
        "indexes": int(indexes),
        "schema_version": ver[0] if ver else None,
    }


def table_counts(conn: sqlite3.Connection) -> dict:
    """各表行数（测试/报告用）。"""
    out = {}
    for t in ("image", "place", "image_place", "image_knowledge", "image_tag", "knowledge_type"):
        try:
            out[t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        except sqlite3.Error:
            out[t] = None
    return out


def row_to_dict(row: Optional[sqlite3.Row]) -> Optional[dict]:
    return dict(row) if row is not None else None


if __name__ == "__main__":
    info = init_database()
    print("数据库：", info["db_path"])
    print("表：", info["tables"])
    print("索引数：", info["indexes"], "schema:", info["schema_version"])
