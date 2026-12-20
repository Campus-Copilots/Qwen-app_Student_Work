#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""为 SQLite 里所有图片增量生成 CLIP 向量（data/image_vectors.npz + meta.json）。
只算新增 / sha256 变了 / 换模型的图；已存在的复用。
运行：python scripts/build_image_vectors.py [--force]
"""
import argparse, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.image_database import get_connection
from src.image_clip import ClipEmbedder, build_image_vectors

ap = argparse.ArgumentParser()
ap.add_argument("--force", action="store_true", help="忽略缓存全部重算")
a = ap.parse_args()
c = get_connection()
emb = ClipEmbedder()
r = build_image_vectors(c, emb, force=a.force)
print(r)
