#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""安装完成后的自检：DB / 向量 / 一条查询 / 文件存在。退出码 0 = 全过。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

def main():
    from src.image_database import get_connection
    from src.image_search import ImageSearchEngine
    from src.image_clip import load_vectors
    c = get_connection()
    n = c.execute("select count(*) from image").fetchone()[0]
    elig = c.execute("select count(*) from v_image_eligible").fetchone()[0]
    nv, meta = load_vectors(ROOT)
    print(f"DB: image={n}, eligible={elig}, place={c.execute('select count(*) from place').fetchone()[0]}")
    print(f"vectors: {len(nv)} (model={meta.get('model')})")
    assert n == 108, f"expected 108 images, got {n}"
    assert elig == 106, f"expected 106 eligible, got {elig}"
    assert len(nv) >= 106
    eng = ImageSearchEngine(use_clip=True)
    try:
        out = eng.search("兵马俑里面是什么样子的？", top_k=3)
        print("needs_image:", out["intent"]["needs_image"], "spots:", out["intent"]["spots"],
              "scenes:", out["intent"]["scene_types"])
        print("results:", [r["image_id"] for r in out["results"]],
              "clip_used:", out["meta"].get("clip_used"),
              "clip_error:", out["meta"].get("clip_error"))
        assert out["results"], "no result for 兵马俑里面是什么样子的？"
        for r in out["results"]:
            assert Path(r["abs_path"]).is_file()
            assert r["review_status"] == "审核通过" and r["allow_use"] == "是"
        print("OK.")
    finally:
        eng.close()

if __name__ == "__main__":
    main()
