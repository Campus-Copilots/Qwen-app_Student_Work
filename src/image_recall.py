# -*- coding: utf-8 -*-
"""
创新点四 · 阶段五：图片候选召回（纯 SQL，不依赖任何模型）

放置位置：<项目根>/src/image_recall.py

读的是第四阶段的 `v_image_full` 视图：
  image 表全部字段 + city / district / spot_name / area（四级地点路径）

对外：
  recall_images(conn, spots=..., areas=..., scene_types=..., time_of_day=...,
                image_types=..., tags=..., keywords=..., knowledge=...,
                mode="any", limit=200)   → list[dict]
  recall_for_intent(conn, intent, knowledge_records=None) → list[dict]
  load_all_images(conn)                 → list[dict]（带 tags / knowledge）
"""
from __future__ import annotations

import sqlite3
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


# ---------------------------------------------------------------
# 取数据
# ---------------------------------------------------------------
def _enrich(conn: sqlite3.Connection, rows: Sequence[sqlite3.Row]) -> List[dict]:
    """把 tags 和 knowledge_refs 补到每张图上。"""
    out = []
    for r in rows:
        d = dict(r)
        d["tags"] = [x[0] for x in conn.execute(
            "SELECT tag FROM image_tag WHERE image_id=? ORDER BY tag", (d["image_id"],))]
        d["knowledge_refs"] = [dict(x) for x in conn.execute(
            "SELECT record_type, record_id, relation_type FROM image_knowledge "
            "WHERE image_id=? ORDER BY record_type, record_id", (d["image_id"],))]
        out.append(d)
    return out


def load_all_images(conn: sqlite3.Connection) -> List[dict]:
    rows = conn.execute("SELECT * FROM v_image_full ORDER BY image_id").fetchall()
    return _enrich(conn, rows)


def _ids_from(conn: sqlite3.Connection, sql: str, params: Sequence) -> set:
    try:
        return {r[0] for r in conn.execute(sql, params)}
    except sqlite3.Error:
        return set()


def _any_eq(conn, column, values: Sequence[str]) -> set:
    values = [v for v in values if v]
    if not values:
        return set()
    ph = ",".join("?" * len(values))
    return _ids_from(conn, f"SELECT image_id FROM v_image_full WHERE {column} IN ({ph})", values)


def _any_like(conn, column, values: Sequence[str]) -> set:
    values = [v for v in values if v]
    out = set()
    for v in values:
        out |= _ids_from(conn,
                         f"SELECT image_id FROM v_image_full WHERE {column} LIKE ?", (f"%{v}%",))
    return out


# ---------------------------------------------------------------
# 召回
# ---------------------------------------------------------------
def recall_images(
    conn: sqlite3.Connection,
    *,
    spots: Optional[Sequence[str]] = None,
    areas: Optional[Sequence[str]] = None,
    scene_types: Optional[Sequence[str]] = None,
    time_of_day: Optional[str] = None,
    image_types: Optional[Sequence[str]] = None,
    tags: Optional[Sequence[str]] = None,
    keywords: Optional[Sequence[str]] = None,
    knowledge: Optional[Sequence[Tuple[str, str]]] = None,
    mode: str = "any",
    limit: int = 200,
) -> List[dict]:
    """
    mode='any'（默认）：任意一个条件命中就算候选（召回宽，交给 reranker 精排）
    mode='all'：所有给出的条件都要命中
    没给任何条件 → 返回全部（最多 limit）
    """
    sets: List[set] = []

    if spots:
        sets.append(_any_like(conn, "spot_name", spots))
    if areas:
        sets.append(_any_like(conn, "area", areas))
    if scene_types:
        sets.append(_any_eq(conn, "scene_type", scene_types))
    if time_of_day:
        sets.append(_any_eq(conn, "time_of_day", [time_of_day]))
    if image_types:
        sets.append(_any_eq(conn, "image_type", image_types))
    if tags:
        sets.append(_ids_from(conn,
                              "SELECT DISTINCT image_id FROM image_tag WHERE tag IN (%s)"
                              % ",".join("?" * len(tags)), tags))
    if keywords:
        out = set()
        for kw in keywords:
            out |= _ids_from(conn,
                             "SELECT image_id FROM v_image_full "
                             "WHERE description LIKE ? OR image_name LIKE ?",
                             (f"%{kw}%", f"%{kw}%"))
            # 标签也要参与关键词召回：不少图的描述/图名没写主题词，但标签里有
            out |= _ids_from(conn,
                             "SELECT image_id FROM image_tag WHERE tag LIKE ?",
                             (f"%{kw}%",))
        sets.append(out)
    if knowledge:
        out = set()
        for rt, rid in knowledge:
            out |= _ids_from(conn,
                             "SELECT image_id FROM image_knowledge "
                             "WHERE record_type=? AND record_id=?", (rt, rid))
        sets.append(out)

    sets = [s for s in sets if s is not None]
    if not sets:
        rows = conn.execute("SELECT * FROM v_image_full ORDER BY image_id LIMIT ?",
                            (limit,)).fetchall()
        return _enrich(conn, rows)

    if mode == "all":
        ids = set.intersection(*sets) if sets else set()
    else:
        ids = set().union(*sets)
    if not ids:
        return []

    ids = list(ids)[:limit]
    ph = ",".join("?" * len(ids))
    rows = conn.execute(
        f"SELECT * FROM v_image_full WHERE image_id IN ({ph}) ORDER BY image_id", ids).fetchall()
    return _enrich(conn, rows)


def recall_for_intent(conn: sqlite3.Connection, intent: dict,
                      knowledge_records: Optional[Sequence[Tuple[str, str]]] = None,
                      limit: int = 200) -> List[dict]:
    """按 intent 的结构化字段做宽召回（OR）。"""
    return recall_images(
        conn,
        spots=intent.get("spots") or None,
        areas=intent.get("areas") or None,
        scene_types=intent.get("scene_types") or None,
        time_of_day=intent.get("time_of_day") or None,
        keywords=intent.get("keywords") or None,
        knowledge=knowledge_records or None,
        mode="any",
        limit=limit,
    )


if __name__ == "__main__":
    from src.image_database import get_connection

    c = get_connection()
    allimgs = load_all_images(c)
    print("图片库条数：", len(allimgs))
    for x in allimgs:
        print(x["image_id"], x["spot_name"], x["scene_type"], x["time_of_day"],
              x["review_status"], x["tags"])
    print("\n按场景 '活动演出' 召回：",
          [x["image_id"] for x in recall_images(c, scene_types=["活动演出"])])
    print("按标签 '兵马俑' 召回：", [x["image_id"] for x in recall_images(c, tags=["兵马俑"])])
    print("按知识 (旅游问答, Q2) 召回：",
          [x["image_id"] for x in recall_images(c, knowledge=[("旅游问答", "Q2")])])
    print("多条件 OR(城墙 / 夜晚 / 喷泉)：",
          [x["image_id"] for x in recall_images(c, spots=["西安城墙"],
                                                scene_types=["活动演出"],
                                                keywords=["喷泉"])])
