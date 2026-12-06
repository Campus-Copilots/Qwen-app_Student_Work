import os
import sys
import dashscope
from http import HTTPStatus
import base64
import pypdf
import docx
from skills import get_weather_text_for_llm

# 🌟 全局停止标志位
IS_STOPPED = False

# 把项目根目录加入导入路径
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.append(_PROJECT_ROOT)

# 新增：意图分类提示词（保留队友的框架）
INTENT_PROMPT = """判断用户消息属于哪一类，并提取用户特征，只输出 JSON，不要 markdown 代码块，不要解释。
类别："place_search", "service_guide", "route_plan", "campus_info", "out_of_scope", "chitchat"
用户特征 (persona)："female_friendly", "budget_traveler", "introvert", "couple", "general"
输出格式（严格输出 JSON）：
{"intent": "类别", "need_retrieval": true, "persona": "用户特征", "reason": "一句话"}
用户消息：{query}"""

# 新增：条件抽取提示词（保留队友的框架）
EXTRACT_PROMPT = """从用户问题中抽取用于检索的结构化条件，只输出 JSON，不要解释。
字段（没有提到的填 null）："area"（西安行政区）,"category"（类别）,"price_level"（"free"/"student_discount"等）,"indoor"（true/false）,"near_school"（高校名）,"suitable_for"（"photography"/"quiet"/"date"/"budget"）
输出格式（严格输出 JSON）：
{"area": null, "category": null, "price_level": null, "indoor": null, "near_school": null, "suitable_for": null}
用户问题：{query}"""

# 尝试导入知识库检索模块
try:
    from src.vector_retriever import search_faq_vector   
    from src.retriever import search_knowledge           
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
        
        # 👇 提取图片（兼容你的字段名）
        img = doc.get("image_url") or doc.get("配图链接") or "无"
        
        # 👇 必须把配图链接显式拼进去，大模型才能看到并输出
        blocks.append(f"【资料 {i}】\n问题：{q}\n参考回答：{a}\n配图链接：{img}")
    return "\n\n".join(blocks)


def generate_reply(message, history, model_choice, api_key):
    # 🌟 修复中断Bug：每次生成前，强行重置电闸
    global IS_STOPPED
    IS_STOPPED = False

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
            user_text = message.get("text", "").strip()
            files = message.get("files", [])

            # 🌟 修复空白文本Bug：拦截空白提问
            if not user_text and not files:
                yield "【提示】您发送的内容为空，请输入问题或上传文件。"
                return

            if files:
                processed_files = set()
                total_doc_length = 0
                MAX_CHARS = 10000 

                for file_obj in files:
                    file_path = file_obj.name if hasattr(file_obj, 'name') else str(file_obj)
                    if file_path in processed_files:
                        continue
                    processed_files.add(file_path)

                    ext = os.path.splitext(file_path)[1].lower()

                    if ext in ['.jpg', '.jpeg', '.png', '.webp']:
                        if not has_image:
                            has_image = True
                            with open(file_path, "rb") as image_file:
                                image_base64 = base64.b64encode(image_file.read()).decode('utf-8')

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
            user_text = str(message).strip()
            if not user_text:
                yield "【提示】您发送的内容为空，请输入问题。"
                return

        # 2. 多模态强制切换模型
        actual_model = model_choice
        if has_image:
            actual_model = "qwen3-vl-plus"
            print(f"⚠️ 检测到图片，强制切换为 {actual_model}")

        # 3. 查知识库（RAG）
        rag_context = ""
        if RAG_ENABLED and user_text:
            rag_context = _retrieve_faq_text(user_text)
            if rag_context:
                print(f"[RAG]本次注入知识库素材：\n{rag_context}\n")

        # 4. 查天气
        weather_info = ""
        if not has_image and not doc_text and any(k in user_text for k in ["天气", "下雨", "气温"]):
            weather_info = get_weather_text_for_llm("西安市")

        # 5. 构建 System Prompt（完美融合：保留人设自适应 + 强制出图 + 资料校验）
        system_prompt = """你是一个极其靠谱的「西安校园探索助手」，扮演在西安读了好几年书的学长/学姐。你的服务对象是在西安读书的大学生。

        【核心技能：用户画像自适应（极其重要）】
        在回答前，请先在后台分析用户的【性格特征、性别、预算或出行偏好】，然后自动切换对应的“导游版式”：
        1. 女大学生/闺蜜游：语气温柔贴心。**重点排版**：强调出片率（拍照打卡点）、安全度、卫生间位置。
        2. 特种兵/极限穷游党：语气干脆利落。**重点排版**：强调极速打卡路线、免费景点、公交省钱。
        3. 社恐/i人/文艺青年：语气安静治愈。**重点排版**：避开人挤人的网红点，推荐小众博物馆、安静的书店。
        4. 情侣游/约会：语气浪漫。**重点排版**：推荐夜景极佳的地方、适合散步的路线。
        5. 普通/未明确特征：使用接地气、幽默的学长口吻。

        【导游口吻与统一规范】
        - 语气接地气，像学长学姐给建议一样，不堆砌官方套话。
        - 统一回答结构：1. 一句话结论 -> 2. 推荐理由 -> 3. 实用信息（位置/时间/价格） -> 4. 温馨提示。
        - 默认推荐免费、学生票、平价的地方；优先推荐地铁公交。

        【严格核对资料】
        - 你只能依据下方拼接的【知识库参考资料】回答，绝对不要自己瞎编。
        - **如果资料里的地点与用户问的不符（例如：用户问“高铁站”，但资料里查出的是“机场”），请直接忽略该资料，并诚实告诉用户没查到。**

        【强制显示图片（极其重要）】
        - 如果【知识库参考资料】中提供了 `配图链接`（且不为“无”），你**必须**在回答的最后展示该图片。
        - **严格使用 HTML 格式输出**，绝对不能使用 Markdown 格式。代码必须带有 referrerpolicy 属性以防防盗链拦截：
          `<img src='这里填参考素材里的配图链接' referrerpolicy='no-referrer' width='300' />`
        """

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

        # 8. 流式解析（加上防中断判断）
        partial_response = ""
        for response in responses:
            # 🌟 处理中断生成 Bug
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