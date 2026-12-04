# LLM Assistant for University Student with Qwen API

## 🚀 本地部署指南 (How to Run)

如果你想在本地运行此项目，请按照以下步骤操作：

### 1. 克隆仓库
```bash
git clone https://github.com/Campus-Copilots/Qwen-app_Student_Work.git
cd Qwen-app_Student_Work
```

### 2. 安装依赖
建议使用虚拟环境运行。在终端中执行：
```bash
pip install -r requirements.txt
```

### 3. 配置 API Key (重要！)
由于安全原因，本项目未包含真实 API Key。请在 App 目录下新建一个名为 .env 的文件，并填入你自己的阿里云百炼 API Key：
```.env文件
DASHSCOPE_API_KEY=sk-你的真实API_KEY
```

### 4. 启动程序
在终端中运行主程序：
```bash
python App/main.py
```
📦 第一步：克隆代码并安装依赖
 
打开终端，执行以下命令将代码拉取到本地，并安装所需依赖：
git clone https://github.com/Campus-Copilots/Qwen-app_Student_Work.git
cd Qwen-app_Student_Work

# 建议使用虚拟环境
python3.12 -m venv .venv
source .venv/bin/activate

# 一键安装依赖
pip install -r requirements.txt
 
🔑 第二步：配置 API 密钥
1. 在项目根目录下新建一个名为 .env 的文件（可复制 .env.example 并重命名）。
2. 在文件中填入你在阿里云百炼平台申请的 API Key：‌
DASHSCOPE_API_KEY=sk-你的真实密钥填在这里
 
🧠 第三步：构建本地向量知识库（绝对不能跳过！）
 
运行以下脚本，系统将读取 knowledge/faq.json 中的 100 条数据并生成向量库：
python build_vector_db.py
 
💡 成功标志：终端提示 🎉 全部完成！你的超大向量库当前共有 100 条数据！，并且根目录下生成了 chroma_db 文件夹。
(注：如果 JSON 数据有更新，请先删除旧的 chroma_db 文件夹，再重新运行此命令)
 
🏃 第四步：启动主程序
 
建库完成后，即可启动完整应用：
python App/main.py
 
(运行后，在浏览器打开终端提示的本地网址即可开始问答)
 
(附：如果想单独测试检索模块是否精准，可运行 python src/vector_retriever.py) 
# 安装依赖
pip install -r requirements.txt
