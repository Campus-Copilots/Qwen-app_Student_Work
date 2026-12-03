import gradio as gr
import os
import sys
from dotenv import load_dotenv

from skills import get_weather_data
from llm_client import generate_reply

# 定位项目根目录（main.py 在 App/ 下，上一级就是根）
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(_PROJECT_ROOT)          # 把工作目录切到项目根
sys.path.insert(0, _PROJECT_ROOT)

load_dotenv()
MY_API_KEY = os.getenv("DASHSCOPE_API_KEY")


def render_sidebar_weather(city_name="西安市", city_code="101110101"):
    # (保持你原来的代码不变)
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
    # 1. 侧边栏
    with gr.Sidebar(label="设置", open=True):
        gr.Markdown("### ⚙️ 助手配置")
        model_dropdown = gr.Dropdown(choices=["qwen-flash", "qwen-plus", "qwen-vl-max"], value="qwen-flash",
                                     label="选择大模型")
        gr.Markdown("### 🌤️ 今日天气")
        gr.HTML(value=render_sidebar_weather())

    # 2. 右侧主区域
    gr.Markdown("# 🎓 大学生 AI 私人助手")

    # 3. 聊天框（独立的，千万别缩进到下面的折叠框里）
    chatbot = gr.Chatbot(label="聊天记录", height=500)

    # 4. 输入区
    msg_box = gr.MultimodalTextbox(
        show_label=False,
        file_types=[".pdf", ".docx", ".doc", ".txt", ".jpg", ".jpeg", ".png"],
        placeholder="输入你的问题... (点击左侧回形针上传)",
        container=False
    )

    # 5. 多文件补充折叠区（在外面，不在聊天框里）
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
    demo.launch(share=False, show_error=True)