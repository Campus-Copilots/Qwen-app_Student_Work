import dashscope
from http import HTTPStatus
import base64
import os
from skills import get_weather_text_for_llm


def generate_reply(message, history, model_choice, api_key):
    """核心对话逻辑：负责调用 Qwen 模型（支持纯文本和多模态图片）"""
    try:
        if not api_key:
            yield "【错误】API Key 为空，请检查 .env 文件！"
            return

        dashscope.api_key = api_key

        # 🌟 1. 判断用户是否上传了图片
        has_image = False
        user_text = ""
        image_base64 = ""

        # Gradio 的多模态消息会变成一个包含 text 和 files 的字典
        if isinstance(message, dict):
            user_text = message.get("text", "")
            files = message.get("files", [])
            if files:
                has_image = True
                # 读取本地图片并转成 Base64
                with open(files[0], "rb") as image_file:
                    image_base64 = base64.b64encode(image_file.read()).decode('utf-8')
        else:
            user_text = message

        # 2. 强制模型切换（带图必须用 qwen-vl-max）
        actual_model = model_choice
        if has_image:
            actual_model = "qwen3-vl-plus"
            print(f"⚠️ 检测到图片，已强制切换至视觉模型：{actual_model}")

        # 3. 意图识别（只有纯文本才查天气）
        weather_info = ""
        if not has_image and any(keyword in user_text for keyword in ["天气", "下雨", "气温", "冷", "热"]):
            weather_info = get_weather_text_for_llm("西安市")

        # 4. 构建 System Prompt
        system_prompt = """你是一个专业的大学生旅游攻略助手。
        在回答涉及行程规划、路线安排等复杂问题时，请严格按照以下两个步骤输出：
        【第一步：思考推演】
        请先写出你的思考过程。分析用户的天数、预算、同行人员，推演怎么安排路线最合理（比如考虑交通时间、景点是否顺路）。
        【第二步：最终回答】
        基于你的思考，给出一份排版清晰、带分点符号的最终旅游攻略。
        （注意：如果是简单的问候或查天气，直接回答即可，不需要强制思考）"""
        if weather_info:
            system_prompt += f"\n【实时系统数据】：{weather_info}。请根据这个真实数据回答用户。"
        if has_image:
            system_prompt += "\n【重要】：用户上传了一张图片，请仔细观察图片内容，并结合用户的文字进行回答。"

        # 5. 构建 messages
        messages = [{'role': 'system', 'content': system_prompt}]

        # 拼接历史（兼容处理字典格式）
        for item in history:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                past_user = item[0] if isinstance(item[0], str) else item[0].get("text", "")
                past_bot = item[1] if isinstance(item[1], str) else item[1].get("text", "")
                if past_user: messages.append({'role': 'user', 'content': past_user})
                if past_bot: messages.append({'role': 'assistant', 'content': past_bot})

        # 6. 构建最后一条 User 消息
        if has_image:
            # 多模态格式：content 是一个列表
            content_list = [
                {'image': f"data:image/jpeg;base64,{image_base64}"},
                {'text': user_text}
            ]
            messages.append({'role': 'user', 'content': content_list})
        else:
            messages.append({'role': 'user', 'content': user_text})

        # 7. 根据是否有图，调用不同的 API 端点
        if has_image:
            responses = dashscope.MultiModalConversation.call(
                model=actual_model,
                messages=messages,
                stream=True,
                incremental_output=True
            )
        else:
            responses = dashscope.Generation.call(
                model=actual_model,
                messages=messages,
                result_format='message',
                stream=True,
                incremental_output=True
            )

        # 8. 解析返回结果
        partial_response = ""
        for response in responses:
            if response.status_code != HTTPStatus.OK:
                yield f"【API报错】状态码: {response.status_code} | 错误码: {response.code} | 错误信息: {response.message}"
                break

            # 🌟 核心修复：多模态和纯文本的解析逻辑区分开，并加异常保护
            if has_image:
                # 安全获取多模态返回的数据
                try:
                    content_list = response.output.choices[0].message.content
                    # 确保 content_list 是个列表，并且里面有东西
                    if isinstance(content_list, list) and len(content_list) > 0:
                        # 尝试从第一个元素中提取 text
                        if isinstance(content_list[0], dict) and "text" in content_list[0]:
                            chunk = content_list[0]["text"]
                        else:
                            chunk = ""
                    else:
                        chunk = ""
                except Exception as e:
                    chunk = ""
            else:
                # 纯文本的解析不变
                chunk = response.output.choices[0].message.content

            # 只有拿到了文字才拼接和输出
            if chunk:
                partial_response += chunk
                yield partial_response

    except Exception as e:
        yield f"【代码运行异常】: {str(e)}"