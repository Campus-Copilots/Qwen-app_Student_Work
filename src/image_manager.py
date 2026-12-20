# -*- coding: utf-8 -*-
"""
创新点四 · 阶段四：图片数据库查询与管理

放置位置：<项目根>/src/image_manager.py

提供：
  get_image / count_images
  query_by_spot / query_by_tag / query_by_scene / query_by_review_status
  query_images_by_knowledge / query_knowledge_by_image
  update_image / add_knowledge_link / remove_knowledge_link
  delete_image（默认拒绝删有知识关联的图；永不删本地文件）

注意：所有函数第一个参数是 sqlite3.Connection（用 src.image_database.get_connection() 拿）。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

# 允许 update_image 改的字段（白名单；不允许改 image_id / created_at）
UPDATABLE_FIELDS = {
    "image_name", "scene_type", "image_type", "time_of_day", "season", "purpose",
    "description", "file_path", "file_format", "width", "height", "file_size_bytes",
    "sha256", "duplicate_of", "source_type", "source_platform", "source_url",
    "source_page_title", "author_credit", "license_name", "license_url", "fetched_at",
    "review_status", "review_method", "review_note", "reviewed_by", "reviewed_at",
    "allow_use", "vector_id", "vector_model", "vector_status", "vector_updated_at",
}


def _dicts(rows) -> List[dict]:
    return [dict(r) for r in rows]


# ---------------------------------------------------------------
# 查
# ---------------------------------------------------------------
def count_images(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM image").fetchone()[0]


def get_image(conn: sqlite3.Connection, image_id: str, *,
              with_tags: bool = True, with_knowledge: bool = True) -> Optional[dict]:
    """按图片 ID 取一条（带主地点四级路径 + tags + knowledge）。"""
    row = conn.execute("SELECT * FROM v_image_full WHERE image_id=?", (image_id,)).fetchone()
    if row is None:
        return None
    d = dict(row)
    if with_tags:
        d["tags"] = [r[0] for r in conn.execute(
            "SELECT tag FROM image_tag WHERE image_id=? ORDER BY tag", (image_id,))]
    if with_knowledge:
        d["knowledge"] = query_knowledge_by_image(conn, image_id)
    return d


def query_by_spot(conn: sqlite3.Connection, spot_name: str,
                  limit: int = 500) -> List[dict]:
    """按景点名称查图（匹配 spot 层，且包含它下面所有 area 的图）。"""
    sql = """
    WITH RECURSIVE subtree(place_id) AS (
        SELECT place_id FROM place
         WHERE level='spot' AND (name = ? OR name LIKE ?)
        UNION
        SELECT p.place_id FROM place p JOIN subtree s ON p.parent_id = s.place_id
    )
    SELECT DISTINCT i.* FROM image i
      JOIN image_place ip ON ip.image_id = i.image_id
      JOIN subtree s ON s.place_id = ip.place_id
     ORDER BY i.image_id LIMIT ?
    """
    return _dicts(conn.execute(sql, (spot_name, f"%{spot_name}%", limit)))


def query_by_tag(conn: sqlite3.Connection, tag: str, limit: int = 500) -> List[dict]:
    return _dicts(conn.execute(
        """SELECT i.* FROM image i JOIN image_tag t ON t.image_id=i.image_id
           WHERE t.tag=? ORDER BY i.image_id LIMIT ?""", (tag, limit)))


def query_by_scene(conn: sqlite3.Connection, scene_type: str, limit: int = 500) -> List[dict]:
    return _dicts(conn.execute(
        "SELECT * FROM image WHERE scene_type=? ORDER BY image_id LIMIT ?",
        (scene_type, limit)))


def query_by_review_status(conn: sqlite3.Connection, review_status: str,
                           limit: int = 500) -> List[dict]:
    return _dicts(conn.execute(
        "SELECT * FROM image WHERE review_status=? ORDER BY image_id LIMIT ?",
        (review_status, limit)))


def query_by_allow_use(conn: sqlite3.Connection, allow_use: str,
                       limit: int = 500) -> List[dict]:
    return _dicts(conn.execute(
        "SELECT * FROM image WHERE allow_use=? ORDER BY image_id LIMIT ?",
        (allow_use, limit)))


def query_images_by_knowledge(conn: sqlite3.Connection, record_type: str,
                              record_id: str, limit: int = 500) -> List[dict]:
    """某条知识关联的所有图片。"""
    return _dicts(conn.execute(
        """SELECT i.* FROM image i
           JOIN image_knowledge k ON k.image_id=i.image_id
           WHERE k.record_type=? AND k.record_id=? ORDER BY i.image_id LIMIT ?""",
        (record_type, record_id, limit)))


def query_knowledge_by_image(conn: sqlite3.Connection, image_id: str) -> List[dict]:
    """某张图片关联的所有知识（record_type / record_id / relation_type）。"""
    return _dicts(conn.execute(
        "SELECT record_type, record_id, relation_type FROM image_knowledge "
        "WHERE image_id=? ORDER BY record_type, record_id", (image_id,)))


def query_by_city(conn: sqlite3.Connection, city: str, limit: int = 500) -> List[dict]:
    return _dicts(conn.execute(
        """SELECT DISTINCT i.* FROM image i
           JOIN image_place ip ON ip.image_id=i.image_id
           JOIN v_image_place_path p ON p.place_id=ip.place_id
           WHERE p.city=? ORDER BY i.image_id LIMIT ?""", (city, limit)))


def eligible_images(conn: sqlite3.Connection, limit: int = 500) -> List[dict]:
    """唯一可以进正式检索的口径：审核通过 且 allow_use='是'。"""
    return _dicts(conn.execute("SELECT * FROM v_image_eligible ORDER BY image_id LIMIT ?",
                               (limit,)))


def count_by_review_status(conn: sqlite3.Connection) -> Dict[str, int]:
    return {r[0]: r[1] for r in conn.execute(
        "SELECT review_status, COUNT(*) FROM image GROUP BY review_status")}


def list_images(conn: sqlite3.Connection, limit: int = 100, offset: int = 0) -> List[dict]:
    return _dicts(conn.execute(
        "SELECT image_id,image_name,scene_type,image_type,review_status,allow_use,file_path "
        "FROM image ORDER BY image_id LIMIT ? OFFSET ?", (limit, offset)))


# ---------------------------------------------------------------
# 改
# ---------------------------------------------------------------
def update_image(conn: sqlite3.Connection, image_id: str, **fields) -> int:
    """改 metadata。返回受影响行数（0 = 图片不存在）。"""
    bad = [k for k in fields if k not in UPDATABLE_FIELDS]
    if bad:
        raise ValueError(f"不允许改的字段：{bad}")
    if not fields:
        return 0
    sets = ", ".join(f"{k}=?" for k in fields)
    cur = conn.execute(
        f"UPDATE image SET {sets}, updated_at=datetime('now','localtime') WHERE image_id=?",
        list(fields.values()) + [image_id])
    conn.commit()
    return cur.rowcount


def set_tags(conn: sqlite3.Connection, image_id: str, tags: List[str]) -> int:
    conn.execute("DELETE FROM image_tag WHERE image_id=?", (image_id,))
    for t in dict.fromkeys([x.strip() for x in tags if x and x.strip()]):
        conn.execute("INSERT INTO image_tag(image_id,tag) VALUES (?,?)", (image_id, t))
    conn.execute("UPDATE image SET updated_at=datetime('now','localtime') WHERE image_id=?",
                 (image_id,))
    conn.commit()
    return conn.execute("SELECT COUNT(*) FROM image_tag WHERE image_id=?",
                        (image_id,)).fetchone()[0]


def add_knowledge_link(conn: sqlite3.Connection, image_id: str, record_type: str,
                       record_id: str, relation_type: str = "直接配图") -> bool:
    """加一条图片↔知识关联；已存在返回 False。"""
    cur = conn.execute(
        "INSERT OR IGNORE INTO image_knowledge(image_id,record_type,record_id,relation_type) "
        "VALUES (?,?,?,?)", (image_id, record_type, record_id, relation_type))
    conn.commit()
    return cur.rowcount > 0


def remove_knowledge_link(conn: sqlite3.Connection, image_id: str,
                          record_type: Optional[str] = None,
                          record_id: Optional[str] = None) -> int:
    """删图片↔知识关联（可按类型/编号再限定）；返回删掉的行数。"""
    sql = "DELETE FROM image_knowledge WHERE image_id=?"
    args: list = [image_id]
    if record_type:
        sql += " AND record_type=?"
        args.append(record_type)
    if record_id:
        sql += " AND record_id=?"
        args.append(record_id)
    cur = conn.execute(sql, args)
    conn.commit()
    return cur.rowcount


# ---------------------------------------------------------------
# 删
# ---------------------------------------------------------------
def delete_image(conn: sqlite3.Connection, image_id: str, *, force: bool = False) -> dict:
    """
    删一条图片记录。

    - 默认：如果它还关联着知识（image_knowledge 有行）→ 拒绝删除，返回 deleted=False
      （避免把仍被问答使用的图误删）。要删得先 remove_knowledge_link，或 force=True。
    - 删除只删数据库（image + 级联 image_tag/image_place/image_knowledge），
      **绝不会删本地图片文件**。
    """
    row = conn.execute("SELECT image_id,file_path FROM image WHERE image_id=?",
                       (image_id,)).fetchone()
    if row is None:
        return {"deleted": False, "reason": "not_found"}

    links = conn.execute("SELECT COUNT(*) FROM image_knowledge WHERE image_id=?",
                         (image_id,)).fetchone()[0]
    if links and not force:
        return {"deleted": False, "reason": "has_knowledge_links", "knowledge_links": links,
                "hint": "先 remove_knowledge_link(...)，或 delete_image(..., force=True)"}

    conn.execute("DELETE FROM image WHERE image_id=?", (image_id,))
    conn.commit()
    return {"deleted": True, "image_id": image_id, "file_path": row["file_path"],
            "local_file_deleted": False}


if __name__ == "__main__":
    # 快速看一眼：python -m src.image_manager
    from src.image_database import get_connection

    with get_connection() as c:
        print("图片总数：", count_images(c))
        print("按审核状态：", count_by_review_status(c))
        print("西安城墙：", [x["image_id"] for x in query_by_spot(c, "西安城墙")])
