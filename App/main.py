# ==============================================================================
# 🎓 大学生 AI 私人助手 - 完整修正版 main.py
#
# 功能：
# 1. 天气组件
# 2. 大模型选择
# 3. 西安 3D 地图导览
# 4. 行程待办清单
# 5. 旅游消费账本
# 6. PDF / DOCX / DOC / TXT / 图片上传
# 7. AI 流式输出
# 8. 停止生成
# 9. 3D 地图 AI 问答接口
# 10. 3D 地图天气接口
#
# ==============================================================================

import gradio as gr
import os
import sys
import json
import time
import threading
import http.server
import socketserver

from functools import partial
from dotenv import load_dotenv


# ==============================================================================
# 0. 项目路径配置
# ==============================================================================

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(APP_DIR)

# 将项目路径加入 Python 搜索路径
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

# 切换到项目根目录
os.chdir(PROJECT_ROOT)

# 加载环境变量
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

MY_API_KEY = os.getenv("DASHSCOPE_API_KEY")


# ==============================================================================
# 1. 导入项目模块
# ==============================================================================

try:
    from skills import get_weather_data, get_weather_full
except Exception as e:
    print(f"⚠️ 天气模块导入失败：{e}")

    def get_weather_data(city_code):
        return None, None, None, None

    def get_weather_full():
        return {
            "ok": False,
            "error": "天气模块不可用"
        }


try:
    import llm_client
    from llm_client import generate_reply

except Exception as e:
    print(f"❌ LLM 模块导入失败：{e}")
    raise


# ==============================================================================
# 2. 全局停止标志
# ==============================================================================

STOP_GENERATION_FLAG = False


# ==============================================================================
# 3. 天气侧边栏
# ==============================================================================

def render_sidebar_weather(
    city_name="西安市",
    city_code="101110101"
):
    try:
        current_temp, high, low, weather_type = get_weather_data(
            city_code
        )

        if current_temp is None:
            return """
            <div style="text-align:center;padding:15px;">
                🌤️ 天气信息暂时不可用
            </div>
            """

        temp_clean = (
            str(current_temp)
            .replace("°C", "")
            .replace("℃", "")
        )

        weather_type = str(weather_type)

        if "晴" in weather_type:
            icon = "☀️"
        elif "雨" in weather_type:
            icon = "🌧️"
        elif "雪" in weather_type:
            icon = "❄️"
        else:
            icon = "☁️"

        return f"""
        <div style="
            text-align:center;
            padding:15px;
            background:var(--block-background-fill);
            border:1px solid var(--border-color-primary);
            border-radius:12px;
            box-shadow:0 2px 6px rgba(0,0,0,0.05);
        ">

            <div style="font-size:2.5rem;margin-bottom:5px;">
                {icon}
            </div>

            <div style="font-size:1.1rem;">
                <b>{city_name}</b>

                <span style="
                    color:#007bff;
                    font-weight:bold;
                    font-size:1.3rem;
                ">
                    {temp_clean}°C
                </span>
            </div>

            <div style="
                font-size:0.85rem;
                color:var(--body-text-color-subdued);
                margin-top:5px;
            ">
                {weather_type} | {low} ~ {high}
            </div>

        </div>
        """

    except Exception as e:
        print(f"⚠️ 侧边栏天气获取失败：{e}")

        return """
        <div style="text-align:center;padding:15px;">
            🌤️ 天气获取失败，请稍后重试
        </div>
        """


# ==============================================================================
# 4. 前后端聊天中转
# ==============================================================================

def chat_interface(
    message,
    history,
    model_choice,
    uploaded_files
):
    """
    调用 llm_client 中的 generate_reply。

    message：用户问题
    history：聊天历史
    model_choice：模型选择
    uploaded_files：上传文件路径
    """

    msg_dict = {
        "text": message,
        "files": []
    }

    if uploaded_files:
        for file_path in uploaded_files:

            if hasattr(file_path, "name"):
                file_path = file_path.name

            msg_dict["files"].append(
                str(file_path)
            )

    yield from generate_reply(
        msg_dict,
        history,
        model_choice,
        MY_API_KEY
    )


# ==============================================================================
# 5. 3D 地图 AI 问答接口
# ==============================================================================

def ask_llm_text(question, landmark=None):
    """
    供 3D 地图页面调用。

    将问题交给千问 RAG，
    同步返回最终文本回答。
    """

    question = (question or "").strip()

    if not question:
        return "请输入问题。"

    if landmark:
        question = (
            f"当前关注地点：{landmark}。\n"
            f"问题：{question}"
        )

    msg = {
        "text": question,
        "files": []
    }

    final = ""

    try:

        for chunk in generate_reply(
            msg,
            [],
            "qwen-flash",
            MY_API_KEY
        ):

            if chunk is None:
                continue

            if isinstance(chunk, list):

                parts = []

                for item in chunk:

                    if isinstance(item, dict):
                        parts.append(
                            item.get("text", "")
                        )
                    else:
                        parts.append(str(item))

                final = "".join(parts)

            else:
                final = str(chunk)

    except Exception as e:

        print(f"❌ 3D 地图 AI 问答失败：{e}")

        return f"【调用失败】{e}"

    return final or "助手暂时没有返回内容，请换个问法试试。"


# ==============================================================================
# 6. 3D 地图静态服务
# ==============================================================================

class GuideHandler(
    http.server.SimpleHTTPRequestHandler
):
    """
    3D 地图静态文件服务。

    支持：
    GET  /api/weather
    POST /api/ask
    """

    _weather_cache = {
        "at": 0.0,
        "data": None
    }

    # --------------------------------------------------------------------------
    # JSON 返回
    # --------------------------------------------------------------------------

    def _send_json(self, code, obj):

        body = json.dumps(
            obj,
            ensure_ascii=False
        ).encode("utf-8")

        self.send_response(code)

        self.send_header(
            "Content-Type",
            "application/json; charset=utf-8"
        )

        self.send_header(
            "Content-Length",
            str(len(body))
        )

        self.send_header(
            "Access-Control-Allow-Origin",
            "*"
        )

        self.end_headers()

        self.wfile.write(body)

    # --------------------------------------------------------------------------
    # GET 请求
    # --------------------------------------------------------------------------

    def do_GET(self):

        request_path = self.path.split("?")[0].rstrip("/")

        # 天气接口
        if request_path == "/api/weather":

            try:

                now = time.time()

                cache = GuideHandler._weather_cache

                # 缓存 10 分钟
                if (
                    cache["data"] is None
                    or now - cache["at"] > 600
                ):

                    cache["data"] = get_weather_full()

                    cache["at"] = now

                self._send_json(
                    200,
                    cache["data"]
                )

            except Exception as e:

                self._send_json(
                    200,
                    {
                        "ok": False,
                        "error": str(e)
                    }
                )

        else:

            super().do_GET()

    # --------------------------------------------------------------------------
    # OPTIONS 请求
    # --------------------------------------------------------------------------

    def do_OPTIONS(self):

        self.send_response(204)

        self.send_header(
            "Access-Control-Allow-Origin",
            "*"
        )

        self.send_header(
            "Access-Control-Allow-Methods",
            "POST, GET, OPTIONS"
        )

        self.send_header(
            "Access-Control-Allow-Headers",
            "Content-Type"
        )

        self.end_headers()

    # --------------------------------------------------------------------------
    # POST 请求
    # --------------------------------------------------------------------------

    def do_POST(self):

        request_path = self.path.rstrip("/")

        if request_path == "/api/ask":

            try:

                length = int(
                    self.headers.get(
                        "Content-Length",
                        0
                    ) or 0
                )

                raw = (
                    self.rfile.read(length)
                    if length
                    else b"{}"
                )

                data = json.loads(
                    raw.decode("utf-8") or "{}"
                )

                question = (
                    data.get("question") or ""
                ).strip()

                landmark = (
                    data.get("landmark") or None
                )

                if not question:

                    self._send_json(
                        400,
                        {
                            "answer": "请输入问题。"
                        }
                    )

                    return

                answer = ask_llm_text(
                    question,
                    landmark
                )

                self._send_json(
                    200,
                    {
                        "answer": answer
                    }
                )

            except Exception as e:

                self._send_json(
                    500,
                    {
                        "answer": f"【服务异常】{e}"
                    }
                )

        else:

            self.send_error(404)


# ==============================================================================
# 7. 聊天响应函数
# ==============================================================================

def respond(
    user_text,
    chat_history,
    model_choice,
    extra_uploaded_files,
    current_stop_state
):
    """
    Gradio 聊天主响应函数。

    注意：
    本函数的每一次 yield 都返回四个值：

    1. chatbot
    2. extra_files
    3. stop_state
    4. msg_box
    """

    global STOP_GENERATION_FLAG

    # --------------------------------------------------------------------------
    # 1. 重置停止状态
    # --------------------------------------------------------------------------

    STOP_GENERATION_FLAG = False

    llm_client.IS_STOPPED = False

    # --------------------------------------------------------------------------
    # 2. 整理用户输入
    # --------------------------------------------------------------------------

    user_text = (
        user_text.strip()
        if user_text
        else ""
    )

    all_files = (
        extra_uploaded_files
        if extra_uploaded_files
        else []
    )

    if not user_text and not all_files:

        yield (
            chat_history or [],
            gr.update(),
            False,
            ""
        )

        return

    # --------------------------------------------------------------------------
    # 3. 构造前端显示消息
    # --------------------------------------------------------------------------

    display_msg = user_text

    if all_files:

        display_msg += (
            f"\n📎 [共上传了 {len(all_files)} 个附件]"
        )

    # --------------------------------------------------------------------------
    # 4. 清洗聊天历史
    # --------------------------------------------------------------------------

    clean_history = []

    for msg in (chat_history or []):

        role = ""
        content = ""

        # 新版 Gradio 消息格式
        if isinstance(msg, dict):

            role = msg.get("role", "")

            content = msg.get("content", "")

        # 消息对象格式
        elif (
            hasattr(msg, "role")
            and hasattr(msg, "content")
        ):

            role = msg.role

            content = msg.content

        # 旧版 Gradio 列表格式
        elif (
            isinstance(msg, (list, tuple))
            and len(msg) == 2
        ):

            clean_history.append(
                {
                    "role": "user",
                    "content": str(msg[0] or "")
                }
            )

            clean_history.append(
                {
                    "role": "assistant",
                    "content": str(msg[1] or "")
                }
            )

            continue

        # 处理列表形式的消息内容
        if isinstance(content, list):

            text_content = ""

            for item in content:

                if (
                    isinstance(item, dict)
                    and "text" in item
                ):

                    text_content += str(
                        item["text"]
                    )

                elif isinstance(item, str):

                    text_content += item

            content = text_content

        if role and content is not None:

            clean_history.append(
                {
                    "role": role,
                    "content": str(content)
                }
            )

    # --------------------------------------------------------------------------
    # 5. 添加当前用户消息
    # --------------------------------------------------------------------------

    clean_history.append(
        {
            "role": "user",
            "content": display_msg
        }
    )

    clean_history.append(
        {
            "role": "assistant",
            "content": ""
        }
    )

    # --------------------------------------------------------------------------
    # 6. 先更新界面，清空输入框和附件
    # --------------------------------------------------------------------------

    yield (
        clean_history,
        gr.update(value=None),
        False,
        ""
    )

    # --------------------------------------------------------------------------
    # 7. 整理传递给大模型的历史记录
    # --------------------------------------------------------------------------

    history_for_llm = []

    for msg in clean_history[:-2]:

        history_for_llm.append(
            (
                msg["role"],
                msg["content"]
            )
        )

    bot_response = ""

    # --------------------------------------------------------------------------
    # 8. 调用大模型
    # --------------------------------------------------------------------------

    try:

        file_paths = []

        for file_item in all_files:

            if hasattr(file_item, "name"):

                file_path = file_item.name

            else:

                file_path = str(file_item)

            file_paths.append(file_path)

        for chunk in chat_interface(
            user_text,
            history_for_llm,
            model_choice,
            file_paths
        ):

            # 检查停止指令
            if (
                STOP_GENERATION_FLAG
                or llm_client.IS_STOPPED
            ):

                print(
                    "🛑 检测到停止指令，已停止生成。"
                )

                break

            if chunk is None:
                continue

            bot_response = chunk

            # 更新回答
            clean_history[-1]["content"] = str(
                bot_response
            )

            yield (
                clean_history,
                gr.update(),
                False,
                ""
            )

        # ----------------------------------------------------------------------
        # 9. 最终返回
        # ----------------------------------------------------------------------

        clean_history[-1]["content"] = str(
            bot_response
        )

        yield (
            clean_history,
            gr.update(),
            False,
            ""
        )

    except Exception as e:

        print(
            f"❌ 聊天响应发生异常：{e}"
        )

        clean_history[-1]["content"] = (
            f"【前端报错】：{str(e)}"
        )

        yield (
            clean_history,
            gr.update(),
            False,
            ""
        )


# ==============================================================================
# 8. 创建 Gradio 页面
# ==============================================================================

with gr.Blocks(
    title="Campus Copilot"
) as demo:

    # --------------------------------------------------------------------------
    # 全局状态
    # --------------------------------------------------------------------------

    stop_state = gr.State(False)

    # ==========================================================================
    # 左侧侧边栏
    # ==========================================================================

    with gr.Sidebar(
        label="设置",
        open=True
    ):

        # ----------------------------------------------------------------------
        # 1. 外观切换
        # ----------------------------------------------------------------------

        gr.HTML(
            """
            <div style="margin-bottom:15px;">

                <label style="
                    font-size:0.9rem;
                    font-weight:bold;
                    color:var(--body-text-color-subdued);
                    margin-bottom:5px;
                    display:block;
                ">
                    🎨 界面外观模式
                </label>

                <select
                    onchange="
                        let mode = this.value;

                        if (mode === 'dark') {
                            document.body.classList.add('dark');
                            document.documentElement.style.colorScheme = 'dark';
                        }

                        else if (mode === 'light') {
                            document.body.classList.remove('dark');
                            document.documentElement.style.colorScheme = 'light';
                        }

                        else {
                            document.body.classList.remove('dark');
                            document.documentElement.style.colorScheme = '';
                        }
                    "
                    style="
                        width:100%;
                        background:var(--button-secondary-background-fill);
                        color:var(--button-secondary-text-color);
                        border:1px solid var(--border-color-primary);
                        padding:8px 10px;
                        border-radius:8px;
                        cursor:pointer;
                        font-weight:bold;
                        font-size:0.9rem;
                        outline:none;
                    "
                >

                    <option value="auto" selected>
                        🖥️ 跟随系统
                    </option>

                    <option value="light">
                        ☀️ 亮色模式
                    </option>

                    <option value="dark">
                        🌙 暗色模式
                    </option>

                </select>

            </div>
            """
        )

        # ----------------------------------------------------------------------
        # 2. 天气组件
        # ----------------------------------------------------------------------

        gr.Markdown(
            "### 🌤️ 今日天气"
        )

        gr.HTML(
            value=render_sidebar_weather()
        )

        # ----------------------------------------------------------------------
        # 3. 模型选择
        # ----------------------------------------------------------------------

        with gr.Accordion(
            "⚙️ 助手与大模型配置",
            open=False
        ):

            model_dropdown = gr.Dropdown(
                choices=[
                    "qwen-flash",
                    "qwen-plus",
                    "qwen-vl-max"
                ],
                value="qwen-flash",
                label="选择大模型"
            )

        # ----------------------------------------------------------------------
        # 4. 3D 地图
        # ----------------------------------------------------------------------

        with gr.Accordion(
            "🗺️ 西安 3D 导览",
            open=False
        ):

            gr.HTML(
                """
                <a
                    href="http://127.0.0.1:8999"
                    target="_blank"
                    style="
                        display:block;
                        text-align:center;
                        padding:12px;
                        background:var(--button-primary-background-fill);
                        color:var(--button-primary-text-color);
                        text-decoration:none;
                        border-radius:8px;
                        font-weight:bold;
                    "
                >
                    🗺️ 打开西安 3D 地图
                </a>
                """
            )

        # ----------------------------------------------------------------------
        # 5. 行程待办清单
        # ----------------------------------------------------------------------

        with gr.Accordion(
            "📝 我的行程待办",
            open=False
        ):

            todo_state = gr.State(
                [
                    "去大雁塔看喷泉",
                    "吃正宗的羊肉泡馍",
                    "打卡陕西历史博物馆"
                ]
            )

            todo_list = gr.CheckboxGroup(
                choices=[
                    "去大雁塔看喷泉",
                    "吃正宗的羊肉泡馍",
                    "打卡陕西历史博物馆"
                ],
                value=[],
                label="勾选即完成并自动移除",
                interactive=True
            )

            with gr.Row():

                new_task = gr.Textbox(
                    show_label=False,
                    placeholder="添加新计划...",
                    container=False,
                    scale=4
                )

                add_task_btn = gr.Button(
                    "➕ 添加",
                    scale=1,
                    variant="secondary"
                )

            # 添加待办
            def add_todo(
                task,
                current_state
            ):

                current_state = list(
                    current_state or []
                )

                task = (
                    task.strip()
                    if task
                    else ""
                )

                if (
                    task
                    and task not in current_state
                ):

                    current_state.append(task)

                return (
                    gr.update(
                        choices=current_state,
                        value=[]
                    ),
                    "",
                    current_state
                )

            # 完成待办
            def complete_todo(
                checked_items,
                current_state
            ):

                current_state = list(
                    current_state or []
                )

                if not checked_items:

                    return (
                        gr.update(),
                        current_state
                    )

                new_state = [
                    item
                    for item in current_state
                    if item not in checked_items
                ]

                return (
                    gr.update(
                        choices=new_state,
                        value=[]
                    ),
                    new_state
                )

            new_task.submit(
                fn=add_todo,
                inputs=[
                    new_task,
                    todo_state
                ],
                outputs=[
                    todo_list,
                    new_task,
                    todo_state
                ]
            )

            add_task_btn.click(
                fn=add_todo,
                inputs=[
                    new_task,
                    todo_state
                ],
                outputs=[
                    todo_list,
                    new_task,
                    todo_state
                ]
            )

            todo_list.change(
                fn=complete_todo,
                inputs=[
                    todo_list,
                    todo_state
                ],
                outputs=[
                    todo_list,
                    todo_state
                ]
            )

        # ----------------------------------------------------------------------
        # 6. 旅游小账本
        # ----------------------------------------------------------------------

        with gr.Accordion(
            "💰 旅游小账本",
            open=False
        ):

            ledger_state = gr.State([])

            total_expense = gr.State(0.0)

            total_display = gr.HTML(
                """
                <div style="
                    text-align:center;
                    color:#e74c3c;
                    font-size:1.2rem;
                    font-weight:bold;
                ">
                    总支出: ¥ 0.00
                </div>
                """
            )

            with gr.Row():

                expense_amt = gr.Number(
                    placeholder="金额",
                    show_label=False,
                    container=False,
                    scale=3,
                    minimum=0
                )

                expense_note = gr.Textbox(
                    placeholder="备注(如:吃饭)",
                    show_label=False,
                    container=False,
                    scale=5
                )

            with gr.Row():

                add_expense_btn = gr.Button(
                    "💸 记一笔",
                    variant="secondary",
                    size="sm"
                )

                clear_ledger_btn = gr.Button(
                    "🗑️ 清空",
                    variant="stop",
                    size="sm"
                )

            ledger_display = gr.Textbox(
                show_label=False,
                lines=3,
                interactive=False,
                container=False,
                placeholder="暂无消费记录"
            )

            # 添加消费记录
            def add_expense(
                amount,
                note,
                current_ledger,
                current_total
            ):

                current_ledger = list(
                    current_ledger or []
                )

                current_total = float(
                    current_total or 0
                )

                if (
                    amount is None
                    or amount <= 0
                ):

                    return (
                        current_ledger,
                        current_total,
                        gr.update(),
                        gr.update(),
                        None,
                        ""
                    )

                note = (
                    note.strip()
                    if note
                    else "其他"
                )

                record = (
                    f"• {note}: ¥{amount:.2f}"
                )

                current_ledger.append(record)

                current_total += amount

                new_total_html = f"""
                <div style="
                    text-align:center;
                    color:#e74c3c;
                    font-size:1.2rem;
                    font-weight:bold;
                ">
                    总支出: ¥ {current_total:.2f}
                </div>
                """

                return (
                    current_ledger,
                    current_total,
                    new_total_html,
                    "\n".join(current_ledger),
                    None,
                    ""
                )

            # 清空账本
            def clear_ledger():

                return (
                    [],
                    0.0,
                    """
                    <div style="
                        text-align:center;
                        color:#e74c3c;
                        font-size:1.2rem;
                        font-weight:bold;
                    ">
                        总支出: ¥ 0.00
                    </div>
                    """,
                    ""
                )

            add_expense_btn.click(
                fn=add_expense,
                inputs=[
                    expense_amt,
                    expense_note,
                    ledger_state,
                    total_expense
                ],
                outputs=[
                    ledger_state,
                    total_expense,
                    total_display,
                    ledger_display,
                    expense_amt,
                    expense_note
                ]
            )

            clear_ledger_btn.click(
                fn=clear_ledger,
                inputs=None,
                outputs=[
                    ledger_state,
                    total_expense,
                    total_display,
                    ledger_display
                ]
            )

    # ==========================================================================
    # 右侧主聊天区域
    # ==========================================================================

    gr.Markdown(
        "# 🎓 大学生 AI 私人助手"
    )

    gr.Markdown(
        "面向大学生的西安旅游智能问答与行程助手"
    )

    # --------------------------------------------------------------------------
    # 聊天记录
    # --------------------------------------------------------------------------

    chatbot = gr.Chatbot(
    label="聊天记录",
    height=500,
    sanitize_html=False
)

    # --------------------------------------------------------------------------
    # 输入框
    # --------------------------------------------------------------------------

    msg_box = gr.Textbox(
        show_label=False,
        placeholder="输入你的问题...（按 Enter 发送）",
        container=True,
        lines=2
    )

    # --------------------------------------------------------------------------
    # 按钮和附件上传
    # --------------------------------------------------------------------------

    with gr.Row():

        send_btn = gr.Button(
            "发送",
            variant="primary",
            scale=1
        )

        stop_btn = gr.Button(
            "🛑 停止生成",
            variant="stop",
            scale=1
        )

        with gr.Column(scale=3):

            with gr.Accordion(
                "📎 上传文档或图片？点此展开",
                open=False
            ):

                extra_files = gr.File(
                    label="支持多选（PDF、DOCX、DOC、TXT、JPG、PNG）",
                    file_types=[
                        ".pdf",
                        ".docx",
                        ".doc",
                        ".txt",
                        ".jpg",
                        ".jpeg",
                        ".png"
                    ],
                    file_count="multiple",
                    type="filepath",
                    height=100
                )

    # ==========================================================================
    # 核心事件绑定
    # ==========================================================================

    # --------------------------------------------------------------------------
    # 1. 点击发送按钮
    # --------------------------------------------------------------------------

    send_event = send_btn.click(
        fn=respond,
        inputs=[
            msg_box,
            chatbot,
            model_dropdown,
            extra_files,
            stop_state
        ],
        outputs=[
            chatbot,
            extra_files,
            stop_state,
            msg_box
        ]
    )

    # --------------------------------------------------------------------------
    # 2. 按回车发送
    # --------------------------------------------------------------------------

    submit_event = msg_box.submit(
        fn=respond,
        inputs=[
            msg_box,
            chatbot,
            model_dropdown,
            extra_files,
            stop_state
        ],
        outputs=[
            chatbot,
            extra_files,
            stop_state,
            msg_box
        ]
    )

    # --------------------------------------------------------------------------
    # 3. 停止生成
    # --------------------------------------------------------------------------

    def trigger_stop():

        global STOP_GENERATION_FLAG

        STOP_GENERATION_FLAG = True

        llm_client.IS_STOPPED = True

        print("🛑 用户请求停止生成")

        return True

    stop_btn.click(
        fn=trigger_stop,
        inputs=None,
        outputs=[stop_state],
        queue=False
    )


# ==============================================================================
# 9. 启动 3D 地图静态服务
# ==============================================================================

def start_static_server():

    static_dir = os.path.join(
        APP_DIR,
        "xian-guide"
    )

    if not os.path.exists(static_dir):

        print(
            "⚠️ 找不到 xian-guide 文件夹！"
        )

        return

    Handler = partial(
        GuideHandler,
        directory=static_dir
    )

    socketserver.ThreadingTCPServer.allow_reuse_address = True

    port = 8999

    while port <= 9010:

        try:

            httpd = socketserver.ThreadingTCPServer(
                ("0.0.0.0", port),
                Handler
            )

            httpd.daemon_threads = True

            print(
                f"✅ 3D 导览独立服务已启动："
                f"http://127.0.0.1:{port}"
            )

            httpd.serve_forever()

            break

        except OSError:

            print(
                f"⚠️ 端口 {port} 已被占用，尝试下一个端口。"
            )

            port += 1

    if port > 9010:

        print(
            "❌ 8999—9010 端口均不可用，3D 地图服务启动失败。"
        )


# ==============================================================================
# 10. 启动主程序
# ==============================================================================

if __name__ == "__main__":

    print("=" * 60)

    print(
        "🎓 大学生 AI 私人助手正在启动..."
    )

    print(
        f"📁 项目根目录：{PROJECT_ROOT}"
    )

    print(
        f"🐍 Python 路径：{sys.executable}"
    )

    print("=" * 60)

    # 启动 3D 地图服务
    threading.Thread(
        target=start_static_server,
        daemon=True
    ).start()

    # 设置图标
    favicon_file = os.path.join(
        APP_DIR,
        "Campus_Copilot.png"
    )

    if not os.path.exists(favicon_file):

        favicon_file = None

    # 开启 Gradio 队列
    demo.queue(
        default_concurrency_limit=10
    )

    # 启动 Gradio
    demo.launch(
        server_name="127.0.0.1",
        server_port=7860,
        share=False,
        show_error=True,
        favicon_path=favicon_file,
        theme=gr.themes.Soft()
    )