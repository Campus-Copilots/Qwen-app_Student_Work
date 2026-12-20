# -*- coding: utf-8 -*-
"""
兼容入口（旧占位文件名 image_retriever.py）→ 真正的实现都在 src/image_search.py。
用户之前建过这个空文件；现在把它变成 alias，import 名字不用改。
"""
from src.image_search import (  # noqa: F401
    ImageSearchEngine, search_images, knowledge_records_from_results,
    to_public_result,
)

__all__ = ["ImageSearchEngine", "search_images", "knowledge_records_from_results",
           "to_public_result"]
