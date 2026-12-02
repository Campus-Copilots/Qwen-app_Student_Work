import gradio as gr
import os
from dotenv import load_dotenv

from skills import get_weather_data
from llm_client import generate_reply

load_dotenv()
MY_API_KEY = os.getenv("DASHSCOPE_API_KEY")


def render_sidebar_weather(city_name="西安市", city_code="101110101"):
    current_temp, high, low, weather_type = get_weather_data(city_code)
    if current_temp is None:
        return f"<div style='color: red; font-size: 0.9rem; padding: 10px;'>⚠️ {city_name} 天气获取失败</div>"
    temp_clean = str(current_temp).replace("°C", "").replace("℃", "")
    icon = "🌤️"
    if "晴" in weather_type:
        icon = "☀️"
    elif "雨" in weather_type:
        icon = "🌧️"
    elif "阴" in weather_type or "云" in weather_type:
        icon = "☁️"
    return f"""
    <div style="display: flex; flex-direction: column; align-items: center; justify-content: center;
        background: white; padding: 15px; border-radius: 10px; box-shadow: 0 2px 6px rgba(0,0,0,0.08);
        font-family: Arial, sans-serif; width: 100%; box-sizing: border-box; margin-top: 15px; margin-bottom: 15px;">
        <div style="font-size: 3rem; margin-bottom: 5px;">{icon}</div>
        <div style="font-size: 1.1rem; font-weight: bold; color: #333; margin-bottom: 5px;">{city_name}</div>
        <div style="font-size: 2.2rem; font-weight: bold; color: #007bff; margin-bottom: 5px;">{temp_clean}°C</div>
        <div style="font-size: 0.9rem; color: #666; text-align: center;">{weather_type} | {low} ~ {high}</div>
    </div>
    """


def chat_interface(message, history, model_choice, uploaded_files):
    msg_dict = {"text": message, "files": []}
    if uploaded_files:
        for f in uploaded_files:
            msg_dict["files"].append(f.name if hasattr(f, 'name') else f)
    yield from generate_reply(msg_dict, history, model_choice, MY_API_KEY)


with gr.Blocks(title="Qwen 多模型助手") as demo:
    with gr.Sidebar(label="设置", open=True):
        gr.Markdown("### ⚙️ 助手配置")
        model_dropdown = gr.Dropdown(choices=["qwen-flash", "qwen-plus", "qwen-vl-max"], value="qwen-flash",
                                     label="选择大模型")
        gr.Markdown("### 🌤️ 今日天气")
        weather_component = gr.HTML(value=render_sidebar_weather())

    gr.Markdown("# 🎓 大学生 AI 私人助手")

    # 🌟 1. 去掉 type="messages"，用默认（元组格式）
    chatbot = gr.Chatbot(label="聊天记录", height=500)

    with gr.Row():
        with gr.Column(scale=8):
            msg_box = gr.Textbox(show_label=False, placeholder="输入你的问题... (支持上传 PDF/Word/图片)",
                                 container=False)
        with gr.Column(scale=2):
            file_upload = gr.File(label="上传参考文件",
                                  file_types=[".pdf", ".docx", ".doc", ".txt", ".jpg", ".jpeg", ".png"],
                                  file_count="multiple", type="filepath")

    submit_btn = gr.Button("发送", variant="primary")


    def respond(message, chat_history, model_choice, uploaded_files):
        if not message and not uploaded_files:
            return chat_history, ""

        display_msg = message
        if uploaded_files:
            display_msg += f"\n📎 [上传了 {len(uploaded_files)} 个附件]"

        # 1. 转换为极其纯净的字典格式
        clean_history = []
        for msg in chat_history:
            if isinstance(msg, dict) and "role" in msg:
                clean_history.append(msg)
            elif isinstance(msg, (list, tuple)) and len(msg) == 2:
                clean_history.append({"role": "user", "content": str(msg[0])})
                clean_history.append({"role": "assistant", "content": str(msg[1] or "")})

        # 2. 追加新消息
        clean_history.append({"role": "user", "content": display_msg})
        clean_history.append({"role": "assistant", "content": ""})

        # 初始状态直接抛出
        yield clean_history, ""

        history_for_llm = clean_history[:-2]

        bot_response = ""
        try:
            for chunk in chat_interface(message, history_for_llm, model_choice, uploaded_files):
                if chunk is None:
                    continue
                bot_response = chunk

                # 🌟 核心保护：每次更新前，死死盯住列表长度，绝不越界
                if len(clean_history) >= 2:
                    clean_history[-1]["content"] = bot_response
                yield clean_history, ""

        except Exception as e:
            if len(clean_history) >= 2:
                clean_history[-1]["content"] = f"【前端报错】: {str(e)}"
            yield clean_history, ""


    msg_box.submit(respond, [msg_box, chatbot, model_dropdown, file_upload], [chatbot, msg_box])
    submit_btn.click(respond, [msg_box, chatbot, model_dropdown, file_upload], [chatbot, msg_box])

if __name__ == "__main__":
    demo.launch(share=False)