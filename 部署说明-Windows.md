# 大学生 AI 助手 · Windows 本地运行保姆级说明

> 本项目是基于千问（Qwen）API + RAG 知识库的旅游问答助手，界面用 Gradio。
> 下面每一步都按顺序做，命令直接复制到终端即可。**所有命令都在项目根目录（能看到 App、src、knowledge、requirements.txt 这一层）执行。**

---

## 第 0 步：先确认电脑装了 Python

1. 按 `Win + R`，输入 `cmd` 回车，打开黑窗口。
2. 输入下面命令，回车：
   ```
   python --version
   ```
   - 如果显示 `Python 3.10.x` ~ `Python 3.12.x`，版本合适，直接跳到第 1 步。
   - 如果提示“不是内部或外部命令”，或版本低于 3.10：先去官网装 Python：https://www.python.org/downloads/
     - **安装第一屏务必勾选 `Add Python to PATH`**，再点 Install Now。
     - 装完关掉黑窗口，重新打开一个再查版本。

> Git 不需要装——你电脑上已经有这份代码了。如果以后要从 GitHub 拉最新代码，再装 Git 即可。

## 第 1 步：打开项目所在的终端

1. 在文件资源管理器里打开项目文件夹（里面能看到 `App` 文件夹、`requirements.txt`）。
2. 点一下最上方的地址栏，清空后输入 `cmd`，回车。
   - 这时黑窗口里的路径就是项目根目录，后面所有命令都在这里跑。

## 第 2 步：创建并进入虚拟环境（推荐，避免依赖乱掉）

依次执行：
```
python -m venv .venv
.venv\Scripts\activate
```

执行成功后，命令行最前面会出现 `(.venv)` 字样。

> 如果第 2 条在 PowerShell 里报错“无法加载脚本，因为在此系统上禁止运行脚本”：
> 改用 CMD（按第 1 步用地址栏开 cmd），或在 PowerShell 里执行一次：
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`，输入 `Y` 确认后再激活。

## 第 3 步：安装依赖

先升级 pip，再装依赖（耗时几分钟，耐心等）：
```
python -m pip install --upgrade pip
pip install -r requirements.txt
```

> 下载很慢或超时：换国内镜像源再装：
> ```
> pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
> ```

## 第 4 步：填写你自己的 API Key（重要！）

1. 打开阿里云百炼控制台，注册/登录并开通服务：https://bailian.console.aliyun.com/
   - 新用户一般有免费 Token 额度，够本地调试用。
2. 在控制台找到「API-KEY 管理」，新建并复制你的 Key（形如 `sk-xxxxxxxx`）。
3. 回到项目文件夹，把里面的 `.env.example` **复制一份，重命名为 `.env`**（注意前面有个点，没有后缀名）。
4. 用记事本打开 `.env`，把这一行里的密钥换成你自己的：
   ```
   DASHSCOPE_API_KEY=sk-在这里填你的真实密钥
   ```
   保存关闭。

> `.env` 里是你的私密密钥，不要截图发群里、不要上传到 GitHub。

## 第 5 步：初始化向量知识库（第一次运行必须做）

这一步会把 `knowledge/faq.json` 里的问答转成向量，存入本地 Chroma 库（集合名 `campus_explore`）。执行：
```
python build_vector_db.py
```

看到类似 `写入 Chroma 完成，collection 当前总数：100` 就成功了。
> 这一步需要联网调用千问 Embedding，会消耗少量 Token；如果中途报 API 错误，先检查第 4 步的 Key 是否填对。
> 注意：旧脚本 `build_faq_vector.py` 是遗留文件，新版主程序读取的是 `campus_explore` 集合，**请跑 `build_vector_db.py`**。

## 第 6 步：启动程序

```
python App/main.py
```

启动成功后，终端会显示一行本地地址，通常是：
```
Running on local URL:  http://127.0.0.1:7860
```
按住 `Ctrl` 点这个链接（或在浏览器地址栏输入），就能打开助手界面。

## 附：在 VSCode 里打开和运行（可选）

1. 打开 VSCode →「文件」→「打开文件夹」→ 选本项目根目录（能看到 `App`、`src`、`knowledge` 那一层）。
2. 首次打开若右下角提示选择 Python 解释器，选项目内的 `.venv\Scripts\python.exe`；默认解释器已在 `.vscode/settings.json` 配好。
3. 运行方式二选一：
   - 按 `F5`（或左侧「运行和调试」→ 启动调试），使用已配好的「启动助手 (App/main.py)」；
   - 菜单「终端」→「新建终端」，粘贴下面这行回车：
     ```
     .venv\Scripts\python.exe App\main.py
     ```
4. 左侧资源管理器按目录分组：`App/` 是界面与对话逻辑，`src/` 是检索模块，`knowledge/` 是知识库数据，根目录脚本用于建库。
   > **不要把这些文件合并成一个文件**：各模块靠文件名互相调用，拍平合并后会报 `No module named ...`，项目反而跑不起来。

### 关于“离线能不能跑”

- **已经在本地的**：代码、Python 依赖（`.venv`）、向量库（`chroma_db`）、3D 地图静态页面。
- **必须联网的**：千问对话模型、Embedding 向量化、天气接口。断网时界面和 3D 地图能打开，但提问会调不通模型；大模型在阿里云侧，这一点无法靠整合代码变成离线运行。

### 3D 地图里的 AI 问答

- 打开 http://127.0.0.1:8080 进入 3D 导览；顶部搜索框输入问题后回车或点「搜索」：
  - 上方浮层由 AI 小导游（千问 + 本地知识库 RAG）直接回答；
  - 左下角仍是本地关键词匹配到的地标卡片，点卡片可飞到对应建筑。
- 点任意建筑 →「随意提问」标签，也走同一个 AI 接口。
- 该问答和主界面一样需要联网调千问；AI 未连通时页面会退回本地演示 / 关键词匹配。

## 第 7 步：正常使用

- 在左侧下拉框选模型（默认 `qwen-flash`，省额度；觉得回答不够好可换 `qwen-plus`）。
- 直接在输入框提问，比如“西安玩两天大概要多少钱”。
- 支持上传 PDF / Word / txt / 图片。
- 想关掉程序：回到终端按 `Ctrl + C`。

---

## 常见报错排查

| 现象 | 原因与处理 |
| --- | --- |
| 界面能打开，但回复“【错误】API Key 为空！” | `.env` 没放在项目根目录，或 Key 没填 / 多了空格。重新检查第 4 步。 |
| 报 `401 / Invalid API-key` | Key 填错或已失效，去百炼控制台重新复制。 |
| 报模型不存在、`ModelNotExist` / 400 | 下拉框当前模型名在你账号下不可用，把模型换成 `qwen-plus` 再试。 |
| 报 `No module named 'xxx'` | 依赖没装全，或没进虚拟环境。确认命令行前面有 `(.venv)`，再跑一次第 3 步。 |
| 端口 `7860` 被占用 | 关掉其它占用程序；或把 `App/main.py` 最后一行改成 `demo.launch(server_port=7861)` 再启动。 |
| `chroma_db` 找不到 / 检索不到资料 | 没跑第 5 步，重新执行 `python build_vector_db.py`。 |
| pip 装到一半红字报错 | 多为网络问题，换第 3 步的清华镜像源重试。 |

---

## 本次成品包已修复的问题（供你和组长核对）

1. **RAG 知识库原本会静默失效**：`App/llm_client.py` 里导入的模块名、函数名和 `src/` 下实际代码对不上（`search` / `retrieve` 不存在，实际是 `search_knowledge` / `search_faq_vector`），导致一启动就被 `try` 吞掉、知识库检索不生效。已改为正确导入，并把检索结果整理成文本再喂给大模型。
2. **路径依赖启动目录**：`.env`、`chroma_db`、`faq.json` 原本用相对路径，换个目录启动就可能找不到。已统一改为基于项目根目录的绝对路径，从哪里启动都不会崩。
3. **依赖清单**：删掉了 requirements 里一个不存在的包名 `dotenv`（正确的 `python-dotenv` 已在清单中）。

> 如果你之后要把改动 `git push` 回小组仓库，建议先在群里跟组长/组员同步这几处改动，避免和别人的修改冲突。
