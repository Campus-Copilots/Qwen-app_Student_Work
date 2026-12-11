# ==============================================================================
# 🎓 大学生 AI 私人助手 - 终极完整版 main.py
# 包含功能：侧边栏（天气/3D/待办/账本）、多模态上传、流式输出、随时打断、HTML图片渲染
# ==============================================================================

import gradio as gr
import os
import sys
import json
import time
from dotenv import load_dotenv
import threading
import http.server
import socketserver
from functools import partial

from skills import get_weather_data, get_weather_full
import llm_client
from llm_client import generate_reply

# 全局停止标志位 (供前后端联动打断)
STOP_GENERATION_FLAG = False

# 定位项目根目录并切换，防止路径找不到报错
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(_PROJECT_ROOT)
sys.path.insert(0, _PROJECT_ROOT)

load_dotenv()
MY_API_KEY = os.getenv("DASHSCOPE_API_KEY")

# ==============================================================================
# 1. 侧边栏天气组件
# ==============================================================================
def render_sidebar_weather(city_name="西安市", city_code="101110101"):
    current_temp, high, low, weather_type = get_weather_data(city_code)
    if current_temp is None: return "天气获取失败"
    
    temp_clean = str(current_temp).replace("°C", "").replace("℃", "")
    icon = "☀️" if "晴" in weather_type else "🌧️" if "雨" in weather_type else "☁️"
    
    return f"""
    <div style="text-align: center; padding: 15px; background: var(--block-background-fill); border: 1px solid var(--border-color-primary); border-radius: 12px; box-shadow: 0 2px 6px rgba(0,0,0,0.05);">
        <div style="font-size: 2.5rem; margin-bottom: 5px;">{icon}</div>
        <div style="font-size: 1.1rem;"><b>{city_name}</b> <span style="color: #007bff; font-weight: bold; font-size: 1.3rem;">{temp_clean}°C</span></div>
        <div style="font-size: 0.85rem; color: var(--body-text-color-subdued); margin-top: 5px;">{weather_type} | {low} ~ {high}</div>
    </div>
    """

# ==============================================================================
# 2. 前后端中转逻辑
# ==============================================================================
def chat_interface(message, history, model_choice, uploaded_files):
    msg_dict = {"text": message, "files": []}
    if uploaded_files:
        for f in uploaded_files:
            file_path = f.name if hasattr(f, 'name') else str(f)
            msg_dict["files"].append(file_path)
    # 调用 llm_client 里的生成器
    yield from generate_reply(msg_dict, history, model_choice, MY_API_KEY)

# ==============================================================================
# 3. 3D地图 AI 接口
# ==============================================================================
def ask_llm_text(question, landmark=None):
    """供 3D 地图页面调用：把问题交给千问 RAG，同步返回最终纯文本回答。"""
    text = question.strip()
    if landmark:
        text = f"当前关注地点：{landmark}。\n问题：{text}"
    msg = {"text": text, "files": []}
    final = ""
    try:
        for chunk in generate_reply(msg, [], "qwen-flash", MY_API_KEY):
            if chunk is None: continue
            if isinstance(chunk, list):
                parts = []
                for item in chunk:
                    if isinstance(item, dict): parts.append(item.get("text", ""))
                    else: parts.append(str(item))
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

    # ---- 天气实况：供 3D 导览页调用（和侧边栏同一份数据）----
    _weather_cache = {"at": 0.0, "data": None}

    def do_GET(self):
        if self.path.split("?")[0].rstrip("/") == "/api/weather":
            try:
                now = time.time()
                if GuideHandler._weather_cache["data"] is None or now - GuideHandler._weather_cache["at"] > 600:
                    GuideHandler._weather_cache["data"] = get_weather_full()
                    GuideHandler._weather_cache["at"] = now
                self._send_json(200, GuideHandler._weather_cache["data"])
            except Exception as e:
                self._send_json(200, {"ok": False, "error": str(e)})
        else:
            super().do_GET()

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

# ==============================================================================
# 4. 页面 UI 布局构建
# ==============================================================================
with gr.Blocks(title="Campus Copilot") as demo:
    stop_state = gr.State(False)

    # ---------------- 侧边栏区域 ----------------
    with gr.Sidebar(label="设置", open=True):
        # 1. 外观切换
        gr.HTML("""
        <div style="margin-bottom: 15px;">
            <label style="font-size: 0.9rem; font-weight: bold; color: var(--body-text-color-subdued); margin-bottom: 5px; display: block;">🎨 界面外观模式</label>
            <select onchange="
                let mode = this.value;
                if (mode === 'dark') { document.body.classList.add('dark'); document.documentElement.style.colorScheme = 'dark'; } 
                else if (mode === 'light') { document.body.classList.remove('dark'); document.documentElement.style.colorScheme = 'light'; } 
                else { document.body.classList.remove('dark'); document.documentElement.style.colorScheme = ''; }
            " style="width: 100%; background: var(--button-secondary-background-fill); color: var(--button-secondary-text-color); border: 1px solid var(--border-color-primary); padding: 8px 10px; border-radius: 8px; cursor: pointer; font-weight: bold; font-size: 0.9rem; outline: none;">
                <option value="auto" selected>🖥️ 跟随系统</option>
                <option value="light">☀️ 亮色模式</option>
                <option value="dark">🌙 暗色模式</option>
            </select>
        </div>
        """)

        # 2. 天气
        gr.Markdown("### 🌤️ 今日天气")
        gr.HTML(value=render_sidebar_weather())

        # 3. 模型选择
        with gr.Accordion("⚙️ 助手与大模型配置", open=False):
            model_dropdown = gr.Dropdown(choices=["qwen-flash", "qwen-plus", "qwen-vl-max"], value="qwen-flash", label="选择大模型")

        # 4. 3D 地图跳转
        with gr.Accordion("🗺️ 西安 3D 导览", open=False):
            # 改成这样：
            gr.HTML('<a href="http://127.0.0.1:8999" target="_blank" ...>打开 3D 地图</a>')

        # 5. 待办清单
        with gr.Accordion("📝 我的行程待办", open=False):
            todo_state = gr.State(["去大雁塔看喷泉", "吃正宗的羊肉泡馍", "打卡陕西历史博物馆"])
            todo_list = gr.CheckboxGroup(choices=["去大雁塔看喷泉", "吃正宗的羊肉泡馍", "打卡陕西历史博物馆"], value=[], label="勾选即完成并自动移除", interactive=True)
            with gr.Row():
                new_task = gr.Textbox(show_label=False, placeholder="添加新计划...", container=False, scale=4)
                add_task_btn = gr.Button("➕ 添加", scale=1, variant="secondary")

            def add_todo(task, current_state):
                task = task.strip()
                if task and task not in current_state: current_state.append(task)
                return gr.update(choices=current_state, value=[]), "", current_state

            def complete_todo(checked_items, current_state):
                if not checked_items: return gr.update(), current_state
                new_state = [item for item in current_state if item not in checked_items]
                return gr.update(choices=new_state, value=[]), new_state

            new_task.submit(add_todo, inputs=[new_task, todo_state], outputs=[todo_list, new_task, todo_state])
            add_task_btn.click(add_todo, inputs=[new_task, todo_state], outputs=[todo_list, new_task, todo_state])
            todo_list.change(complete_todo, inputs=[todo_list, todo_state], outputs=[todo_list, todo_state])

        # 6. 旅游账本
        with gr.Accordion("💰 旅游小账本", open=False):
            ledger_state = gr.State([])
            total_expense = gr.State(0.0)
            total_display = gr.HTML("<div style='text-align:center; color:#e74c3c; font-size:1.2rem; font-weight:bold;'>总支出: ¥ 0.00</div>")
            with gr.Row():
                expense_amt = gr.Number(placeholder="金额", show_label=False, container=False, scale=3, minimum=0)
                expense_note = gr.Textbox(placeholder="备注(如:吃饭)", show_label=False, container=False, scale=5)
            with gr.Row():
                add_expense_btn = gr.Button("💸 记一笔", variant="secondary", size="sm")
                clear_ledger_btn = gr.Button("🗑️ 清空", variant="stop", size="sm")
            ledger_display = gr.Textbox(show_label=False, lines=3, interactive=False, container=False, placeholder="暂无消费记录")

            def add_expense(amount, note, current_ledger, current_total):
                if amount is None or amount <= 0:
                    return current_ledger, current_total, gr.update(), gr.update(), None, ""
                note = note.strip() if note else "其他"
                record = f"• {note}: ¥{amount:.2f}"
                current_ledger.append(record)
                current_total += amount
                new_total_html = f"<div style='text-align:center; color:#e74c3c; font-size:1.2rem; font-weight:bold;'>总支出: ¥ {current_total:.2f}</div>"
                return current_ledger, current_total, new_total_html, "\n".join(current_ledger), None, ""

            add_expense_btn.click(add_expense, inputs=[expense_amt, expense_note, ledger_state, total_expense], outputs=[ledger_state, total_expense, total_display, ledger_display, expense_amt, expense_note])
            def clear_ledger(): return [], 0.0, "<div style='text-align:center; color:#e74c3c; font-size:1.2rem; font-weight:bold;'>总支出: ¥ 0.00</div>", ""
            clear_ledger_btn.click(clear_ledger, inputs=None, outputs=[ledger_state, total_expense, total_display, ledger_display])

    # ---------------- 右侧主聊天区域 ----------------
    gr.Markdown("# 🎓 大学生 AI 私人助手")
    
    # 聊天框 (开启 HTML 渲染，保证图片能弹出来)
    chatbot = gr.Chatbot(label="聊天记录", height=500, sanitize_html=False)

    # 🌟 核心改造：拆分为纯文本框，绝对不卡顿
    msg_box = gr.Textbox(
        show_label=False,
        placeholder="输入你的问题... (按 Enter 发送)",
        container=True
    )

    with gr.Row():
        send_btn = gr.Button("发送", variant="primary", scale=1)
        stop_btn = gr.Button("🛑 停止生成", variant="stop", scale=1)
        
        # 🌟 核心改造：独立的多文件/图片上传组件
        with gr.Column(scale=3):
            with gr.Accordion("📎 上传文档或图片？点此展开", open=False):
                extra_files = gr.File(
                    label="支持多选 (.pdf, .docx, .jpg 等)",
                    file_types=[".pdf", ".docx", ".doc", ".txt", ".jpg", ".jpeg", ".png"],
                    file_count="multiple",
                    type="filepath",
                    height=100
                )

    # ---------------- 核心响应逻辑 ----------------
    def respond(user_text, chat_history, model_choice, extra_uploaded_files, current_stop_state):
        global STOP_GENERATION_FLAG
        STOP_GENERATION_FLAG = False
        llm_client.IS_STOPPED = False

        if current_stop_state:
            return chat_history, None, False

        user_text = user_text.strip() if user_text else ""
        all_files = extra_uploaded_files if extra_uploaded_files else []

        if not user_text and not all_files:
            return chat_history, None, False

        display_msg = user_text
        if all_files:
            display_msg += f"\n📎 [共上传了 {len(all_files)} 个附件]"

        # 1. 强制清洗 chat_history，把所有的列表和对象全转成标准字典
        clean_history = []
        for msg in chat_history:
            role, content = "", ""
            if isinstance(msg, dict):
                role = msg.get("role", "")
                content = msg.get("content", "")
            elif hasattr(msg, "role") and hasattr(msg, "content"):
                role = msg.role
                content = msg.content
            elif isinstance(msg, (list, tuple)) and len(msg) == 2:
                # 如果是老版列表格式 [用户, 机器人]
                clean_history.append({"role": "user", "content": str(msg[0])})
                clean_history.append({"role": "assistant", "content": str(msg[1] or "")})
                continue

            # 如果 content 提取出来是个列表（比如 [{'text': 'xx'}]），强行提纯
            if role and isinstance(content, list):
                text_content = ""
                for item in content:
                    if isinstance(item, dict) and "text" in item:
                        text_content += item["text"]
                    elif isinstance(item, str):
                        text_content += item
                content = text_content

            if role and content is not None:
                clean_history.append({"role": role, "content": str(content)})

        # 2. 把当前用户的新消息加进清洗好的纯净列表
        clean_history.append({"role": "user", "content": display_msg})
        clean_history.append({"role": "assistant", "content": ""})

        # 3. 先把纯净的列表 yield 给前端渲染
        yield clean_history, None, False

        # 4. 提取给大模型的历史记录（这里绝对安全，不可能报错）
        history_for_llm = []
        for msg in clean_history[:-2]:
            history_for_llm.append((msg["role"], msg["content"]))

        bot_response = ""
        try:
            file_paths = [f.name if hasattr(f, 'name') else str(f) for f in all_files]

            for chunk in chat_interface(user_text, history_for_llm, model_choice, file_paths):
                if STOP_GENERATION_FLAG or llm_client.IS_STOPPED or stop_state.value:
                    print("🛑 检测到停止指令，已中断前端渲染！")
                    break
                if chunk is None: continue
                bot_response = chunk

                # 5. 每次更新，只更新 clean_history 最后一条
                if len(clean_history) > 0:
                    clean_history[-1]["content"] = str(bot_response)
                yield clean_history, None, False

            if len(clean_history) > 0:
                clean_history[-1]["content"] = str(bot_response)
            yield clean_history, None, False

        except Exception as e:
            if len(clean_history) > 0:
                clean_history[-1]["content"] = f"【前端报错】: {str(e)}"
            yield clean_history, None, False

    def clear_input():
        return ""

    # 🌟 核心事件绑定 1：发送按钮
    send_event = send_btn.click(
        respond,
        inputs=[msg_box, chatbot, model_dropdown, extra_files, stop_state],
        outputs=[chatbot, extra_files, stop_state]
    )
    
    # 🌟 核心事件绑定 2：回车发送
    submit_event = msg_box.submit(
        respond,
        inputs=[msg_box, chatbot, model_dropdown, extra_files, stop_state],
        outputs=[chatbot, extra_files, stop_state]
    )
    
    # 🌟 核心事件绑定 3：按回车或发送时，立刻清空输入框，并打断上一次生成
    msg_box.submit(clear_input, inputs=None, outputs=[msg_box], cancels=[send_event, submit_event])
    send_btn.click(clear_input, inputs=None, outputs=[msg_box], cancels=[send_event, submit_event])

    def trigger_stop():
        global STOP_GENERATION_FLAG
        STOP_GENERATION_FLAG = True
        llm_client.IS_STOPPED = True
        return True

    stop_btn.click(fn=trigger_stop, inputs=None, outputs=[stop_state], queue=False)


# ==============================================================================
# 5. 启动服务
# ==============================================================================
if __name__ == "__main__":
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    static_dir = os.path.join(APP_DIR, "xian-guide")

    if os.path.exists(static_dir):
        def start_static_server():
            # 👇 把这行加上（如果原来有，检查是不是没对齐或者缩进错了）
            Handler = partial(GuideHandler, directory=static_dir) 
            
            socketserver.ThreadingTCPServer.allow_reuse_address = True
            port = 8999  # 👈 你改的端口
            while port <= 9010:
                try:
                    httpd = socketserver.ThreadingTCPServer(("", port), Handler)
                    print(f"✅ 3D 导览独立服务已启动: http://127.0.0.1:{port}")
                    httpd.serve_forever()
                    break
                except OSError:
                    port += 1

        threading.Thread(target=start_static_server, daemon=True).start()
    else:
        print("⚠️ 找不到 xian-guide 文件夹！")

    favicon_file = os.path.join(APP_DIR, "Campus_Copilot.png")
    if not os.path.exists(favicon_file): favicon_file = None

    # 开启队列并发，这是不卡死的终极前提
    demo.queue(default_concurrency_limit=10)
    demo.launch(share=False, show_error=True, favicon_path=favicon_file, theme=gr.themes.Soft())