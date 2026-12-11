# 🎓 Campus Copilot - 大学生 AI 私人助手

> **CE101 小组项目** | 基于通义千问 (Qwen) 大模型与多模态 RAG 的智能旅游与生活管家。

## 📖 项目简介 (Introduction)
针对大学生在出行规划、校园生活、知识获取中面临的信息碎片化问题，本项目打造了一款集 **AI 智能问答、私有文档解析、本地旅游知识库检索、3D 沉浸式导览** 于一体的全栈 AI 助手。

项目采用 **Gradio + FastAPI** 构建现代化前端，深度融合 **Qwen 视觉与文本大模型**，并自主搭建了 **ChromaDB 双路混合检索 (Hybrid Search) 系统**，旨在为大学生提供精准、实用、不产生“幻觉”的智能服务。

## ✨ 核心功能 (Key Features)

- **🧠 智能多模态对话**：支持流式打字机输出，不仅支持纯文本，还能识别用户上传的图片（如景点照片、截图），并给出基于视觉的理解分析。
- **📄 私有文档解析 (Doc-Parsing)**：支持一键上传 `.pdf` / `.docx` / `.txt`，系统自动提取文本内容并注入大模型上下文，实现“长文档秒级总结与问答”。
- **📚 双路 RAG 知识库**：内置本地 ChromaDB 向量库与 `jieba` 关键词兜底检索。汇集了西安 100+ 旅游景点、美食与校园 FAQ。采用 RRF 重排算法，有效消除大模型幻觉，并支持在回答中渲染实景配图。
- **🗺️ 沉浸式 3D 导览**：使用 Python `http.server` 独立托管 Three.js 制作的“西安 3D 游览指南”，主程序与 3D 页面通过本地 API 互联，可在 3D 场景中直接向 AI 提问。
- **💼 实用生活小工具**：侧边栏内置**实时天气**、**行程待办清单**（勾选即销毁）与**旅游记账本**（一键导出 CSV 账单）。
- **💾 本地多会话管理**：聊天记录自动以 JSON 格式持久化保存在本地，重启程序不丢失。支持新建对话、历史回溯与一键删除。
- **🛑 随时打断与容错**：内置全局状态锁，用户在 AI 生成途中可随时点击“停止生成”，节省 API Token。

## 🏗️ 系统架构 (Architecture)

```text
├── App/
│   ├── main.py                 # 🌟 Gradio 前端界面与核心路由
│   ├── llm_client.py           # 大模型 API 封装、多模态与防幻觉逻辑
│   ├── skills.py               # 天气等外部 API 工具
│   ├── knowledge/              # 本地 JSON 知识库 (FAQ/攻略)
│   ├── Chat_History/           # 持久化聊天记录 (JSON)
│   ├── xian-guide/             # 3D 独立前端静态文件
│   └── chroma_db/              # 本地向量数据库
├── src/
│   ├── vector_retriever.py     # 向量检索与多路召回逻辑
│   └── retriever.py            # 关键词分词兜底检索
├── build_vector_db.py          # 知识库一键建库脚本
├── 部署说明-Windows.md         # 环境配置与运行指南
└── requirements.txt            # 依赖清单
```

## 🛠️ 技术栈 (Tech Stack)
- 前端交互：Gradio 4/6, HTML/CSS/JS, Three.js (3D)

- 后端框架：Python 3.12, FastAPI, http.server

- 大模型能力：阿里云百炼 (DashScope) - Qwen-Flash, Qwen-VL-Max, Text-Embedding-v4

- 数据存储：ChromaDB (向量库), JSON (会话记录)

- 文本处理：jieba (中文分词), pypdf, python-docx

## ◉[📄 详细本地部署步骤请参阅：部署说明-Windows.md](部署说明-Windows.md)