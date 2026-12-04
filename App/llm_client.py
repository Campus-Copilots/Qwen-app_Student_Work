import os
import sys
import dashscope
from http import HTTPStatus
import base64
import pypdf
import docx
from skills import get_weather_text_for_llm

# 🌟 全局停止标志位，默认 False
IS_STOPPED = False

# 把项目根目录加入导入路径，以便使用 src/ 下的检索模块
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.append(_PROJECT_ROOT)

# 尝试导入知识库检索模块；路径不对时被保护，不影响纯对话和文档解析
try:
    from src.vector_retriever import search_faq_vector   # 向量检索
    from src.retriever import search_knowledge           # 关键词分词兜底
    RAG_ENABLED = True
except ImportError as e:
    print(f"⚠️ 警告: 未找到 RAG 检索模块，仅使用纯文本和文档解析功能。原因: {e}")
    RAG_ENABLED = False


def extract_text_from_file(file_path):
    """从文档中提取纯文本"""
    ext = os.path.splitext(file_path)[1].lower()
    text = ""
    try:
        if ext == '.pdf':
            reader = pypdf.PdfReader(file_path)
            for page in reader.pages:
                extracted = page.extract_text()
                if extracted:
                    text += extracted + "\n"
        elif ext in ['.docx', '.doc']:
            doc = docx.Document(file_path)
            for para in doc.paragraphs:
                if para.text:
                    text += para.text + "\n"
        elif ext == '.txt':
            with open(file_path, 'r', encoding='utf-8') as f:
                text = f.read()
    except Exception as e:
        print(f"【文件解析失败】: {str(e)}")
        return ""
    return text[:5000] if text else ""


def _retrieve_faq_text(query, top_k=3):
    """向量检索优先，关键词检索兜底；把命中的资料拼成可直接入 Prompt 的文本。"""
    docs = []
    try:
        docs = search_faq_vector(query, top_k=top_k)
    except Exception as e:
        print(f"[vector] 检索失败: {e}")

    if not docs:
        try:
            docs = search_knowledge(query, top_k=top_k)
        except Exception as e:
            print(f"[keyword] 检索失败: {e}")

    if not docs:
        return ""

    blocks = []
    for i, doc in enumerate(docs, 1):
        q = doc.get("question") or doc.get("问题") or ""
        a = doc.get("answer") or doc.get("答案（基于真实帖子的总结）") or ""
        blocks.append(f"【资料 {i}】问题：{q}\n参考回答：{a}")
    return "\n\n".join(blocks)


def generate_reply(message, history, model_choice, api_key):
    try:
        if not api_key:
            yield "【错误】API Key 为空！"
            return

        dashscope.api_key = api_key

        has_image = False
        user_text = ""
        image_base64 = ""
        doc_text = ""

        # 1. 解析多文件与多模态
        if isinstance(message, dict):
            user_text = message.get("text", "")
            files = message.get("files", [])

            if files:
                processed_files = set()
                total_doc_length = 0
                MAX_CHARS = 10000  # 多文件总字数限制

                for file_obj in files:
                    file_path = file_obj.name if hasattr(file_obj, 'name') else str(file_obj)
                    if file_path in processed_files:
                        continue
                    processed_files.add(file_path)

                    ext = os.path.splitext(file_path)[1].lower()

                    # 图片
                    if ext in ['.jpg', '.jpeg', '.png', '.webp']:
                        if not has_image:
                            has_image = True
                            with open(file_path, "rb") as image_file:
                                image_base64 = base64.b64encode(image_file.read()).decode('utf-8')

                    # 文档
                    elif ext in ['.pdf', '.docx', '.doc', '.txt']:
                        if total_doc_length >= MAX_CHARS:
                            continue
                        extracted = extract_text_from_file(file_path)
                        if extracted:
                            allowed = MAX_CHARS - total_doc_length
                            if len(extracted) > allowed:
                                extracted = extracted[:allowed] + "...(截断)"
                            doc_text += f"\n--- 文件 {os.path.basename(file_path)} 内容 ---\n{extracted}\n"
                            total_doc_length += len(extracted)
                            print(f"✅ 成功读取文档: {os.path.basename(file_path)}")
        else:
            user_text = message

        # 2. 多模态强制切换模型
        actual_model = model_choice
        if has_image:
            actual_model = "qwen3-vl-plus"
            print(f"⚠️ 检测到图片，强制切换为 {actual_model}")

        # 3. 查知识库（RAG）：纯文本问题才检索，检索失败不影响主流程
        rag_context = ""
        if RAG_ENABLED and user_text:
            rag_context = _retrieve_faq_text(user_text)
            if rag_context:
                print(f"[RAG]本次注入知识库素材：\n{rag_context}\n")

        # 4. 查天气
        weather_info = ""
        if not has_image and not doc_text and any(k in user_text for k in ["天气", "下雨", "气温"]):
            weather_info = get_weather_text_for_llm("西安市")

        # 5. 构建 System Prompt
        system_prompt = (
            "你是一个专业的大学生旅行助手，面向大学生出行规划。"
            "请仔细阅读用户提供的信息，给出清晰、实用、贴近真实的回答。\n\n"
            "回答时可结合以下信息维度，根据用户的问题灵活取舍：哪些展开讲、"
            "哪些一笔带过、按什么顺序，都由问题决定，不要套用固定模板：\n"
            "- 天气与体感、穿衣提醒；\n"
            "- 怎么到达、市内交通与出行方式；\n"
            "- 景点票价、开放时间与预约注意；\n"
            "- 景区内推荐项目、游玩节奏与建议时长；\n"
            "- 常见坑点与避坑提醒；\n"
            "- 本地美食、特色小吃与拍照取景机位；\n"
            "- 按游玩天数安排日常吃住与大致预算。\n\n"
            "只覆盖和当前问题相关的维度，无关内容不必硬凑；回答自然连贯即可。"
        )

        if rag_context:
            system_prompt += f"\n\n【知识库参考素材】：{rag_context}\n请优先依据以上真实素材回答；素材里没有的信息不要编造，也不要照搬原文。"
        if doc_text:
            system_prompt += f"\n\n【用户上传的文档】：{doc_text}"
        if weather_info:
            system_prompt += f"\n\n【实时天气】：{weather_info}"
        if has_image:
            system_prompt += "\n\n【重要提示】：用户上传了图片，请结合图片内容进行回答。"

        # 6. 组装 Messages
        messages = [{'role': 'system', 'content': system_prompt}]
        for item in history:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                p_user = item[0] if isinstance(item[0], str) else item[0].get("content", "")
                p_bot = item[1] if isinstance(item[1], str) else item[1].get("content", "")
                if p_user:
                    messages.append({'role': 'user', 'content': p_user})
                if p_bot:
                    messages.append({'role': 'assistant', 'content': p_bot})

        if has_image:
            messages.append(
                {'role': 'user', 'content': [
                    {'image': f"data:image/jpeg;base64,{image_base64}"},
                    {'text': user_text}
                ]})
        else:
            messages.append({'role': 'user', 'content': user_text})

        # 7. 调用 API
        if has_image:
            responses = dashscope.MultiModalConversation.call(
                model=actual_model, messages=messages, stream=True, incremental_output=True
            )
        else:
            responses = dashscope.Generation.call(
                model=actual_model, messages=messages, result_format='message',
                stream=True, incremental_output=True
            )

        # 8. 流式解析
        partial_response = ""
        for response in responses:
            # 🌟 每次要处理数据前，先检查全局电闸
            if IS_STOPPED:
                print("🛑 收到停止指令，已终止 API 数据流输出！")
                break

            if response.status_code != HTTPStatus.OK:
                yield f"【API报错】{response.code} - {response.message}"
                break
            if has_image:
                try:
                    content_list = response.output.choices[0].message.content
                    chunk = content_list[0].get("text", "") if isinstance(content_list, list) and content_list else ""
                except Exception:
                    chunk = ""
            else:
                chunk = response.output.choices[0].message.content

            if chunk:
                partial_response += chunk
                yield partial_response

    except Exception as e:
        yield f"【代码运行异常】: {str(e)}"