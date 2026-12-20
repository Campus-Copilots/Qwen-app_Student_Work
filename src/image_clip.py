# -*- coding: utf-8 -*-
"""
创新点四 · 阶段五：中文 CLIP 图文向量（OFA-Sys/chinese-clip-vit-base-patch16）

放置位置：<项目根>/src/image_clip.py

做四件事：
  1. 懒加载 Chinese-CLIP（transformers）——没装依赖/没下载模型只会在真正要算时抛 ClipUnavailable
  2. embed_images(paths) / embed_texts(texts) → L2 归一化的 float32 向量（512 维）
  3. 图片向量缓存到 data/image_vectors.npz + data/image_vectors_meta.json（独立文件，不碰 Chroma）
  4. build_image_vectors(conn, ...) 增量：只算新增/内容变了（sha256 变）的图

独立存储：绝对不写 campus_explore collection。
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL_NAME = os.environ.get("IMAGE_CLIP_MODEL", "OFA-Sys/chinese-clip-vit-base-patch16")
DEFAULT_MODEL_DIR = PROJECT_ROOT / "models" / "chinese-clip-vit-base-patch16"
DEFAULT_VECTOR_FILE = PROJECT_ROOT / "data" / "image_vectors.npz"
DEFAULT_META_FILE = PROJECT_ROOT / "data" / "image_vectors_meta.json"


class ClipUnavailable(RuntimeError):
    """torch / transformers / 模型文件 不可用。可以捕获后降级成纯文本规则检索。"""


class ClipEmbedder:
    def __init__(self, model_dir: Optional[str | Path] = None, model_name: Optional[str] = None,
                 device: Optional[str] = None):
        self.model_dir = Path(model_dir or DEFAULT_MODEL_DIR)
        self.model_name = model_name or DEFAULT_MODEL_NAME
        self._device_arg = device
        self._model = None
        self._processor = None
        self._torch = None
        self._device = None

    # ---- 元信息 ----
    @property
    def model_id(self) -> str:
        return self.model_name

    @property
    def device(self) -> str:
        return str(self._device) if self._device is not None else (self._device_arg or "unloaded")

    # ---- 加载 ----
    def _ensure_loaded(self):
        if self._model is not None:
            return
        try:
            import torch
            from transformers import ChineseCLIPModel, ChineseCLIPProcessor
        except Exception as exc:  # pragma: no cover
            raise ClipUnavailable(
                "缺依赖：pip install torch torchvision transformers pillow numpy "
                f"（{type(exc).__name__}: {exc}）") from exc

        source = str(self.model_dir) if (self.model_dir / "config.json").exists() else self.model_name
        if source == str(self.model_dir) and not self.model_dir.exists():
            raise ClipUnavailable(
                f"本地模型目录不存在：{self.model_dir}。"
                "可运行 python scripts/download_clip_model.py 下载（会用 HF_ENDPOINT 镜像）。")
        try:
            self._processor = ChineseCLIPProcessor.from_pretrained(source)
            self._model = ChineseCLIPModel.from_pretrained(source)
        except Exception as exc:  # pragma: no cover
            raise ClipUnavailable(f"加载 Chinese-CLIP 失败（source={source}）：{exc}") from exc

        if self._device_arg:
            dev = torch.device(self._device_arg)
        else:
            dev = torch.device("mps") if (getattr(torch.backends, "mps", None)
                                          and torch.backends.mps.is_available()) else torch.device("cpu")
        self._model.to(dev).eval()
        self._device = dev
        self._torch = torch

    # ---- 向量 ----
    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        self._ensure_loaded()
        torch = self._torch
        texts = [str(t) for t in texts]
        inputs = self._processor.tokenizer(texts, return_tensors="pt", padding=True,
                                           truncation=True, max_length=77)
        inputs = {k: v.to(self._device) for k, v in inputs.items()}
        with torch.inference_mode():
            out = self._model.get_text_features(**inputs)
        # transformers 5.x 返回 BaseModelOutputWithPooling；取投影后的 pooler_output
        feats = out.pooler_output if hasattr(out, "pooler_output") else out
        feats = feats / feats.norm(dim=-1, keepdim=True).clamp_min(1e-9)
        return feats.detach().cpu().numpy().astype("float32")

    def embed_images(self, paths: Sequence[str | Path], batch_size: int = 8) -> np.ndarray:
        self._ensure_loaded()
        torch = self._torch
        from PIL import Image

        outs = []
        for i in range(0, len(paths), batch_size):
            imgs = []
            for p in paths[i:i + batch_size]:
                with Image.open(p) as im:
                    imgs.append(im.convert("RGB").copy())
            inputs = self._processor(images=imgs, return_tensors="pt")
            inputs = {k: (v.to(self._device) if hasattr(v, "to") else v)
                      for k, v in inputs.items() if isinstance(v, torch.Tensor)}
            with torch.inference_mode():
                out = self._model.get_image_features(**inputs)
            feats = out.pooler_output if hasattr(out, "pooler_output") else out
            feats = feats / feats.norm(dim=-1, keepdim=True).clamp_min(1e-9)
            outs.append(feats.detach().cpu().numpy().astype("float32"))
        if not outs:
            return np.zeros((0, 512), dtype="float32")
        return np.vstack(outs)


# ---------------------------------------------------------------
# 独立向量文件存储（npz + meta json）
# ---------------------------------------------------------------
def _vector_paths(project_root: Optional[str | Path] = None) -> Tuple[Path, Path]:
    root = Path(project_root or PROJECT_ROOT)
    return root / "data" / "image_vectors.npz", root / "data" / "image_vectors_meta.json"


def load_vectors(project_root: Optional[str | Path] = None
                 ) -> Tuple[Dict[str, np.ndarray], dict]:
    npz, meta_path = _vector_paths(project_root)
    if not npz.exists():
        return {}, {}
    try:
        data = np.load(npz, allow_pickle=False)
        ids = [str(x) for x in data["ids"].tolist()]
        vecs = data["vectors"].astype("float32")
    except Exception:
        return {}, {}
    meta = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    return {i: vecs[k] for k, i in enumerate(ids)}, meta


def save_vectors(vectors: Dict[str, np.ndarray], meta: dict,
                 project_root: Optional[str | Path] = None) -> None:
    npz, meta_path = _vector_paths(project_root)
    npz.parent.mkdir(parents=True, exist_ok=True)
    ids = sorted(vectors)
    arr = (np.stack([vectors[i] for i in ids]).astype("float32")
           if ids else np.zeros((0, 512), dtype="float32"))
    tmp = npz.with_suffix(".tmp.npz")
    np.savez(tmp, ids=np.array(ids), vectors=arr)
    os.replace(tmp, npz)
    tmp_meta = meta_path.with_suffix(".tmp.json")
    tmp_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_meta, meta_path)


def build_image_vectors(conn, embedder: Optional[ClipEmbedder] = None, *,
                        project_root: Optional[str | Path] = None,
                        force: bool = False, batch_size: int = 8,
                        verbose: bool = True) -> dict:
    """增量计算全部图片向量：只处理 新增 / sha256 变了 / 模型换了 的图。

    返回 {"total","computed","reused","model","dim","vector_file"}。
    """
    root = Path(project_root or PROJECT_ROOT)
    embedder = embedder or ClipEmbedder()
    rows = conn.execute(
        "SELECT image_id,file_path,sha256 FROM image ORDER BY image_id").fetchall()
    existing, meta = load_vectors(root)

    model_changed = meta.get("model") != embedder.model_id
    if force or model_changed:
        existing = {}
        meta = {}
    items_meta = meta.get("items") or {}

    todo = []
    for r in rows:
        i = r["image_id"]
        m = items_meta.get(i) or {}
        if i not in existing or m.get("sha256") != r["sha256"]:
            todo.append(r)

    t0 = time.time()
    if todo:
        paths = []
        for r in todo:
            p = root / r["file_path"]
            if not p.exists():
                raise FileNotFoundError(f"{r['image_id']} 的图片文件不存在：{p}")
            paths.append(p)
        vecs = embedder.embed_images(paths, batch_size=batch_size)
        for r, v in zip(todo, vecs):
            existing[r["image_id"]] = v
            items_meta[r["image_id"]] = {"sha256": r["sha256"],
                                         "generated_at": time.strftime("%Y-%m-%d %H:%M:%S")}
        # 删掉 DB 里已经没有的图
        live = {r["image_id"] for r in rows}
        existing = {k: v for k, v in existing.items() if k in live}
        items_meta = {k: v for k, v in items_meta.items() if k in live}

    if meta.get("model") != embedder.model_id:
        meta = {}
    meta.update({
        "model": embedder.model_id,
        "model_path": str(embedder.model_dir),
        "dim": int(next(iter(existing.values())).shape[0]) if existing else 512,
        "count": len(existing),
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "items": items_meta,
    })
    save_vectors(existing, meta, root)

    if verbose:
        print(f"[CLIP] 图片向量：总 {len(rows)}，新算 {len(todo)}，复用 {len(rows) - len(todo)}，"
              f"耗时 {time.time() - t0:.1f}s，模型 {embedder.model_id}")
    return {"total": len(rows), "computed": len(todo), "reused": len(rows) - len(todo),
            "model": embedder.model_id, "dim": meta.get("dim"),
            "vector_file": str(_vector_paths(root)[0])}


if __name__ == "__main__":
    from src.image_database import get_connection

    c = get_connection()
    try:
        emb = ClipEmbedder()
        print("device:", emb.device)
        r = build_image_vectors(c, emb)
        print(r)
        v, _ = load_vectors()
        print("vectors:", len(v))
    except ClipUnavailable as exc:
        print("CLIP 不可用：", exc)
