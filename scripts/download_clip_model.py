#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""下载中文 CLIP 模型到 <项目根>/models/chinese-clip-vit-base-patch16
默认走 hf-mirror（HuggingFace 主站在本机网络不可达）。需 pip install huggingface_hub transformers。
运行：python scripts/download_clip_model.py
"""
import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "models" / "chinese-clip-vit-base-patch16"
MODEL.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")   # 可换回官方
os.environ.setdefault("HF_HOME", str(ROOT / ".hf_cache"))
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
from huggingface_hub import snapshot_download
print("下载 OFA-Sys/chinese-clip-vit-base-patch16 →", MODEL)
snapshot_download("OFA-Sys/chinese-clip-vit-base-patch16", local_dir=str(MODEL))
print("done:", MODEL)
