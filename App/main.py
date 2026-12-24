# ==============================================================================
# 🎓 大学生 AI 私人助手 - 模块化架构版 main.py
# ==============================================================================
import gradio as gr
import os
import sys
import json
import time
import datetime
import re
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

if PROJECT_ROOT not in sys.path: sys.path.insert(0, PROJECT_ROOT)
if APP_DIR not in sys.path: sys.path.insert(0, APP_DIR)

os.chdir(PROJECT_ROOT)
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))
MY_API_KEY = os.getenv("DASHSCOPE_API_KEY")

CHAT_HISTORY_DIR = os.path.join(APP_DIR, "Chat_History")
os.makedirs(CHAT_HISTORY_DIR, exist_ok=True)

# ==============================================================================
# 1. 导入项目模块 (🌟 独立技能库)
# ==============================================================================
try:
    from skills_weather import get_weather_data, get_weather_full
except Exception as e:
    print(f"⚠️ 天气模块导入失败：{e}")
    def get_weather_data(city_code): return None, None, None, None
    def get_weather_full(): return {"ok": False, "error": "天气模块不可用"}

try:
    from skills_to_do_list import add_todo_item, complete_todo_item
except Exception as e:
    print(f"⚠️ 待办模块导入失败：{e}")

try:
    from skills_account_book import add_expense_item, clear_expense_ledger, export_ledger_to_csv
except Exception as e:
    print(f"⚠️ 账本模块导入失败：{e}")

try:
    import llm_client
    from llm_client import generate_reply
except Exception as e:
    print(f"❌ LLM 模块导入失败：{e}")
    raise

# 🧭 创新点三：动态旅游决策支持面板
try:
    from planner_ui import build_planner_panel
except Exception as e:
    print(f"⚠️ 行程规划面板导入失败：{e}")
    def build_planner_panel(*a, **k):
        return None

STOP_GENERATION_FLAG = False


# ==============================================================================
# 2. 天气侧边栏
# ==============================================================================
def render_sidebar_weather(city_name="西安市", city_code="101110101"):
    try:
        current_temp, high, low, weather_type = get_weather_data(city_code)
        if current_temp is None:
            return """<div style="text-align:center;padding:15px;">🌤️ 天气信息暂时不可用</div>"""
        temp_clean = str(current_temp).replace("°C", "").replace("℃", "")
        weather_type = str(weather_type)
        icon = "☀️" if "晴" in weather_type else "🌧️" if "雨" in weather_type else "☁️"
        return f"""
        <div style="text-align:center; padding:15px; background:var(--block-background-fill); border:1px solid var(--border-color-primary); border-radius:12px; box-shadow:0 2px 6px rgba(0,0,0,0.05);">
            <div style="font-size:2.5rem;margin-bottom:5px;">{icon}</div>
            <div style="font-size:1.1rem;"><b>{city_name}</b> <span style="color:#007bff;font-weight:bold;font-size:1.3rem;">{temp_clean}°C</span></div>
            <div style="font-size:0.85rem; color:var(--body-text-color-subdued); margin-top:5px;">{weather_type} | {low} ~ {high}</div>
        </div>
        """
    except Exception:
        return """<div style="text-align:center;padding:15px;">🌤️ 天气获取失败</div>"""


# ==============================================================================
# 3. 前后端聊天中转
# ==============================================================================
def chat_interface(message, history, model_choice, uploaded_files):
    msg_dict = {"text": message, "files": []}
    if uploaded_files:
        for file_path in uploaded_files:
            if hasattr(file_path, "name"): file_path = file_path.name
            msg_dict["files"].append(str(file_path))
    yield from generate_reply(msg_dict, history, model_choice, MY_API_KEY)


# ==============================================================================
# 4. 3D 地图 AI 问答接口
# ==============================================================================
def ask_llm_text(question, landmark=None):
    question = (question or "").strip()
    if not question: return "请输入问题。"
    if landmark: question = f"当前关注地点：{landmark}。\n问题：{question}"
    msg = {"text": question, "files": []}
    final = ""
    try:
        for chunk in generate_reply(msg, [], "qwen-flash", MY_API_KEY):
            if chunk is None: continue
            if isinstance(chunk, list):
                parts = [item.get("text", "") if isinstance(item, dict) else str(item) for item in chunk]
                final = "".join(parts)
            else:
                final = str(chunk)
    except Exception as e:
        return f"【调用失败】{e}"
    return final or "助手暂时没有返回内容。"


# ==============================================================================
# 5. 3D 地图静态服务
# ==============================================================================
def _find_free_port(start=8999, end=9010):
    """启动前先探一个可用端口，保证侧边栏链接和实际服务端口一致。"""
    import socket
    for port in range(start, end + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return start


GUIDE_PORT = _find_free_port()


class GuideHandler(http.server.SimpleHTTPRequestHandler):
    _weather_cache = {"at": 0.0, "data": None}

    def end_headers(self):
        # 3D 页面与接口一律禁用缓存，避免浏览器继续使用旧的 index.html / city.js
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        super().end_headers()

    def _send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code);
        self.send_header("Content-Type", "application/json; charset=utf-8");
        self.send_header("Content-Length", str(len(body)));
        self.send_header("Access-Control-Allow-Origin", "*");
        self.end_headers();
        self.wfile.write(body)

    def do_GET(self):
        request_path = self.path.split("?")[0].rstrip("/")
        if request_path == "/api/weather":
            try:
                now = time.time();
                cache = GuideHandler._weather_cache
                if cache["data"] is None or now - cache["at"] > 600:
                    cache["data"] = get_weather_full();
                    cache["at"] = now
                self._send_json(200, cache["data"])
            except Exception as e:
                self._send_json(200, {"ok": False, "error": str(e)})
        else:
            # 访问根路径时统一跳到带版本号的地址：浏览器缓存里旧的 "/" 条目就再也命中不到
            if request_path == "" and "?" not in self.path:
                try:
                    stamp = int(os.path.getmtime(os.path.join(self.directory, "index.html")))
                except Exception:
                    stamp = int(time.time())
                self.send_response(302)
                self.send_header("Location", "/index.html?v=%d" % stamp)
                self.end_headers()
                return
            # 丢掉条件请求头，强制服务端始终返回 200 和最新正文，避免浏览器靠 304 复用旧页面
            for h in ("If-Modified-Since", "If-None-Match", "If-Range"):
                if self.headers.get(h) is not None:
                    del self.headers[h]
            super().do_GET()

    def do_OPTIONS(self):
        self.send_response(204);
        self.send_header("Access-Control-Allow-Origin", "*");
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS");
        self.send_header("Access-Control-Allow-Headers", "Content-Type");
        self.end_headers()

    def do_POST(self):
        request_path = self.path.rstrip("/")
        if request_path == "/api/ask":
            try:
                length = int(self.headers.get("Content-Length", 0) or 0)
                raw = self.rfile.read(length) if length else b"{}"
                data = json.loads(raw.decode("utf-8") or "{}")
                question = (data.get("question") or "").strip()
                if not question: self._send_json(400, {"answer": "请输入问题。"}); return
                self._send_json(200, {"answer": ask_llm_text(question, data.get("landmark"))})
            except Exception as e:
                self._send_json(500, {"answer": f"【服务异常】{e}"})
        else:
            self.send_error(404)


# ==============================================================================
# 6. 聊天主响应函数
# ==============================================================================
def respond(user_text, chat_history, model_choice, extra_uploaded_files, current_stop_state):
    global STOP_GENERATION_FLAG
    STOP_GENERATION_FLAG = False
    llm_client.IS_STOPPED = False

    user_text = user_text.strip() if user_text else ""
    all_files = extra_uploaded_files if extra_uploaded_files else []

    if not user_text and not all_files:
        yield (chat_history or [], gr.update(), False, "")
        return

    display_msg = user_text
    if all_files: display_msg += f"\n📎 [共上传了 {len(all_files)} 个附件]"

    clean_history = []
    for msg in (chat_history or []):
        role, content = "", ""
        if isinstance(msg, dict):
            role, content = msg.get("role", ""), msg.get("content", "")
        elif hasattr(msg, "role") and hasattr(msg, "content"):
            role, content = msg.role, msg.content
        elif isinstance(msg, (list, tuple)) and len(msg) == 2:
            clean_history.append({"role": "user", "content": str(msg[0] or "")})
            clean_history.append({"role": "assistant", "content": str(msg[1] or "")})
            continue

        if isinstance(content, list):
            text_content = "".join([item.get("text", "") if isinstance(item, dict) else str(item) for item in content])
            content = text_content

        if role and content is not None: clean_history.append({"role": role, "content": str(content)})

    clean_history.append({"role": "user", "content": display_msg})
    clean_history.append({"role": "assistant", "content": ""})
    yield (clean_history, gr.update(value=None), False, "")

    history_for_llm = [(msg["role"], msg["content"]) for msg in clean_history[:-2]]
    bot_response = ""

    try:
        file_paths = [f.name if hasattr(f, "name") else str(f) for f in all_files]
        for chunk in chat_interface(user_text, history_for_llm, model_choice, file_paths):
            if STOP_GENERATION_FLAG or llm_client.IS_STOPPED:
                print("🛑 检测到停止指令")
                break
            if chunk is None: continue
            bot_response = chunk
            clean_history[-1]["content"] = str(bot_response)
            yield (clean_history, gr.update(), False, "")

        clean_history[-1]["content"] = str(bot_response)
        yield (clean_history, gr.update(), False, "")
    except Exception as e:
        clean_history[-1]["content"] = f"【前端报错】：{str(e)}"
        yield (clean_history, gr.update(), False, "")


# ==============================================================================
# 7. 本地历史记录逻辑
# ==============================================================================
def get_history_names():
    if not os.path.exists(CHAT_HISTORY_DIR): return []
    return [f[:-5] for f in os.listdir(CHAT_HISTORY_DIR) if f.endswith('.json')]


def start_new_chat(current_history, is_really_chatting):
    if is_really_chatting and current_history and len(current_history) > 0:
        first_msg = current_history[0].get("content", "")
        if isinstance(first_msg, list):
            first_msg = "".join([item.get("text", "") for item in first_msg if isinstance(item, dict)])
        elif not isinstance(first_msg, str):
            first_msg = str(first_msg)

        first_msg = first_msg.split("\n📎")[0].strip()
        chat_name = first_msg[:15] if first_msg else f"对话_{datetime.datetime.now().strftime('%H%M%S')}"
        safe_name = re.sub(r'[\\/:*?"<>|]', '_', chat_name)
        filepath = os.path.join(CHAT_HISTORY_DIR, f"{safe_name}.json")
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(current_history, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    new_choices = get_history_names()
    show_container = gr.update(visible=True) if len(new_choices) > 0 else gr.update(visible=False)
    return [], "", False, gr.update(choices=new_choices, value=None), show_container, False


def load_history(selected_chat):
    if selected_chat:
        filepath = os.path.join(CHAT_HISTORY_DIR, f"{selected_chat}.json")
        if os.path.exists(filepath):
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
    return gr.update()


def delete_history(selected_chat):
    if selected_chat:
        filepath = os.path.join(CHAT_HISTORY_DIR, f"{selected_chat}.json")
        if os.path.exists(filepath):
            os.remove(filepath)
    new_choices = get_history_names()
    show_container = gr.update(visible=True) if len(new_choices) > 0 else gr.update(visible=False)
    return gr.update(choices=new_choices, value=None), show_container, []


# ==============================================================================
# 8. 创建 Gradio 页面
# ==============================================================================
custom_css = """
/* 强制历史记录列表变高一点，超过就滚动 */
.custom-scroll {
    max-height: 240px !important;
    overflow-y: auto !important;
    padding-right: 8px;
}

/* 保证每个选项里面的文字不会因为宽度不够而折行 */
.custom-scroll label {
    white-space: nowrap !important; 
    overflow: hidden !important;
    text-overflow: ellipsis !important;
    width: 100% !important;
}

/* 美化滚动条 */
.custom-scroll::-webkit-scrollbar {
    width: 5px !important; 
}
.custom-scroll::-webkit-scrollbar-thumb {
    background-color: rgba(150, 150, 150, 0.4) !important;
    border-radius: 10px !important;
}
.custom-scroll::-webkit-scrollbar-thumb:hover {
    background-color: rgba(150, 150, 150, 0.8) !important;
}
.custom-scroll::-webkit-scrollbar-track {
    background: transparent !important;
}

/* ===== 相关图片：响应式卡片网格（src/image_answer.py 输出） ===== */
.xg-gallery {
    margin: 14px 0 2px;
    padding: 12px;
    border: 1px solid var(--border-color-primary, #e5e7eb);
    border-radius: 14px;
    background: var(--background-fill-secondary, #f8fafc);
    box-sizing: border-box;
    max-width: 760px;
}

.xg-gallery-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 10px;
}

.xg-gallery-title {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    font-size: 14px;
    font-weight: 650;
    color: var(--body-text-color, #1f2937);
    letter-spacing: .2px;
}

.xg-gallery-mark {
    display: inline-block;
    width: 4px;
    height: 15px;
    border-radius: 2px;
    background: linear-gradient(180deg, #2563eb, #38bdf8);
}

.xg-gallery-count {
    padding: 1px 8px;
    border-radius: 999px;
    background: rgba(59, 130, 246, .08);
    color: var(--body-text-color-subdued, #64748b);
    font-size: 12px;
    font-weight: 500;
}

.xg-gallery-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 10px;
    align-items: stretch;
}

.xg-gallery-card {
    min-width: 0;
    margin: 0 !important;
    padding: 0 !important;
    overflow: hidden;
    border: 1px solid rgba(148, 163, 184, .22) !important;
    border-radius: 11px !important;
    background: var(--background-fill-primary, #ffffff) !important;
    box-shadow: 0 1px 2px rgba(15, 23, 42, .04), 0 4px 14px rgba(15, 23, 42, .05);
    transition: transform .2s ease, box-shadow .2s ease;
}

.xg-gallery-card:hover {
    transform: translateY(-2px);
    box-shadow: 0 6px 20px rgba(15, 23, 42, .12);
}

.xg-gallery-media {
    position: relative;
    width: 100%;
    aspect-ratio: 4 / 3;
    overflow: hidden;
    background: #eef2f7;
}

/* 覆盖 Gradio 对聊天区图片的通用样式，保证画幅一致 */
.xg-gallery-media img {
    display: block !important;
    width: 100% !important;
    height: 100% !important;
    max-width: 100% !important;
    max-height: 100% !important;
    margin: 0 !important;
    padding: 0 !important;
    border: 0 !important;
    border-radius: 0 !important;
    object-fit: cover;
    object-position: center;
    background: #eef2f7;
}

/* 竖图完整展示，不裁主体 */
.xg-gallery-media.is-portrait img {
    object-fit: contain;
}

.xg-gallery-cap {
    display: flex;
    flex-direction: column;
    gap: 3px;
    margin: 0 !important;
    padding: 8px 10px 9px;
    line-height: 1.35;
    text-align: left;
}

.xg-gallery-spot {
    display: block;
    overflow: hidden;
    color: var(--body-text-color, #1f2937);
    font-size: 12.5px;
    font-weight: 600;
    white-space: nowrap;
    text-overflow: ellipsis;
}

.xg-gallery-meta {
    display: block;
    overflow: hidden;
    color: var(--body-text-color-subdued, #64748b);
    font-size: 11px;
    white-space: nowrap;
    text-overflow: ellipsis;
}

.xg-gallery-note {
    margin-top: 8px;
    color: var(--body-text-color-subdued, #94a3b8);
    font-size: 10.5px;
    line-height: 1.3;
}

@media (max-width: 760px) {
    .xg-gallery-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}

@media (max-width: 430px) {
    .xg-gallery { padding: 10px; }
    .xg-gallery-grid { grid-template-columns: 1fr; }
}
"""

# 🌟 css 传纯 CSS（不带 <style> 标签），Gradio 6 里通过 launch() 注入，只此一处
with gr.Blocks(title="Campus Copilot") as demo:
    stop_state = gr.State(False)

    with gr.Sidebar(label="设置", open=True, elem_classes=["custom-sidebar"]):
        is_typing = gr.State(False)
        initial_history = get_history_names()
        new_chat_btn = gr.Button("➕ 开启新对话", variant="primary")
        gr.Markdown("---")
        with gr.Column(visible=(len(initial_history) > 0)) as history_container:
            gr.Markdown("### 🗂️ 历史对话")

            # 🌟 用一个 Column 把 Radio 包起来，限制高度
            with gr.Column(elem_classes=["custom-scroll"], scale=1):
                history_list = gr.Radio(
                    choices=initial_history,
                    label=None,
                    show_label=False,
                    interactive=True,
                    elem_classes=["custom-scroll"],
                    # 🌟 核心魔法：利用 css 属性强制取消内部的 grid 布局
                    elem_id="history-list"
                )

            delete_chat_btn = gr.Button("🗑️ 删除选中对话", variant="stop", size="sm")
            gr.Markdown("---")

        gr.HTML("""
        <div style="margin-bottom:15px;">
            <label style="font-size:0.9rem; font-weight:bold; color:var(--body-text-color-subdued); margin-bottom:5px; display:block;">🎨 界面外观模式</label>
            <select onchange="
                let mode = this.value;
                if (mode === 'dark') { document.body.classList.add('dark'); document.documentElement.style.colorScheme = 'dark'; } 
                else if (mode === 'light') { document.body.classList.remove('dark'); document.documentElement.style.colorScheme = 'light'; } 
                else { document.body.classList.remove('dark'); document.documentElement.style.colorScheme = ''; }
            " style="width:100%; background:var(--button-secondary-background-fill); color:var(--button-secondary-text-color); border:1px solid var(--border-color-primary); padding:8px 10px; border-radius:8px; cursor:pointer; font-weight:bold; font-size:0.9rem; outline:none;">
                <option value="auto" selected>🖥️ 跟随系统</option>
                <option value="light">☀️ 亮色模式</option>
                <option value="dark">🌙 暗色模式</option>
            </select>
        </div>
        """)

        gr.Markdown("### 🌤️ 今日天气")
        weather_box = gr.HTML(value=render_sidebar_weather())
        # 🌟 每 10 分钟自动刷新一次天气，避免挂一天还是启动时的旧数据
        gr.Timer(600).tick(fn=render_sidebar_weather, outputs=[weather_box])

        with gr.Accordion("⚙️ 助手与大模型配置", open=False):
            model_dropdown = gr.Dropdown(choices=["qwen-flash", "qwen-plus"], value="qwen-flash",
                                         label="选择大模型")

        with gr.Accordion("🗺️ 西安 3D 导览", open=False):
            gr.HTML(
                f'<a href="http://127.0.0.1:{GUIDE_PORT}" target="_blank" style="display:block;text-align:center;padding:12px;background:var(--button-primary-background-fill);color:var(--button-primary-text-color);text-decoration:none;border-radius:8px;font-weight:bold;">🗺️ 打开西安 3D 地图</a>')

        # 🧭 创新点三：智能行程规划（画像 → 关联 → 预算 → 动态调整）
        build_planner_panel(guide_port=GUIDE_PORT)

        # 🌟 待办清单 (调用 skills_to_do_list)
        with gr.Accordion("📝 我的行程待办", open=False):
            todo_state = gr.State(["去大雁塔看喷泉", "吃正宗的羊肉泡馍", "打卡陕西历史博物馆"])
            todo_list = gr.CheckboxGroup(choices=["去大雁塔看喷泉", "吃正宗的羊肉泡馍", "打卡陕西历史博物馆"], value=[],
                                         label="勾选即完成", interactive=True)
            with gr.Row():
                new_task = gr.Textbox(show_label=False, placeholder="添加新计划...", container=False, scale=4)
                add_task_btn = gr.Button("➕ 添加", scale=1, variant="secondary")


            def ui_add_todo(task, state):
                new_state = add_todo_item(task, state)
                return gr.update(choices=new_state, value=[]), "", new_state


            def ui_complete_todo(checked, state):
                new_state = complete_todo_item(checked, state)
                return gr.update(choices=new_state, value=[]), new_state


            new_task.submit(ui_add_todo, inputs=[new_task, todo_state], outputs=[todo_list, new_task, todo_state])
            add_task_btn.click(ui_add_todo, inputs=[new_task, todo_state], outputs=[todo_list, new_task, todo_state])
            todo_list.change(ui_complete_todo, inputs=[todo_list, todo_state], outputs=[todo_list, todo_state])

        # 🌟 旅游账本 (调用 skills_account_book)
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
                export_btn = gr.DownloadButton("📥 导出账单", variant="primary", size="sm")
            ledger_display = gr.Textbox(show_label=False, lines=3, interactive=False, container=False,
                                        placeholder="暂无消费记录")


            def ui_add_expense(amount, note, current_ledger, current_total):
                new_ledger, new_total, record = add_expense_item(amount, note, current_ledger, current_total)
                new_html = f"<div style='text-align:center; color:#e74c3c; font-size:1.2rem; font-weight:bold;'>总支出: ¥ {new_total:.2f}</div>"
                return new_ledger, new_total, new_html, "\n".join(new_ledger), None, ""


            def ui_clear_ledger():
                return [], 0.0, "<div style='text-align:center; color:#e74c3c; font-size:1.2rem; font-weight:bold;'>总支出: ¥ 0.00</div>", ""


            add_expense_btn.click(ui_add_expense, inputs=[expense_amt, expense_note, ledger_state, total_expense],
                                  outputs=[ledger_state, total_expense, total_display, ledger_display, expense_amt,
                                           expense_note])
            clear_ledger_btn.click(ui_clear_ledger, inputs=None,
                                   outputs=[ledger_state, total_expense, total_display, ledger_display])
            export_btn.click(fn=export_ledger_to_csv, inputs=[ledger_state, total_expense], outputs=[export_btn])

    # ---------------- 右侧主聊天区域 ----------------
    gr.Markdown("# 🎓 大学生 AI 私人助手")
    gr.Markdown("面向大学生的西安旅游智能问答与行程助手")
    chatbot = gr.Chatbot(label="聊天记录", height=500, sanitize_html=False)
    msg_box = gr.Textbox(show_label=False, placeholder="输入你的问题...（按 Enter 发送）", container=True, lines=1)

    with gr.Row():
        send_btn = gr.Button("发送", variant="primary", scale=1)
        stop_btn = gr.Button("🛑 停止生成", variant="stop", scale=1)
        with gr.Column(scale=3):
            with gr.Accordion("📎 上传文档或图片？点此展开", open=False):
                extra_files = gr.File(label="支持多选",
                                      file_types=[".pdf", ".docx", ".txt", ".jpg", ".jpeg", ".png", ".webp"],
                                      file_count="multiple", type="filepath", height=100)

    # ---------------- 事件绑定 ----------------
    send_event = send_btn.click(respond, inputs=[msg_box, chatbot, model_dropdown, extra_files, stop_state],
                                outputs=[chatbot, extra_files, stop_state, msg_box])
    submit_event = msg_box.submit(respond, inputs=[msg_box, chatbot, model_dropdown, extra_files, stop_state],
                                  outputs=[chatbot, extra_files, stop_state, msg_box])

    send_event.then(lambda: True, inputs=None, outputs=[is_typing])
    submit_event.then(lambda: True, inputs=None, outputs=[is_typing])

    new_chat_btn.click(start_new_chat, inputs=[chatbot, is_typing],
                       outputs=[chatbot, msg_box, stop_state, history_list, history_container, is_typing])
    history_list.change(load_history, inputs=[history_list], outputs=[chatbot]).then(lambda: False, inputs=None,
                                                                                     outputs=[is_typing])
    delete_chat_btn.click(delete_history, inputs=[history_list], outputs=[history_list, history_container, chatbot])


    def trigger_stop():
        global STOP_GENERATION_FLAG
        STOP_GENERATION_FLAG = True
        llm_client.IS_STOPPED = True
        return True


    stop_btn.click(fn=trigger_stop, inputs=None, outputs=[stop_state], queue=False)


# ==============================================================================
# 9. 启动 3D 地图静态服务与主程序
# ==============================================================================
def start_static_server():
    static_dir = os.path.join(APP_DIR, "xian-guide")
    if not os.path.exists(static_dir):
        print("⚠️ 找不到 xian-guide 文件夹！")
        return
    Handler = partial(GuideHandler, directory=static_dir)
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    # 只监听本机回环地址，避免局域网内他人蹭用 /api/ask 消耗 API Key
    try:
        httpd = socketserver.ThreadingTCPServer(("127.0.0.1", GUIDE_PORT), Handler)
        httpd.daemon_threads = True
        print(f"✅ 3D 导览独立服务已启动：http://127.0.0.1:{GUIDE_PORT}")
        httpd.serve_forever()
    except OSError as e:
        print(f"⚠️ 3D 导览服务启动失败（端口 {GUIDE_PORT} 被占用）：{e}")


if __name__ == "__main__":
    print("=" * 60)
    print("🎓 大学生 AI 私人助手正在启动...")
    print("=" * 60)
    threading.Thread(target=start_static_server, daemon=True).start()
    favicon_file = os.path.join(APP_DIR, "Campus_Copilot.png")
    if not os.path.exists(favicon_file): favicon_file = None
    demo.queue(default_concurrency_limit=10)
    demo.launch(
        server_name="127.0.0.1",
        server_port=7860,
        share=False,
        show_error=True,
        favicon_path=favicon_file,
        theme=gr.themes.Soft(),
        css=custom_css  # 🌟 纯 CSS，Gradio 6 在 launch() 注入
    )
