import gradio as gr
import os
import sys
import json
from dotenv import load_dotenv
import threading
import http.server
import socketserver
from functools import partial

from skills import get_weather_data
import llm_client
from llm_client import generate_reply

STOP_GENERATION_FLAG = False

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(_PROJECT_ROOT)
sys.path.insert(0, _PROJECT_ROOT)

load_dotenv()
MY_API_KEY = os.getenv("DASHSCOPE_API_KEY")


def render_sidebar_weather(city_name="西安市", city_code="101110101"):
    current_temp, high, low, weather_type = get_weather_data(city_code)
    if current_temp is None: return "天气获取失败"

    temp_clean = str(current_temp).replace("°C", "").replace("℃", "")
    icon = "☀️" if "晴" in weather_type else "🌧️" if "雨" in weather_type else "☁️"

    return f"""
    <div style="
        text-align: center; 
        padding: 15px; 
        background: var(--block-background-fill); 
        border: 1px solid var(--border-color-primary);
        border-radius: 12px;
        box-shadow: 0 2px 6px rgba(0,0,0,0.05);
    ">
        <div style="font-size: 2.5rem; margin-bottom: 5px;">{icon}</div>
        <div style="font-size: 1.1rem;">
            <b>{city_name}</b> 
            <span style="color: #007bff; font-weight: bold; font-size: 1.3rem;">{temp_clean}°C</span>
        </div>
        <div style="font-size: 0.85rem; color: var(--body-text-color-subdued); margin-top: 5px;">
            {weather_type} | {low} ~ {high}
        </div>
    </div>
    """


def chat_interface(message, history, model_choice, uploaded_files):
    msg_dict = {"text": message, "files": []}
    if uploaded_files:
        for f in uploaded_files:
            file_path = f.name if hasattr(f, 'name') else str(f)
            msg_dict["files"].append(file_path)
    yield from generate_reply(msg_dict, history, model_choice, MY_API_KEY)


def ask_llm_text(question, landmark=None):
    """供 3D 地图页面调用：把问题交给千问 RAG，同步返回最终纯文本回答。"""
    text = question.strip()
    if landmark:
        text = f"当前关注地点：{landmark}。\n问题：{text}"
    msg = {"text": text, "files": []}
    final = ""
    try:
        for chunk in generate_reply(msg, [], "qwen-flash", MY_API_KEY):
            if chunk is None:
                continue
            if isinstance(chunk, list):
                parts = []
                for item in chunk:
                    if isinstance(item, dict):
                        parts.append(item.get("text", ""))
                    else:
                        parts.append(str(item))
                final = "".join(parts)
            else:
                final = str(chunk)
    except Exception as e:
        return f"【调用失败】{e}"
    return final or "（助手暂时没有返回内容，请换个问法试试）"


class GuideHandler(http.server.SimpleHTTPRequestHandler):
    """3D 地图静态服务 + 本地 AI 问答接口 /api/ask。"""

    def _send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self):
        if self.path.rstrip("/") == "/api/ask":
            try:
                length = int(self.headers.get("Content-Length", 0) or 0)
                raw = self.rfile.read(length) if length else b"{}"
                data = json.loads(raw.decode("utf-8") or "{}")
                question = (data.get("question") or "").strip()
                landmark = data.get("landmark") or None
                if not question:
                    self._send_json(400, {"answer": "请输入问题。"})
                    return
                answer = ask_llm_text(question, landmark)
                self._send_json(200, {"answer": answer})
            except Exception as e:
                self._send_json(500, {"answer": f"【服务异常】{e}"})
        else:
            self.send_error(404)


with gr.Blocks(title="Campus Copilot") as demo:
    stop_state = gr.State(False)

    with gr.Sidebar(label="设置", open=True):
        # 🌟 1. 顶部统一风格的下拉菜单（实时切换外观，不刷新页面）
        gr.HTML("""
        <div style="margin-bottom: 15px;">
            <label style="font-size: 0.9rem; font-weight: bold; color: var(--body-text-color-subdued); margin-bottom: 5px; display: block;">
                🎨 界面外观模式
            </label>
            <select onchange="
                let mode = this.value;
                if (mode === 'dark') {
                    document.body.classList.add('dark');
                    document.documentElement.style.colorScheme = 'dark';
                } else if (mode === 'light') {
                    document.body.classList.remove('dark');
                    document.documentElement.style.colorScheme = 'light';
                } else {
                    // 恢复系统默认
                    document.body.classList.remove('dark');
                    document.documentElement.style.colorScheme = '';
                }
            " style="
                width: 100%;
                background: var(--button-secondary-background-fill); 
                color: var(--button-secondary-text-color); 
                border: 1px solid var(--border-color-primary); 
                padding: 8px 10px; 
                border-radius: 8px; 
                cursor: pointer; 
                font-weight: bold;
                font-size: 0.9rem;
                outline: none;
            ">
                <option value="auto" selected>🖥️ 跟随系统</option>
                <option value="light">☀️ 亮色模式</option>
                <option value="dark">🌙 暗色模式</option>
            </select>
        </div>
        """)

        # 2. 天气（直接展示）
        gr.Markdown("### 🌤️ 今日天气")
        gr.HTML(value=render_sidebar_weather())

        # 3. 折叠面板们
        with gr.Accordion("⚙️ 助手与大模型配置", open=False):
            model_dropdown = gr.Dropdown(
                choices=["qwen-flash", "qwen-plus", "qwen-vl-max"],
                value="qwen-flash",
                label="选择大模型"
            )

        with gr.Accordion("🗺️ 西安 3D 导览", open=False):
            gr.HTML(
                '<a href="http://127.0.0.1:8080" target="_blank" style="display: inline-block; padding: 10px 20px; background-color: #007bff; color: white; text-decoration: none; border-radius: 5px; font-weight: bold; text-align: center; width: 100%; box-sizing: border-box;">打开 3D 地图</a>')

        with gr.Accordion("📝 我的行程待办", open=False):
            todo_state = gr.State(["去大雁塔看喷泉", "吃正宗的羊肉泡馍", "打卡陕西历史博物馆"])
            todo_list = gr.CheckboxGroup(
                choices=["去大雁塔看喷泉", "吃正宗的羊肉泡馍", "打卡陕西历史博物馆"],
                value=[],
                label="勾选即完成并自动移除",
                interactive=True
            )
            with gr.Row():
                new_task = gr.Textbox(show_label=False, placeholder="添加新计划...", container=False, scale=4)
                add_task_btn = gr.Button("➕ 添加", scale=1, variant="secondary")

            def add_todo(task, current_state):
                task = task.strip()
                if task and task not in current_state:
                    current_state.append(task)
                return gr.update(choices=current_state, value=[]), "", current_state

            def complete_todo(checked_items, current_state):
                if not checked_items:
                    return gr.update(), current_state
                new_state = [item for item in current_state if item not in checked_items]
                return gr.update(choices=new_state, value=[]), new_state

            new_task.submit(add_todo, inputs=[new_task, todo_state], outputs=[todo_list, new_task, todo_state])
            add_task_btn.click(add_todo, inputs=[new_task, todo_state], outputs=[todo_list, new_task, todo_state])
            todo_list.change(complete_todo, inputs=[todo_list, todo_state], outputs=[todo_list, todo_state])

        with gr.Accordion("💰 旅游小账本", open=False):
            ledger_state = gr.State([])
            total_expense = gr.State(0.0)
            total_display = gr.HTML(
                "<div style='text-align:center; color:#e74c3c; font-size:1.2rem; font-weight:bold;'>总支出: ¥ 0.00</div>")

            with gr.Row():
                expense_amt = gr.Number(placeholder="金额", show_label=False, container=False, scale=3, minimum=0)
                expense_note = gr.Textbox(placeholder="备注(如:吃饭)", show_label=False, container=False, scale=5)

            with gr.Row():
                add_expense_btn = gr.Button("💸 记一笔", variant="secondary", size="sm")
                clear_ledger_btn = gr.Button("🗑️ 清空", variant="stop", size="sm")

            ledger_display = gr.Textbox(show_label=False, lines=3, interactive=False, container=False,
                                        placeholder="暂无消费记录")

            def add_expense(amount, note, current_ledger, current_total):
                if amount is None or amount <= 0:
                    return current_ledger, current_total, gr.update(), gr.update(), None, ""
                note = note.strip() if note else "其他"
                record = f"• {note}: ¥{amount:.2f}"
                current_ledger.append(record)
                current_total += amount
                new_total_html = f"<div style='text-align:center; color:#e74c3c; font-size:1.2rem; font-weight:bold;'>总支出: ¥ {current_total:.2f}</div>"
                return current_ledger, current_total, new_total_html, "\n".join(current_ledger), None, ""

            add_expense_btn.click(
                add_expense,
                inputs=[expense_amt, expense_note, ledger_state, total_expense],
                outputs=[ledger_state, total_expense, total_display, ledger_display, expense_amt, expense_note]
            )

            def clear_ledger():
                return [], 0.0, "<div style='text-align:center; color:#e74c3c; font-size:1.2rem; font-weight:bold;'>总支出: ¥ 0.00</div>", ""

            clear_ledger_btn.click(clear_ledger, inputs=None,
                                   outputs=[ledger_state, total_expense, total_display, ledger_display])

    # ======= 右侧主区域 =======
    gr.Markdown("# 🎓 大学生 AI 私人助手")

    chatbot = gr.Chatbot(label="聊天记录", height=500)

    msg_box = gr.Textbox(
        show_label=False,
        placeholder="输入你的问题... (按 Enter 发送)",
        container=True
    )

    with gr.Row():
        with gr.Column(scale=1):
            stop_btn = gr.Button("🛑 停止生成", variant="stop")
        with gr.Column(scale=3):
            with gr.Accordion("📎 需要上传文档或图片？点此展开", open=False):
                file_upload = gr.File(
                    label="支持多选 (.pdf, .docx, .jpg 等)",
                    file_types=[".pdf", ".docx", ".doc", ".txt", ".jpg", ".jpeg", ".png"],
                    file_count="multiple",
                    type="filepath",
                    height=100
                )

    def respond(user_text, chat_history, model_choice, uploaded_files, current_stop_state):
        global STOP_GENERATION_FLAG
        STOP_GENERATION_FLAG = False
        llm_client.IS_STOPPED = False

        if current_stop_state:
            return chat_history, "", None, False

        user_text = user_text.strip() if user_text else ""

        clean_history = []
        for msg in chat_history:
            role = ""
            content = ""
            if isinstance(msg, dict):
                role = msg.get("role", "")
                content = msg.get("content", "")
            elif hasattr(msg, "role") and hasattr(msg, "content"):
                role = msg.role
                content = msg.content
            elif isinstance(msg, (list, tuple)) and len(msg) == 2:
                clean_history.append({"role": "user", "content": str(msg[0])})
                clean_history.append({"role": "assistant", "content": str(msg[1] or "")})
                continue
            else:
                continue

            if role and content is not None:
                if isinstance(content, list):
                    text_content = ""
                    for item in content:
                        if isinstance(item, dict) and "text" in item:
                            text_content += item["text"]
                        elif isinstance(item, str):
                            text_content += item
                    content = text_content
                clean_history.append({"role": role, "content": str(content)})

        if not user_text and not uploaded_files:
            return clean_history, "", None, False

        display_msg = user_text
        if uploaded_files:
            display_msg += f"\n📎 [共上传了 {len(uploaded_files)} 个附件]"

        clean_history.append({"role": "user", "content": display_msg})
        clean_history.append({"role": "assistant", "content": ""})

        yield clean_history, "", None, False

        history_for_llm = [(msg["role"], msg["content"]) for msg in clean_history[:-2]]

        bot_response = ""
        try:
            for chunk in chat_interface(user_text, history_for_llm, model_choice, uploaded_files):
                if STOP_GENERATION_FLAG or llm_client.IS_STOPPED or stop_state.value:
                    print("🛑 检测到停止指令，已中断前端渲染！")
                    break
                if chunk is None: continue

                if isinstance(chunk, list):
                    text_chunk = ""
                    for item in chunk:
                        if isinstance(item, dict) and "text" in item:
                            text_chunk += item["text"]
                        elif isinstance(item, str):
                            text_chunk += item
                    bot_response = text_chunk
                else:
                    bot_response = chunk

                if len(clean_history) > 0:
                    clean_history[-1]["content"] = str(bot_response)
                yield clean_history, "", None, False

            if len(clean_history) > 0:
                clean_history[-1]["content"] = str(bot_response)
            yield clean_history, "", None, False

        except Exception as e:
            if len(clean_history) > 0:
                clean_history[-1]["content"] = f"【前端报错】: {str(e)}"
            yield clean_history, "", None, False

    msg_box.submit(
        respond,
        inputs=[msg_box, chatbot, model_dropdown, file_upload, stop_state],
        outputs=[chatbot, msg_box, file_upload, stop_state]
    )

    def trigger_stop():
        global STOP_GENERATION_FLAG
        STOP_GENERATION_FLAG = True
        llm_client.IS_STOPPED = True
        return True

    stop_btn.click(
        fn=trigger_stop,
        inputs=None,
        outputs=[stop_state],
        queue=False
    )

if __name__ == "__main__":
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    static_dir = os.path.join(APP_DIR, "xian-guide")

    if os.path.exists(static_dir):
        def start_static_server():
            Handler = partial(GuideHandler, directory=static_dir)
            socketserver.ThreadingTCPServer.allow_reuse_address = True
            port = 8080
            while port <= 8090:
                try:
                    httpd = socketserver.ThreadingTCPServer(("", port), Handler)
                    print(f"✅ 3D 导览独立服务已启动: http://127.0.0.1:{port}")
                    httpd.serve_forever()
                    break
                except OSError:
                    port += 1

        threading.Thread(target=start_static_server, daemon=True).start()

    favicon_file = os.path.join(APP_DIR, "Campus_Copilot.png")
    if not os.path.exists(favicon_file): favicon_file = None

    demo.launch(share=False, show_error=True, favicon_path=favicon_file, theme=gr.themes.Soft())