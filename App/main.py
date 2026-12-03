import gradio as gr
import os
import sys
from dotenv import load_dotenv
from fastapi.staticfiles import StaticFiles  # 引入 FastAPI 静态文件服务

from skills import get_weather_data
from llm_client import generate_reply

import threading
import http.server
import socketserver
from functools import partial

# 定位项目根目录（main.py 在 App/ 下，上一级就是根）
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(_PROJECT_ROOT)  # 把工作目录切到项目根
sys.path.insert(0, _PROJECT_ROOT)

load_dotenv()
MY_API_KEY = os.getenv("DASHSCOPE_API_KEY")


def render_sidebar_weather(city_name="西安市", city_code="101110101"):
    current_temp, high, low, weather_type = get_weather_data(city_code)
    if current_temp is None: return "天气获取失败"
    temp_clean = str(current_temp).replace("°C", "").replace("℃", "")
    icon = "☀️" if "晴" in weather_type else "🌧️" if "雨" in weather_type else "☁️"
    return f"""<div style="text-align:center; padding:10px; background:white; border-radius:10px;">
    <div style="font-size:2rem;">{icon}</div><div><b>{city_name}</b> {temp_clean}°C</div>
    <div style="font-size:0.8rem; color:gray;">{weather_type} | {low}~{high}</div></div>"""


def chat_interface(message, history, model_choice, uploaded_files):
    msg_dict = {"text": message, "files": []}
    if uploaded_files:
        for f in uploaded_files:
            msg_dict["files"].append(f.name if hasattr(f, 'name') else f)
    yield from generate_reply(msg_dict, history, model_choice, MY_API_KEY)


# ==========================================
# UI 布局
# ==========================================
with gr.Blocks(title="Campus Copilot") as demo:
    # 🌟 合并为一个完整的侧边栏
    with gr.Sidebar(label="设置", open=True):
        gr.Markdown("### ⚙️ 助手配置")
        model_dropdown = gr.Dropdown(choices=["qwen-flash", "qwen-plus", "qwen-vl-max"], value="qwen-flash",
                                     label="选择大模型")

        gr.Markdown("### 🌤️ 今日天气")
        gr.HTML(value=render_sidebar_weather())

        gr.Markdown("### 🗺️ 西安 3D 导览")
        gr.HTML('''
            <a href="http://127.0.0.1:8080" target="_blank" style="display: inline-block; padding: 10px 20px; background-color: #007bff; color: white; text-decoration: none; border-radius: 5px; font-weight: bold; text-align: center; width: 100%; box-sizing: border-box;">
                打开 3D 地图
            </a>
        ''')

    # 2. 右侧主区域
    gr.Markdown("# 🎓 大学生 AI 私人助手")

    # 3. 聊天框
    chatbot = gr.Chatbot(label="聊天记录", height=500)

    # 4. 输入区
    msg_box = gr.MultimodalTextbox(
        show_label=False,
        file_types=[".pdf", ".docx", ".doc", ".txt", ".jpg", ".jpeg", ".png"],
        placeholder="输入你的问题... (点击左侧回形针上传)",
        container=False
    )

    # 5. 多文件补充折叠区
    with gr.Accordion("➕ 需要上传多个文件？点此展开", open=False):
        extra_files = gr.File(
            label="补充上传文档或图片 (支持多选)",
            file_types=[".pdf", ".docx", ".doc", ".txt", ".jpg", ".jpeg", ".png"],
            file_count="multiple",
            type="filepath"
        )


    # 6. 响应逻辑
    def respond(multimodal_msg, chat_history, model_choice, extra_uploaded_files):
        if not multimodal_msg and not extra_uploaded_files:
            return chat_history, {"text": "", "files": []}, None

        user_text = ""
        files_from_clip = []
        if multimodal_msg:
            user_text = multimodal_msg.get("text", "")
            files_from_clip = multimodal_msg.get("files", [])

        all_files = list(files_from_clip)
        if extra_uploaded_files:
            all_files.extend(extra_uploaded_files)

        display_msg = user_text
        if all_files:
            display_msg += f"\n📎 [共上传了 {len(all_files)} 个附件]"

        chat_history.append({"role": "user", "content": display_msg})
        chat_history.append({"role": "assistant", "content": ""})

        yield chat_history, {"text": "", "files": []}, None

        history_for_llm = chat_history[:-2]

        bot_response = ""
        try:
            file_paths = []
            for f in all_files:
                file_paths.append(f.name if hasattr(f, 'name') else str(f))

            for chunk in chat_interface(user_text, history_for_llm, model_choice, file_paths):
                if chunk is None: continue
                bot_response = chunk

                if len(chat_history) > 0:
                    chat_history[-1]["content"] = bot_response
                yield chat_history, {"text": "", "files": []}, None

        except Exception as e:
            if len(chat_history) > 0:
                chat_history[-1]["content"] = f"【前端报错】: {str(e)}"
            yield chat_history, {"text": "", "files": []}, None


    msg_box.submit(
        respond,
        inputs=[msg_box, chatbot, model_dropdown, extra_files],
        outputs=[chatbot, msg_box, extra_files]
    )

if __name__ == "__main__":
    # 🌟 1. 在后台悄悄启动一个 8080 端口的本地服务器
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    static_dir = os.path.join(APP_DIR, "xian-guide")

    if os.path.exists(static_dir):
        # 🌟 升级版：自动寻找可用端口，防止组员电脑端口冲突
        def start_static_server():
            os.chdir(static_dir)
            Handler = partial(http.server.SimpleHTTPRequestHandler, directory=static_dir)
            socketserver.TCPServer.allow_reuse_address = True

            # 从 8080 开始尝试，如果被占用就试 8081, 8082...
            port = 8080
            while port <= 8090:
                try:
                    httpd = socketserver.TCPServer(("", port), Handler)
                    print(f"✅ 3D 导览独立服务已启动: http://127.0.0.1:{port}")
                    httpd.serve_forever()
                    break  # 如果启动成功，就跳出循环
                except OSError:
                    port += 1  # 端口被占，换下一个


        # 开启后台线程
        threading.Thread(target=start_static_server, daemon=True).start()
    else:
        print("⚠️ 找不到 xian-guide 文件夹！")

    # 🌟 2. 正常启动 Gradio 主程序
    # 修复图标路径：强制使用绝对路径
    favicon_file = os.path.join(APP_DIR, "Campus_Copilot.png")
    if not os.path.exists(favicon_file):
        favicon_file = None
        print("⚠️ 没找到 Campus_Copilot.png 图标")

    demo.launch(
        share=False,
        show_error=True,
        favicon_path=favicon_file
    )