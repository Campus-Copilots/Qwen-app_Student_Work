#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给一条中文旅游问题，打印图片检索结果。运行：python scripts/search_demo.py "兵马俑里面是什么样子的？" """
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.image_search import ImageSearchEngine

q = sys.argv[1] if len(sys.argv) > 1 else "兵马俑里面是什么样子的？"
eng = ImageSearchEngine(use_clip=True)
o = eng.search(q, top_k=3)
print("intent:", json.dumps(o["intent"], ensure_ascii=False)[:400])
print("meta:", o["meta"])
for r in o["results"]:
    print("-", r["image_id"], r["score"], r["spot_name"], r["scene_type"], r["image_path"], "|", r["explain"])
