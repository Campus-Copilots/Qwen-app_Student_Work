# -*- coding: utf-8 -*-
"""
创新点四 · 阶段四：图片元数据批量导入

放置位置：<项目根>/src/image_importer.py

读阶段三的 CSV / JSON（36 个字段），逐条校验，写入 tourism_images.db 的：
    image / image_place / place / image_tag / image_knowledge

设计要点
  * 单条失败不影响其它条（逐条校验 + SAVEPOINT 回滚该条）
  * 默认安全：image_id 已存在 → skipped；sha256 与别的图重复 → failed
  * 只有 --mode update 才允许覆盖已有 image_id 的记录
  * 图片文件必须真存在；宽高/大小/sha 会与磁盘文件核对
  * 知识关联只接受真实存在的编号（对着 knowledge/faq.json 验证）
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.image_database import (
    ALLOW_USE, FILE_FORMAT, REVIEW_STATUS, SCHEMA_SQL, SOURCE_TYPE,
    get_connection, get_db_path, init_database,
)

# ---------------------------------------------------------------
# 必填 / 可选
# ---------------------------------------------------------------
REQUIRED_FIELDS = [
    "image_id", "image_name", "city", "spot_name", "scene_type",
    "image_type", "file_path", "review_status", "allow_use", "created_at",
]

# image 表的可写字段（顺序固定，插入/更新都用它）
IMAGE_COLUMNS = [
    "image_id", "image_name", "scene_type", "image_type", "time_of_day", "season",
    "purpose", "description", "file_path", "file_format", "width", "height",
    "file_size_bytes", "sha256", "source_type", "source_platform", "source_url",
    "source_page_title", "author_credit", "license_name", "license_url", "fetched_at",
    "review_status", "review_method", "review_note", "reviewed_by", "reviewed_at",
    "allow_use", "created_at", "updated_at",
]

INT_FIELDS = ("width", "height", "file_size_bytes")

_EXT_FORMAT = {".jpg": "jpg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp", ".avif": "avif"}
_PIL_FORMAT = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "AVIF": "avif"}


# ---------------------------------------------------------------
# 基础小工具
# ---------------------------------------------------------------
def _txt(v: Any) -> str:
    if v is None:
        return ""
    return str(v).strip()


def _split_multi(v: Any) -> List[str]:
    """把 'a；b' / ['a','b'] 统一成去重后的 list。"""
    if v is None:
        return []
    if isinstance(v, (list, tuple, set)):
        items = [str(x).strip() for x in v]
    else:
        items = re.split(r"[；;\n]+", str(v))
    out, seen = [], set()
    for x in items:
        x = x.strip()
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _to_int(v: Any) -> Optional[int]:
    s = _txt(v)
    if not s:
        return None
    try:
        return int(float(s))
    except ValueError:
        return None


def parse_knowledge_refs(raw: Any) -> List[dict]:
    """'旅游问答:Q2；旅游地点:L005' 或 JSON 里的 list[dict] → [{record_type, record_id, relation_type}]"""
    out: List[dict] = []

    def add(rt: str, rid: str, rel: str = "直接配图"):
        rt, rid = _txt(rt), _txt(rid)
        if not rt or not rid:
            return
        rel = rel if rel in ("直接配图", "补充佐证", "相关参考") else "直接配图"
        out.append({"record_type": rt, "record_id": rid, "relation_type": rel})

    if raw is None:
        return out
    if isinstance(raw, list):
        for it in raw:
            if isinstance(it, dict):
                add(it.get("record_type"), it.get("record_id"), _txt(it.get("relation_type")) or "直接配图")
            else:
                out.extend(parse_knowledge_refs(it))
        return out

    s = str(raw).strip()
    if not s:
        return out
    for part in re.split(r"[；;\n]+", s):
        part = part.strip()
        if not part:
            continue
        bits = re.split(r"[:：]", part, maxsplit=2)
        if len(bits) >= 2:
            add(bits[0], bits[1], bits[2] if len(bits) > 2 else "直接配图")
    return out


# ---------------------------------------------------------------
# 词表 / 知识库索引
# ---------------------------------------------------------------
def load_taxonomy(project_root: Path) -> Dict[str, set]:
    """读 metadata/taxonomy.csv → {dimension: set(values)}；没有文件则返回空。"""
    p = Path(project_root) / "metadata" / "taxonomy.csv"
    dims: Dict[str, set] = {}
    if not p.exists():
        return dims
    with p.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            dim = _txt(row.get("dimension"))
            val = _txt(row.get("value"))
            if dim and val:
                dims.setdefault(dim, set()).add(val)
    return dims


def _record_type_of(x: dict) -> str:
    """按字段签名判断 faq.json 记录类型（与 build_vector_db.py 的 detect_record_type 同口径）。"""
    if "来源记录ID" in x:
        return "来源信息"
    if "交通记录ID" in x:
        return "交通信息"
    if "消费记录ID" in x:
        return "消费信息"
    if "地点A_ID" in x:
        return "地点关联"
    if "地点名称" in x:
        return "旅游地点"
    if "问题" in x:
        return "旅游问答"
    return "未知"


def build_kb_index(project_root: Path) -> dict:
    """读 knowledge/faq.json 的**真实编号**，用于校验 knowledge_refs。
    只读、不写回。返回 {"ids": {type:set}, "spot_to_lid": {name: id}}
    """
    p = Path(project_root) / "knowledge" / "faq.json"
    idx = {"ids": {}, "spot_to_lid": {}, "exists": False}
    if not p.exists():
        return idx
    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)
    idx["exists"] = True
    for x in data:
        t = _record_type_of(x)
        rid = ""
        if t == "旅游问答":
            rid = _txt(x.get("序号"))
        elif t == "旅游地点":
            rid = _txt(x.get("序号"))
            if rid:
                idx["spot_to_lid"][_txt(x.get("地点名称"))] = rid
        elif t == "地点关联":
            rid = _txt(x.get("序号"))
        elif t == "交通信息":
            rid = _txt(x.get("交通记录ID"))
        elif t == "消费信息":
            rid = _txt(x.get("消费记录ID"))
        if rid:
            idx["ids"].setdefault(t, set()).add(rid)
    return idx


# ---------------------------------------------------------------
# 读文件
# ---------------------------------------------------------------
def _iter_csv(path: Path) -> Iterable[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None or "image_id" not in reader.fieldnames:
            raise ValueError(f"{path.name}: CSV 表头里没有 image_id")
        for row in reader:
            yield dict(row)


def _iter_json(path: Path) -> Iterable[dict]:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get("records") or data.get("data") or [data]
    if not isinstance(data, list):
        raise ValueError(f"{path.name}: JSON 顶层必须是数组")
    for row in data:
        if isinstance(row, dict):
            yield row


def load_records(source: Path) -> List[Tuple[dict, str]]:
    """支持：单个 csv/json 文件；或目录（取 image_metadata*.csv/json，跳过 template）。"""
    src = Path(source)
    if src.is_dir():
        files = [p for p in sorted(src.iterdir())
                 if p.suffix.lower() in (".csv", ".json")
                 and p.name.startswith("image_metadata")
                 and "template" not in p.name.lower()]
    elif src.is_file():
        files = [src]
    else:
        raise FileNotFoundError(f"找不到元数据文件/目录：{src}")

    records: List[Tuple[dict, str]] = []
    for f in files:
        try:
            it = _iter_csv(f) if f.suffix.lower() == ".csv" else _iter_json(f)
            for row in it:
                records.append((row, f.name))
        except Exception as exc:
            print(f"⚠️ 读取失败 {f.name}: {exc}")
            records.append(({"__read_error__": str(exc)}, f.name))
    if not files:
        raise FileNotFoundError(f"{src} 下没有可读的 image_metadata*.csv / *.json")
    return records


# ---------------------------------------------------------------
# 单条校验
# ---------------------------------------------------------------
def _sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _probe_image(full: Path) -> Tuple[Optional[str], Optional[int], Optional[int], Optional[str]]:
    """返回 (format, w, h, error)。优先 Pillow。"""
    try:
        from PIL import Image  # Pillow 一般在项目 venv 里已有（Gradio 依赖）
    except Exception as exc:  # pragma: no cover
        return None, None, None, f"Pillow 不可用: {exc}"
    try:
        with Image.open(full) as im:
            fmt = (im.format or "").upper()
            w, h = im.size
            im.load()
        return _PIL_FORMAT.get(fmt, fmt.lower()), w, h, None
    except Exception as exc:
        return None, None, None, str(exc)


def validate_record(raw: dict, *, project_root: Path, kb: dict,
                    taxonomy: Dict[str, set]) -> Tuple[Optional[dict], List[str], List[str]]:
    """校验一条记录；返回 (规范化记录 | None, errors, warnings)。"""
    errors: List[str] = []
    warnings: List[str] = []

    if "__read_error__" in raw:
        return None, [f"read_error: {raw['__read_error__']}"], []

    rec: Dict[str, Any] = {k: _txt(raw.get(k)) for k in IMAGE_COLUMNS if k not in INT_FIELDS}
    # 地点四字段不在 image 表里（走 place / image_place），但校验和建 place 要用
    for k in ("city", "district", "spot_name", "area"):
        rec[k] = _txt(raw.get(k))
    for k in INT_FIELDS:
        rec[k] = _to_int(raw.get(k))

    # ---- 必填 ----
    for f in REQUIRED_FIELDS:
        if not _txt(rec.get(f)):
            errors.append(f"missing_required:{f}")
    if errors:
        return None, errors, warnings

    # ---- 枚举 ----
    if rec["review_status"] not in REVIEW_STATUS:
        errors.append(f"invalid_review_status:{rec['review_status']}")
    if rec["allow_use"] not in ALLOW_USE:
        errors.append(f"invalid_allow_use:{rec['allow_use']}")
    if rec["source_type"] not in SOURCE_TYPE:
        errors.append(f"invalid_source_type:{rec['source_type']}")
    if rec["file_format"] and rec["file_format"] not in FILE_FORMAT:
        errors.append(f"invalid_file_format:{rec['file_format']}")

    if taxonomy:
        for f in ("scene_type", "image_type"):
            allowed = taxonomy.get(f)
            if allowed and rec[f] not in allowed:
                errors.append(f"invalid_{f}:{rec[f]}")
        for f in ("time_of_day", "season"):
            allowed = taxonomy.get(f)
            if allowed and rec[f] and rec[f] not in allowed:
                errors.append(f"invalid_{f}:{rec[f]}")
        for p in _split_multi(raw.get("purpose")):
            allowed = taxonomy.get("purpose")
            if allowed and p not in allowed:
                errors.append(f"invalid_purpose:{p}")

    if errors:
        return None, errors, warnings

    # ---- 文件路径 + 文件事实 ----
    fp = rec["file_path"].replace("\\", "/")
    if fp.startswith("/") or re.match(r"^[A-Za-z]:/", fp) or ".." in fp.split("/"):
        errors.append(f"invalid_file_path:{rec['file_path']}")
        return None, errors, warnings
    rec["file_path"] = fp
    root = Path(project_root).resolve()
    full = (root / fp).resolve()
    try:
        full.relative_to(root)
    except ValueError:
        errors.append(f"file_outside_project:{fp}")
        return None, errors, warnings
    if not full.is_file():
        errors.append(f"file_not_found:{fp}")
        return None, errors, warnings
    size = full.stat().st_size
    if size <= 0:
        errors.append(f"empty_file:{fp}")
        return None, errors, warnings

    actual_sha = _sha256_of(full)
    if rec["sha256"]:
        if rec["sha256"].lower() != actual_sha:
            errors.append(f"sha256_mismatch:{fp}")
    else:
        rec["sha256"] = actual_sha
        warnings.append("sha256_filled_from_file")

    fmt, w, h, perr = _probe_image(full)
    if perr:
        errors.append(f"invalid_image:{fp}:{perr}")
        return None, errors, warnings
    if fmt and rec["file_format"] and rec["file_format"].lower() != fmt:
        errors.append(f"format_mismatch:{rec['file_format']}!=磁盘{fmt}")
    elif fmt and not rec["file_format"]:
        rec["file_format"] = fmt

    if w is not None and h is not None:
        if rec["width"] is not None and rec["width"] != w:
            warnings.append(f"width_mismatch:{rec['width']}->{w}")
        if rec["height"] is not None and rec["height"] != h:
            warnings.append(f"height_mismatch:{rec['height']}->{h}")
        rec["width"], rec["height"] = w, h
    if rec["file_size_bytes"] is not None and rec["file_size_bytes"] != size:
        warnings.append(f"size_mismatch:{rec['file_size_bytes']}->{size}")
    rec["file_size_bytes"] = size

    # ---- 多值字段 ----
    rec["purpose"] = "；".join(_split_multi(raw.get("purpose")))
    rec["tags"] = _split_multi(raw.get("tags"))
    rec["knowledge_refs"] = parse_knowledge_refs(raw.get("knowledge_refs"))

    # 知识编号对着真实 faq.json 检查（无效的丢掉 + warning，不盲目写进去）
    if kb.get("exists"):
        good_refs = []
        for ref in rec["knowledge_refs"]:
            ids = kb["ids"].get(ref["record_type"])
            if ids is None:
                warnings.append(f"unknown_knowledge_type:{ref['record_type']}")
            elif ref["record_id"] not in ids:
                warnings.append(f"knowledge_id_not_found:{ref['record_type']}:{ref['record_id']}")
            else:
                good_refs.append(ref)
        rec["knowledge_refs"] = good_refs
    else:
        warnings.append("knowledge_faq_not_found:未校验知识编号")

    if not rec["updated_at"]:
        rec["updated_at"] = rec["created_at"]
    return rec, errors, warnings


# ---------------------------------------------------------------
# 写库：地点 / 图片 / 标签 / 知识关联
# ---------------------------------------------------------------
def ensure_place(conn: sqlite3.Connection, name: str, level: str,
                 parent_id: Optional[str] = None,
                 kb_record_id: Optional[str] = None) -> str:
    """按 (parent_id, name) 查/建地点节点，返回 place_id。"""
    row = conn.execute(
        "SELECT place_id FROM place WHERE name=? AND IFNULL(parent_id,'')=IFNULL(?, '')",
        (name, parent_id)).fetchone()
    if row:
        if kb_record_id and not conn.execute(
                "SELECT kb_record_id FROM place WHERE place_id=?", (row[0],)).fetchone()[0]:
            conn.execute("UPDATE place SET kb_record_id=?, updated_at=datetime('now','localtime') "
                         "WHERE place_id=?", (kb_record_id, row[0]))
        return row[0]

    n = conn.execute(
        "SELECT COALESCE(MAX(CAST(SUBSTR(place_id,3) AS INTEGER)),0) FROM place "
        "WHERE place_id LIKE 'PL%'").fetchone()[0]
    pid = f"PL{int(n) + 1:06d}"
    conn.execute(
        "INSERT INTO place(place_id,parent_id,level,name,kb_record_id) VALUES (?,?,?,?,?)",
        (pid, parent_id, level, name, kb_record_id))
    return pid


def _insert_links(conn: sqlite3.Connection, rec: dict, place_leaf: str) -> None:
    conn.execute(
        "INSERT INTO image_place(image_id, place_id, is_primary, caption) VALUES (?,?,1,?)",
        (rec["image_id"], place_leaf, rec.get("area") or None))
    for tag in rec.get("tags") or []:
        conn.execute("INSERT OR IGNORE INTO image_tag(image_id,tag) VALUES (?,?)",
                     (rec["image_id"], tag))
    for ref in rec.get("knowledge_refs") or []:
        conn.execute(
            "INSERT OR IGNORE INTO image_knowledge(image_id,record_type,record_id,relation_type) "
            "VALUES (?,?,?,?)",
            (rec["image_id"], ref["record_type"], ref["record_id"],
             ref.get("relation_type", "直接配图")))


def _resolve_place_path(conn: sqlite3.Connection, rec: dict, kb: dict) -> str:
    """city → district → spot → area，返回最具体的那个 place_id。"""
    city_id = ensure_place(conn, rec["city"], "city", None)
    parent = city_id
    if rec.get("district"):
        parent = ensure_place(conn, rec["district"], "district", parent)
    lid = kb.get("spot_to_lid", {}).get(rec["spot_name"])
    spot_id = ensure_place(conn, rec["spot_name"], "spot", parent, kb_record_id=lid)
    leaf = spot_id
    if rec.get("area"):
        leaf = ensure_place(conn, rec["area"], "area", spot_id)
    return leaf


def insert_image_record(conn: sqlite3.Connection, rec: dict, kb: dict) -> None:
    cols = [c for c in IMAGE_COLUMNS if c != "updated_at"]
    vals = [rec.get(c) for c in cols] + [rec.get("updated_at") or rec.get("created_at")]
    conn.execute(
        f"INSERT INTO image({','.join(cols)}, updated_at) "
        f"VALUES ({','.join('?' * (len(cols) + 1))})", vals)
    leaf = _resolve_place_path(conn, rec, kb)
    _insert_links(conn, rec, leaf)


def update_image_record(conn: sqlite3.Connection, rec: dict, kb: dict) -> None:
    cols = [c for c in IMAGE_COLUMNS if c not in ("image_id", "created_at", "updated_at")]
    sets = ",".join(f"{c}=?" for c in cols) + ", updated_at=datetime('now','localtime')"
    conn.execute(f"UPDATE image SET {sets} WHERE image_id=?",
                 [rec.get(c) for c in cols] + [rec["image_id"]])
    conn.execute("DELETE FROM image_tag WHERE image_id=?", (rec["image_id"],))
    conn.execute("DELETE FROM image_knowledge WHERE image_id=?", (rec["image_id"],))
    conn.execute("DELETE FROM image_place WHERE image_id=?", (rec["image_id"],))
    leaf = _resolve_place_path(conn, rec, kb)
    _insert_links(conn, rec, leaf)


# ---------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------
def import_metadata(
    source: str | Path,
    *,
    db_path: Optional[str | Path] = None,
    mode: str = "skip",
    project_root: Optional[str | Path] = None,
    report_path: Optional[str | Path] = None,
    dry_run: bool = False,
) -> dict:
    """批量导入。mode='skip'（默认，安全）或 'update'（明确更新已有 image_id）。"""
    if mode not in ("skip", "update"):
        raise ValueError("mode 只能是 'skip' 或 'update'")
    root = Path(project_root).resolve() if project_root else Path(__file__).resolve().parents[1]

    if not dry_run:
        init_database(db_path)                 # 幂等
        conn = get_connection(db_path)
    elif get_db_path(db_path).exists() and get_db_path(db_path).stat().st_size > 0:
        conn = get_connection(db_path)         # 只读现状（不建表）
    else:
        # dry-run 且原库还不存在：在内存里跑一份空 schema，不落盘
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA_SQL)

    kb = build_kb_index(root)
    tax = load_taxonomy(root)

    try:
        records = load_records(Path(source))
        existing_ids = {r[0] for r in conn.execute("SELECT image_id FROM image")}
        existing_sha = {r[0]: r[1] for r in conn.execute("SELECT sha256, image_id FROM image")}

        results: List[dict] = []
        seen_ids: set = set()
        seen_sha: Dict[str, str] = {}
        counters = {"inserted": 0, "updated": 0, "skipped": 0, "failed": 0}
        by_review: Dict[str, int] = {}

        # ---- 先全部校验（不改库）----
        prepared: List[Tuple[dict, str, list]] = []
        for raw, srcfile in records:
            rec, errs, warns = validate_record(raw, project_root=root, kb=kb, taxonomy=tax)
            iid = _txt(raw.get("image_id")) or "(空)"

            if errs:
                counters["failed"] += 1
                results.append({"image_id": iid, "source_file": srcfile, "status": "failed",
                                "errors": errs, "warnings": warns})
                continue

            # 同批 image_id 重复
            if iid in seen_ids:
                counters["failed"] += 1
                results.append({"image_id": iid, "source_file": srcfile, "status": "failed",
                                "errors": ["duplicate_image_id_in_batch"], "warnings": warns})
                continue
            seen_ids.add(iid)

            # 同批 sha256 重复（不同 image_id）
            sha = rec["sha256"]
            if sha in seen_sha and seen_sha[sha] != iid:
                counters["failed"] += 1
                results.append({"image_id": iid, "source_file": srcfile, "status": "failed",
                                "errors": [f"duplicate_sha256_in_batch:{seen_sha[sha]}"],
                                "warnings": warns})
                continue
            seen_sha[sha] = iid

            # 库里已有 image_id → skip / update
            if iid in existing_ids and mode == "skip":
                counters["skipped"] += 1
                results.append({"image_id": iid, "source_file": srcfile, "status": "skipped",
                                "reason": "image_id_exists", "warnings": warns})
                continue

            # 库里已有同 sha 的另一张图 → 拒绝（数据冲突）
            other = existing_sha.get(sha)
            if other and other != iid:
                counters["failed"] += 1
                results.append({"image_id": iid, "source_file": srcfile, "status": "failed",
                                "errors": [f"duplicate_sha256:{other}"], "warnings": warns})
                continue

            prepared.append((rec, srcfile, warns))

        # ---- 事务写库（每条一个 SAVEPOINT）----
        if not dry_run and prepared:
            conn.execute("BEGIN IMMEDIATE")
            for rec, srcfile, warns in prepared:
                iid = rec["image_id"]
                was_existing = iid in existing_ids
                try:
                    conn.execute("SAVEPOINT one_row")
                    if was_existing:
                        update_image_record(conn, rec, kb)
                        status = "updated"
                    else:
                        insert_image_record(conn, rec, kb)
                        status = "inserted"
                    conn.execute("RELEASE one_row")
                    counters[status] += 1
                    results.append({"image_id": iid, "source_file": srcfile, "status": status,
                                    "warnings": warns})
                except Exception as exc:
                    conn.execute("ROLLBACK TO one_row")
                    conn.execute("RELEASE one_row")
                    counters["failed"] += 1
                    results.append({"image_id": iid, "source_file": srcfile, "status": "failed",
                                    "errors": [f"db_error:{type(exc).__name__}: {exc}"],
                                    "warnings": warns})
            conn.commit()
        elif dry_run:
            for rec, srcfile, warns in prepared:
                iid = rec["image_id"]
                status = "would_update" if iid in existing_ids else "would_insert"
                counters["inserted" if status == "would_insert" else "updated"] += 1
                results.append({"image_id": iid, "source_file": srcfile,
                                "status": status, "warnings": warns})

        # ---- 汇总（从 DB 重读，dry-run 用 prepared 的）----
        if dry_run:
            for rec, _, _ in prepared:
                by_review[rec["review_status"]] = by_review.get(rec["review_status"], 0) + 1
        else:
            by_review = {r[0]: r[1] for r in conn.execute(
                "SELECT review_status, COUNT(*) FROM image GROUP BY review_status")}

        total_images = conn.execute("SELECT COUNT(*) FROM image").fetchone()[0]
        eligible = conn.execute(
            "SELECT COUNT(*) FROM image WHERE review_status='审核通过' AND allow_use='是'"
        ).fetchone()[0]
        unreviewed_ids = [r[0] for r in conn.execute(
            "SELECT image_id FROM image WHERE review_status<>'审核通过' OR allow_use<>'是' "
            "ORDER BY image_id")]

        report = {
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "source": str(Path(source)),
            "db_path": str(get_db_path(db_path)),
            "mode": mode,
            "dry_run": dry_run,
            "summary": {
                "total_rows": len(records),
                "inserted": counters["inserted"],
                "updated": counters["updated"],
                "skipped": counters["skipped"],
                "failed": counters["failed"],
                "warnings": sum(len(r.get("warnings", [])) for r in results),
            },
            "review_status_counts": by_review,
            "unreviewed_not_in_retrieval": unreviewed_ids,
            "eligible_for_retrieval": eligible,
            "total_images_in_db": total_images,
            "results": results,
        }
        if report_path is not None:
            rp = Path(report_path)
            rp.parent.mkdir(parents=True, exist_ok=True)
            rp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return report
    finally:
        conn.close()


# ---------------------------------------------------------------
# 命令行入口： python -m src.image_importer metadata/image_metadata_examples.csv
# ---------------------------------------------------------------
if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="批量导入旅游图片元数据到 SQLite")
    ap.add_argument("source", help="CSV / JSON 文件，或包含 image_metadata*.csv 的目录")
    ap.add_argument("--db", default=None, help="SQLite 路径（默认 data/tourism_images.db）")
    ap.add_argument("--mode", choices=["skip", "update"], default="skip",
                    help="已存在 image_id 时的处理：skip(默认) / update")
    ap.add_argument("--report", default=None, help="报告输出路径")
    ap.add_argument("--dry-run", action="store_true", help="只校验，不写库")
    args = ap.parse_args()

    rep = import_metadata(args.source, db_path=args.db, mode=args.mode,
                          report_path=args.report, dry_run=args.dry_run)
    print(json.dumps(rep["summary"], ensure_ascii=False, indent=2))
    print("审核状态分布：", rep["review_status_counts"])
    print("可进检索：", rep["eligible_for_retrieval"], "张")
