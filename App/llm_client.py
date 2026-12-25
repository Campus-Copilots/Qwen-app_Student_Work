import traceback
import os
import re
import sys
import base64
import mimetypes
import dashscope
import pypdf
import docx

from http import HTTPStatus


# =========================================================
# 1. 全局配置
# =========================================================

IS_STOPPED = False


_GALLERY_DIV_START = re.compile(
    r'<div\b[^>]*\bclass\s*=\s*(["\'])xg-gallery\1[^>]*>',
    re.IGNORECASE
)
_DIV_TAG = re.compile(r'</?div\b[^>]*>', re.IGNORECASE)


def strip_image_gallery_blocks(text: str) -> str:
    """删除系统配图卡片（xg-gallery）的整块 HTML。

    图片卡片只应出现在当前轮最终回复的末尾。如果只删除 <img>，会留下没有
    图片的卡片外壳；如果上一轮的卡片 HTML 被放进历史再传给模型，模型还可能
    复述这段外壳，导致后续回复出现空卡片。这里按 div 嵌套层级完整移除卡片。
    """
    if not text:
        return text
    parts = []
    pos = 0
    while True:
        match = _GALLERY_DIV_START.search(text, pos)
        if not match:
            break
        parts.append(text[pos:match.start()])
        depth = 1
        for tag in _DIV_TAG.finditer(text, match.end()):
            depth += -1 if tag.group(0).startswith("</") else 1
            if depth == 0:
                pos = tag.end()
                break
        else:
            pos = len(text)
            break
    parts.append(text[pos:])
    return "".join(parts)


def strip_model_images(text: str) -> str:
    """去掉模型自行输出的图片标签/Markdown 图片。

    配图只由 src.image_answer 的本地已审核图片库负责；旧 FAQ 链接和模型
    自行生成的图片链接都可能图文不符，不能留在最终回答里。
    """
    if not text:
        return text
    # 先在图片标签之前删除完整卡片：仅删除 <img> 会留下空的 gallery 卡片。
    text = strip_image_gallery_blocks(text)
    text = re.sub(r"<img\b[^>]*>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    # 清理删除图片后留下的连续空行（正文段落最多保留一个空行）
    return re.sub(r"\n{3,}", "\n\n", text).strip()

_PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)


# 天气模块单独加载，避免天气模块异常影响整个问答系统
try:
    from skills_weather import get_weather_text_for_llm
except Exception as e:
    get_weather_text_for_llm = None
    print(f"[Weather] 天气模块加载失败：{e}")


# =========================================================
# 2. 意图分类提示词
# =========================================================

INTENT_PROMPT = """
判断用户消息属于哪一类，并提取用户特征，只输出 JSON。

类别：
"place_search", "service_guide", "route_plan",
"campus_info", "out_of_scope", "chitchat"

用户特征：
"female_friendly", "budget_traveler",
"introvert", "couple", "general"

输出格式：
{
    "intent": "类别",
    "need_retrieval": true,
    "persona": "用户特征",
    "reason": "一句话"
}

用户消息：{query}
"""


# =========================================================
# 3. 条件抽取提示词
# =========================================================

EXTRACT_PROMPT = """
从用户问题中抽取结构化条件，只输出 JSON。

字段：
area：西安行政区
category：类别
price_level："free"/"student_discount"等
indoor：true/false
near_school：高校名
suitable_for："photography"/"quiet"/"date"/"budget"

没有提到的字段填 null。

输出格式：
{
    "area": null,
    "category": null,
    "price_level": null,
    "indoor": null,
    "near_school": null,
    "suitable_for": null
}

用户问题：{query}
"""


# =========================================================
# 4. 加载混合检索模块
# =========================================================

try:
    from src.hybrid_retriever import hybrid_search

    RAG_ENABLED = True

    print("混合检索模块加载成功！")

except Exception as e:

    hybrid_search = None
    RAG_ENABLED = False

    print(f"混合检索模块加载失败：{e}")
    traceback.print_exc()


# =========================================================
# 5. 文档解析
# =========================================================

def extract_text_from_file(file_path):
    """
    从 PDF、Word、TXT 文档中提取文本。

    注意：
    python-docx 主要支持 docx，不支持旧版 doc。
    """

    ext = os.path.splitext(file_path)[1].lower()

    text = ""

    try:

        if ext == ".pdf":

            reader = pypdf.PdfReader(file_path)

            for page in reader.pages:

                extracted = page.extract_text()

                if extracted:
                    text += extracted + "\n"

        elif ext == ".docx":

            document = docx.Document(file_path)

            for para in document.paragraphs:

                if para.text:
                    text += para.text + "\n"

            # 同时提取 Word 表格内容
            for table in document.tables:

                for row in table.rows:

                    cells = [
                        cell.text.strip()
                        for cell in row.cells
                    ]

                    text += " | ".join(cells) + "\n"

        elif ext == ".txt":

            with open(
                file_path,
                "r",
                encoding="utf-8"
            ) as f:

                text = f.read()

        elif ext == ".doc":

            print(
                "[File] 暂不支持旧版 .doc 文件，"
                "请转换为 .docx 后上传。"
            )

            return ""

    except Exception as e:

        print(f"文件解析失败：{e}")
        traceback.print_exc()

        return ""

    return text[:5000] if text else ""


# =========================================================
# 6. 统一检索结果格式
# =========================================================

def normalize_retrieval_results(results):
    """
    将混合检索结果统一转换为字典列表。

    兼容：
    1. 字典列表
    2. 嵌套列表
    3. 单个字典
    4. 空结果
    """

    normalized = []

    if results is None:
        return normalized

    if isinstance(results, dict):

        normalized.append(results)

        return normalized

    if not isinstance(results, list):

        print(
            f"[RAG] 不支持的检索结果类型："
            f"{type(results)}"
        )

        return normalized

    for item in results:

        if isinstance(item, dict):

            normalized.append(item)

        elif isinstance(item, list):

            normalized.extend(
                normalize_retrieval_results(item)
            )

        else:

            print(
                f"[RAG] 跳过异常结果类型："
                f"{type(item)}"
            )

    return normalized


# =========================================================
# 7. 混合检索
# =========================================================

# =========================================================
# 7. 六类结构化数据检索结果整理
# =========================================================

_LAST_FAQ_DOCS = []


def _retrieve_faq_text(query, top_k=5):
    """
    使用混合检索获取六类结构化数据。

    支持：
    1. 旅游问答
    2. 旅游地点
    3. 地点关联
    4. 消费信息
    5. 交通信息

    来源信息不作为普通答案独立展示。
    """

    global _LAST_FAQ_DOCS
    _LAST_FAQ_DOCS = []

    if not RAG_ENABLED or hybrid_search is None:
        print("[RAG] 混合检索未启用")
        return ""

    try:
        print(f"\n[Hybrid] 开始检索：{query}")

        docs = hybrid_search(
            query,
            top_k=top_k,
            recall_k=10
        )

        docs = normalize_retrieval_results(docs)
        _LAST_FAQ_DOCS = docs

        print(f"[Hybrid] 最终检索结果：{len(docs)} 条")

    except Exception as e:
        print(f"[Hybrid] 检索失败：{e}")
        traceback.print_exc()
        return ""

    if not docs:
        print("[RAG] 没有检索到相关资料")
        return ""

    blocks = []

    def get_value(data, *keys):
        """从多个可能的字段名称中提取内容。"""
        if not isinstance(data, dict):
            return ""

        for key in keys:
            value = data.get(key)

            if value is not None and str(value).strip():
                return str(value).strip()

        return ""

    for i, doc in enumerate(docs[:top_k], 1):

        # 获取原始数据和元数据
        raw_data = doc.get("raw_data", {})
        metadata = doc.get("metadata", {})

        if not isinstance(raw_data, dict):
            raw_data = {}

        if not isinstance(metadata, dict):
            metadata = {}

        # 合并字段，优先保留原始业务数据
        data = metadata.copy()
        data.update(raw_data)
        data.update(doc)

        record_type = get_value(
            data,
            "record_type",
            "数据类型"
        ) or "未知类型"

        record_id = get_value(
            data,
            "record_id",
            "序号",
            "消费记录ID",
            "交通记录ID"
        )

        question = get_value(
            data,
            "question",
            "问题",
            "地点名称",
            "消费项目名称",
            "出发地点名称"
        )

        answer = get_value(
            data,
            "answer",
            "答案（基于真实帖子的总结）",
            "地点介绍",
            "消费项目描述",
            "具体路线",
            "关联原因",
            "推荐理由"
        )

        source = get_value(
            data,
            "source",
            "真实来源（平台｜帖子标题）",
            "真实来源",
            "信息来源",
            "来源平台"
        )

        original_link = get_value(
            data,
            "original_link",
            "原文链接"
        )

        # 根据不同数据类型整理字段
        if record_type == "旅游问答":

            content = f"""
标准问题：{question}
用户可能的问法：{get_value(data, 'aliases', '别名（用户可能的问法）', '别名')}
答案：{answer}
原文摘录：{get_value(data, 'excerpt', '原文摘录（佐证）')}
核实程度：{get_value(data, 'verify', '核实程度')}
"""

        elif record_type == "旅游地点":

            content = f"""
地点名称：{question}
别名：{get_value(data, '别名')}
一级分类：{get_value(data, '一级分类')}
二级分类：{get_value(data, '二级分类')}
所属区域：{get_value(data, '所属区域')}
具体地址：{get_value(data, '具体地址')}
地点介绍：{get_value(data, '地点介绍')}
主要特色：{get_value(data, '主要特色')}
主要体验：{get_value(data, '主要体验')}
场景标签：{get_value(data, '场景标签')}
适合人群：{get_value(data, '适合人群')}
推荐游玩时长：{get_value(data, '推荐游玩时长')}
推荐时段：{get_value(data, '推荐时段')}
消费水平：{get_value(data, '消费水平')}
门票信息：{get_value(data, '门票信息')}
预约要求：{get_value(data, '预约要求')}
交通便利程度：{get_value(data, '交通便利程度')}
是否适合学生党：{get_value(data, '是否适合学生党')}
是否适合周末短途游：{get_value(data, '是否适合周末短途游')}
"""

        elif record_type == "地点关联":

            content = f"""
地点A：{get_value(data, '地点A名称')}
地点B：{get_value(data, '地点B名称')}
关联类型：{get_value(data, '关联类型')}
关联强度：{get_value(data, '关联强度')}
推荐价值评分：{get_value(data, '推荐价值评分')}
关联原因：{get_value(data, '关联原因')}
距离：{get_value(data, '距离')}
推荐交通方式：{get_value(data, '推荐交通方式')}
预计交通时间：{get_value(data, '预计交通时间')}
建议组合游览时长：{get_value(data, '建议组合游览时长')}
推荐游览顺序：{get_value(data, '推荐游览顺序')}
适用场景：{get_value(data, '适用场景')}
适合人群：{get_value(data, '适合人群')}
注意事项：{get_value(data, '注意事项')}
"""

        elif record_type == "消费信息":

            content = f"""
消费项目：{get_value(data, '消费项目名称')}
关联地点：{get_value(data, '关联地点名称')}
消费类别：{get_value(data, '消费类别')}
消费子类别：{get_value(data, '消费子类别')}
项目描述：{get_value(data, '消费项目描述')}
消费档次：{get_value(data, '消费档次')}
最低价格：{get_value(data, '最低价格')}
最高价格：{get_value(data, '最高价格')}
参考价格：{get_value(data, '参考价格')}
计价单位：{get_value(data, '计价单位')}
价格性质：{get_value(data, '价格性质')}
适用对象：{get_value(data, '适用对象')}
优惠条件：{get_value(data, '优惠条件')}
是否需要预约：{get_value(data, '是否需要预约')}
适用场景：{get_value(data, '适用场景')}
"""

        elif record_type == "交通信息":

            content = f"""
出发地点：{get_value(data, '出发地点名称')}
目的地点：{get_value(data, '目的地点名称')}
交通方式：{get_value(data, '交通方式')}
推荐程度：{get_value(data, '推荐程度')}
推荐理由：{get_value(data, '推荐理由')}
具体路线：{get_value(data, '具体路线')}
上车地点或起点站：{get_value(data, '上车地点或起点站')}
下车地点或终点站：{get_value(data, '下车地点或终点站')}
换乘信息：{get_value(data, '换乘信息')}
步行距离：{get_value(data, '步行距离')}
预计交通时间：{get_value(data, '预计交通时间')}
预计交通费用：{get_value(data, '预计交通费用')}
费用性质：{get_value(data, '费用性质')}
适合人群：{get_value(data, '适合人群')}
适用场景：{get_value(data, '适用场景')}
注意事项：{get_value(data, '注意事项')}
"""

        else:
            # 未识别类型时保留原始索引文本
            content = answer or get_value(data, "document")

        block = (
            f"【知识资料 {i}】\n"
            f"数据类型：{record_type}\n"
            f"记录ID：{record_id or '未提供'}\n"
            f"{content}\n"
            f"来源：{source or '未提供'}\n"
            f"原文链接：{original_link or '无'}\n"
            f"核实状态：{get_value(data, 'verify', '核实程度', '核验状态') or '未提供'}\n"
            f"检索方式：{doc.get('retrieval_sources', [])}"
        )

        blocks.append(block)

        print(
            f"[RAG] Top{i}：{question} | "
            f"类型：{record_type} | "
            f"ID：{record_id}"
        )

    return "\n\n".join(blocks)


# =========================================================
# 8. 对话历史格式处理
# =========================================================

def get_history_text(item):
    """
    兼容 Gradio 不同版本的历史记录格式。
    防止列表嵌套导致无限递归。
    """

    if item is None:
        return ""

    if isinstance(item, str):
        return item

    if isinstance(item, dict):

        content = item.get(
            "content",
            item.get("text", "")
        )

        if isinstance(content, str):
            return content

        if isinstance(content, list):

            text_parts = []

            for part in content:

                if isinstance(part, dict):
                    text_parts.append(
                        str(part.get("text", ""))
                    )

                elif isinstance(part, str):
                    text_parts.append(part)

            return "\n".join(text_parts)

        return ""

    if isinstance(item, (list, tuple)):

        text_parts = []

        for part in item:

            if isinstance(part, (str, dict)):
                text = get_history_text(part)

                if text:
                    text_parts.append(text)

        return "\n".join(text_parts)

    return ""

def build_history_messages(history):
    """将历史对话转换为 DashScope Messages"""

    messages = []

    if not isinstance(history, list):
        return messages

    for item in history:

        # 兼容旧版 Gradio 的 [user, assistant]
        if isinstance(item, (list, tuple)):

            if len(item) != 2:
                continue

            p_user = get_history_text(item[0])
            p_bot = get_history_text(item[1])

            if p_user:

                messages.append({
                    "role": "user",
                    "content": p_user
                })

            if p_bot:

                # 图片卡片是本轮展示内容，不应作为文本历史再发给模型。
                p_bot = strip_model_images(p_bot)

            if p_bot:

                messages.append({
                    "role": "assistant",
                    "content": p_bot
                })

        # 兼容新版 Gradio 的消息字典
        elif isinstance(item, dict):

            role = item.get("role")
            content = get_history_text(item)

            # 上一轮 assistant 消息末尾带有 base64 图片卡片。把它发给模型，
            # 模型会复述卡片 HTML；去掉 <img> 后就成了没有图片的空卡片。
            # 历史中只保留正文，图片仍保留在页面聊天记录里正常显示。
            if role == "assistant":
                content = strip_model_images(content)

            if role in ["user", "assistant"] and content:

                messages.append({
                    "role": role,
                    "content": content
                })

    return messages


# =========================================================
# 9. 文件路径处理
# =========================================================

def get_uploaded_file_path(file_obj):
    """兼容 Gradio 不同版本的文件对象"""

    if isinstance(file_obj, dict):

        return (
            file_obj.get("path")
            or file_obj.get("name")
            or file_obj.get("filepath")
            or ""
        )

    return (
        getattr(file_obj, "path", None)
        or getattr(file_obj, "name", None)
        or str(file_obj)
    )


# =========================================================
# 10. 主回答函数
# =========================================================

def generate_reply(message, history, model_choice, api_key):

    global IS_STOPPED

    IS_STOPPED = False

    try:

        # -------------------------------------------------
        # 10.1 API Key 检查
        # -------------------------------------------------

        if not api_key:

            yield "【错误】API Key 为空！"

            return

        dashscope.api_key = api_key

        has_image = False

        user_text = ""

        image_base64 = ""

        image_mime = ""

        doc_text = ""

        # -------------------------------------------------
        # 10.2 解析用户输入
        # -------------------------------------------------

        if isinstance(message, dict):

            user_text = str(
                message.get("text", "") or ""
            ).strip()

            files = message.get("files", [])

            if not isinstance(files, list):
                files = [files] if files else []

            if not user_text and not files:

                yield "【提示】请输入问题或上传文件。"

                return

            processed_files = set()

            total_doc_length = 0

            MAX_CHARS = 10000

            for file_obj in files:

                file_path = get_uploaded_file_path(
                    file_obj
                )

                if not file_path:
                    continue

                if file_path in processed_files:
                    continue

                processed_files.add(file_path)

                if not os.path.isfile(file_path):

                    print(
                        f"[File] 文件不存在：{file_path}"
                    )

                    continue

                ext = os.path.splitext(
                    file_path
                )[1].lower()

                # 图片处理
                if ext in [
                    ".jpg",
                    ".jpeg",
                    ".png",
                    ".webp"
                ]:

                    if not has_image:

                        mime_type, _ = mimetypes.guess_type(
                            file_path
                        )

                        image_mime = (
                            mime_type
                            or "image/jpeg"
                        )

                        with open(
                            file_path,
                            "rb"
                        ) as image_file:

                            image_base64 = base64.b64encode(
                                image_file.read()
                            ).decode("utf-8")

                        has_image = True

                        print(
                            f"[File] 图片读取成功："
                            f"{os.path.basename(file_path)}"
                        )

                # 文档处理
                elif ext in [
                    ".pdf",
                    ".docx",
                    ".doc",
                    ".txt"
                ]:

                    if total_doc_length >= MAX_CHARS:
                        continue

                    extracted = extract_text_from_file(
                        file_path
                    )

                    if extracted:

                        allowed = (
                            MAX_CHARS - total_doc_length
                        )

                        extracted = extracted[:allowed]

                        doc_text += (
                            f"\n--- 文件 "
                            f"{os.path.basename(file_path)} "
                            f"内容 ---\n"
                            f"{extracted}\n"
                        )

                        total_doc_length += len(extracted)

                        print(
                            f"[File] 成功读取文档："
                            f"{os.path.basename(file_path)}"
                        )

        else:

            user_text = str(
                message or ""
            ).strip()

            if not user_text:

                yield "【提示】请输入问题。"

                return

        # -------------------------------------------------
        # 10.3 多模态模型切换
        # -------------------------------------------------

        actual_model = model_choice

        if has_image:

            actual_model = "qwen3-vl-plus"

            print(
                f"[LLM] 检测到图片，切换模型："
                f"{actual_model}"
            )

        # -------------------------------------------------
        # 10.4 RAG 知识库检索
        # -------------------------------------------------

        rag_context = ""

        if RAG_ENABLED and user_text:

            rag_context = _retrieve_faq_text(
                user_text,
                top_k=5
            )

            if rag_context:

                print(
                    f"\n[RAG] 已注入知识库资料，"
                    f"字符数：{len(rag_context)}"
                )

        # -------------------------------------------------
        # 10.4b 创新点三：行程规划引擎（画像 → 关联 → 预算）
        # -------------------------------------------------
        if user_text:
            try:
                from src.planner import try_plan_from_text
                plan_ctx = try_plan_from_text(user_text)
                if plan_ctx:
                    rag_context = (rag_context or "") + \
                        "\n\n【行程规划引擎输出（数字只能用这里的，不要改）】\n" + plan_ctx
                    print(f"[Planner] 已注入行程方案，字符数：{len(plan_ctx)}")
            except Exception as e:
                print(f"[Planner] 跳过：{e}")

        # -------------------------------------------------
        # 10.4c 创新点四：图片智能检索（独立 SQLite 图片库）
        # -------------------------------------------------
        image_html = ""
        image_status = {}
        if user_text:
            try:
                from src.image_answer import build_image_answer
                # 取本轮之前的最近几条用户消息，给“给我来几张图片”这类
                # 追问提供上下文（继承上一轮的景点/场景/主题约束）
                context_queries = []
                for item in reversed(history or []):
                    role, content = "", ""
                    if isinstance(item, dict):
                        role, content = item.get("role", ""), get_history_text(item)
                    elif isinstance(item, (list, tuple)) and len(item) == 2:
                        # main.py 传入的是 (role, content) 二元组
                        role, content = str(item[0] or ""), get_history_text(item[1])
                    if role == "user" and content.strip():
                        context_queries.append(content.split("\n📎")[0].strip())
                    if len(context_queries) >= 6:
                        break
                context_queries.reverse()
                image_html = build_image_answer(
                    user_text,
                    knowledge_records=_LAST_FAQ_DOCS,
                    top_k=3,
                    status_out=image_status,
                    context_queries=context_queries,
                )
                if image_html:
                    print(f"[Image] 已附上图片，HTML 字符数：{len(image_html)}")
            except Exception as e:
                print(f"[Image] 图片检索跳过：{e}")
                image_html = ""

        # -------------------------------------------------
        # 10.5 天气查询
        # -------------------------------------------------

        weather_info = ""

        if (
            not has_image
            and not doc_text
            and any(
                key in user_text
                for key in ["天气", "下雨", "气温"]
            )
        ):

            try:

                if get_weather_text_for_llm:

                    weather_info = (
                        get_weather_text_for_llm("西安市")
                    )

                else:

                    print("[Weather] 天气模块不可用")

            except Exception as e:

                print(f"[Weather] 天气查询失败：{e}")

                traceback.print_exc()

        # -------------------------------------------------
        # 10.6 System Prompt
        # -------------------------------------------------

        system_prompt = """
你是一个可靠的「西安校园探索助手」。

你的服务对象是在西安读书的大学生。
回答要自然、接地气，像熟悉西安的学长学姐，
不要使用机械化的客服口吻。

【用户需求适配】

1. 女生出行或闺蜜游：
关注路线安全、拍照体验、卫生间等实用信息。

2. 预算有限的大学生：
优先考虑免费景点、学生优惠、公共交通和省钱路线。

3. 喜欢安静或独处的用户：
关注环境、游客密度和游览节奏。

4. 情侣出行：
关注夜景、散步体验和适合约会的路线。

5. 普通用户：
根据实际问题提供清楚、实用的建议。

不要仅凭一句话擅自给用户贴标签。

【六类知识库使用规则】

知识库包含以下五类业务数据：

1. 旅游问答：回答常见旅游问题。
2. 旅游地点：提供景点、街区等地点信息。
3. 地点关联：提供地点之间的距离、组合游览和推荐顺序。
4. 消费信息：提供门票、餐饮及其他消费参考。
5. 交通信息：提供地点之间的交通路线、时间和费用。

来源信息用于追溯数据来源，不应被当作独立旅游推荐。

【回答规则】

1. 回答中涉及的景点名称、展馆展品、门票、交通、开放时间等事实性内容，
只能来自本次提供的知识库资料；知识库里没有的景点不要推荐，
知识库没有的细节不要凭印象补充（包括展品名、景色描述等）。
知识库没有准确答案时，如实说明"暂时没有查到"，不要编造。
2. 可以综合不同类型的数据回答问题。
3. 旅游地点信息和消费信息可以结合，用于回答某个景点的游玩成本。
4. 地点关联和交通信息可以结合，用于规划游览路线。
5. 不要把不同地点、不同消费项目的数据混在一起。
6. 不要因为关键词相似，就把不相关的资料当成答案。
7. 不得编造门票、交通、营业时间、消费等具体信息。
8. 如果知识库没有准确数据，应明确说明暂时没有查到。
9. 如果不同资料之间存在冲突，应说明信息可能存在差异。
10. 不要把参考价格说成实时价格。
11. 不要把未经核实的信息说成确定事实。
12. 来源和链接必须来自知识库资料，不得编造；图片由系统配图模块统一提供。

【预算与价格】

回答预算问题时：
优先区分门票、住宿、餐饮、交通等费用。

如果有多条消费记录，可以进行合理汇总，
但必须说明统计范围和价格性质。

如果只有单项价格，不要直接将其当作完整旅行预算。

【路线规划】

回答路线问题时：
优先结合地点关联和交通信息。

如果没有具体交通记录，
不要自行编造精确的交通时间和费用。

【图片展示】

回答正文中不要输出任何图片、Markdown 图片或 <img> 标签，
也不要用「配图链接」「图片地址」等文字组织图片。
系统会在需要且检索到可靠结果时，在回答末尾统一附加「相关图片」卡片；
如果没有附加，就不要声称已经展示了图片。

【回答风格】

尽量先给出一句话结论，再补充理由和实用信息。

不必每次都机械套用固定格式，
根据问题灵活组织回答。
"""

        if image_html:

            try:
                from src.image_intent import parse_requested_image_count
                _want_n = parse_requested_image_count(user_text)
            except Exception:
                _want_n = None
            _got_n = image_html.count('xg-gallery-card')
            _count_rule = ""
            if _want_n and _got_n < _want_n:
                _count_rule = (
                    f"用户点名要 {_want_n} 张，但系统实际只附上 {_got_n} 张"
                    f"（已审核图库中符合条件的图片只有这 {_got_n} 张）。"
                    f"请如实说明只有 {_got_n} 张，不要承诺或复述能给出 {_want_n} 张。"
                )
            else:
                _count_rule = "不要预报或承诺具体张数，实际张数以末尾卡片为准。"
            _captions = "；".join(image_status.get("image_captions") or [])
            _caption_rule = ""
            if _captions:
                _caption_rule = (
                    f"系统本次实际附加的图片卡片图注是：{_captions}。"
                    "提到图片、判断昼夜或场景时必须以这些图注为准；"
                    "图注没有的时段/场景不要猜，也不能把白天的配图说成夜景。"
                    "严禁自己另写“相关图片”清单、图注或图片名称——"
                    "上面没有列出的景点和描述一律视为不存在，不得编造；"
                    "如确需提及图片，只能原样使用上面列出的图注文字。"
                )
            system_prompt += (
                "\n\n【图片说明】系统已经为本题从本地已审核图片库检索到相关图片，"
                "会在回答末尾自动附加（卡片自带真实图注）。"
                "正文中不要再输出任何图片、Markdown 图片或 <img> 标签，"
                "也不要再用文字罗列“相关图片”清单——图片清单由系统统一展示。"
                "你能正常展示系统配图，不要说“无法发图片/不能展示图片”。"
                + _count_rule +
                _caption_rule +
                "不要描述图片里没有给出的细节。"
            )

        elif image_status.get("needs_image") and not image_status.get("returned"):

            # 用户想看图但图库没有符合条件的结果时，明确告诉模型“这轮没有图”，
            # 否则它容易承诺发图、说“我无法发图片”，甚至引用知识库里的旧配图链接。
            system_prompt += (
                "\n\n【图片说明】用户这轮想看图片，但本地已审核图片库没有找到符合要求的图片，"
                "系统不会在回答末尾附加图片卡片。请根据知识库正常回答问题；"
                "如果问题本身是在求图，可以简短如实说明目前图库暂缺符合条件的图片。"
                "不要声称已经展示图片，不要输出图片链接或 Markdown 图片，"
                "也不要说“我无法发图片/不能展示图片/技术故障”。"
            )

        if rag_context:

            system_prompt += (
                "\n\n【本次检索到的知识库资料】\n"
                + rag_context
                + "\n\n请根据用户问题筛选相关资料，"
                "不要机械复述所有检索结果。"
            )

        if doc_text:

            system_prompt += (
                "\n\n【用户上传的文档内容】\n"
                "以下内容来自用户上传的文件，"
                "请在回答相关问题时优先参考：\n"
                + doc_text
            )

        if weather_info:

            system_prompt += (
                "\n\n【实时天气信息】\n"
                + str(weather_info)
                + "\n请以该天气信息为依据回答天气相关问题。"
            )

        if has_image:

            system_prompt += (
                "\n\n用户上传了图片。"
                "请结合图片中实际可见的信息回答，"
                "不要臆测图片中无法确认的内容。"
            )

        # -------------------------------------------------
        # 10.7 组装 Messages
        # -------------------------------------------------

        messages = [
            {
                "role": "system",
                "content": system_prompt
            }
        ]

        messages.extend(
            build_history_messages(history)
        )

        if has_image:

            messages.append({
                "role": "user",
                "content": [
                    {
                        "image": (
                            f"data:{image_mime};base64,"
                            f"{image_base64}"
                        )
                    },
                    {
                        "text": user_text
                    }
                ]
            })

        else:

            messages.append({
                "role": "user",
                "content": user_text
            })

        # -------------------------------------------------
        # 10.8 调用 DashScope API
        # -------------------------------------------------

        print(
            f"[LLM] 开始调用模型：{actual_model}"
        )

        if has_image:

            responses = (
                dashscope.MultiModalConversation.call(
                    model=actual_model,
                    messages=messages,
                    stream=True,
                    incremental_output=True
                )
            )

        else:

            responses = dashscope.Generation.call(
                model=actual_model,
                messages=messages,
                result_format="message",
                stream=True,
                incremental_output=True
            )

        # -------------------------------------------------
        # 10.9 流式解析
        # -------------------------------------------------

        partial_response = ""

        for response in responses:

            if IS_STOPPED:

                print("[LLM] 收到停止指令")

                break

            if response.status_code != HTTPStatus.OK:

                err_msg = (
                    f"【API报错】"
                    f"{response.code} - "
                    f"{response.message}"
                )

                # 🌟 保留已生成的半截回答，把错误附在后面，而不是整个覆盖掉
                yield (
                    partial_response + "\n\n" + err_msg
                    if partial_response else err_msg
                )

                break

            try:

                output = response.output or {}

                choices = output.get(
                    "choices",
                    []
                )

                if not choices:
                    continue

                choice = choices[0]

                message_data = choice.get(
                    "message",
                    {}
                )

                # 兼容 message.content 和 delta.content
                content = (
                    message_data.get("content")
                    or choice.get("delta", {}).get("content")
                    or ""
                )

                if isinstance(content, str):

                    chunk = content

                elif isinstance(content, list):

                    text_parts = []

                    for part in content:

                        if isinstance(part, dict):

                            text_parts.append(
                                str(part.get("text", ""))
                            )

                        elif isinstance(part, str):

                            text_parts.append(part)

                    chunk = "".join(text_parts)

                else:

                    chunk = str(content or "")

            except Exception as e:

                print(
                    f"[LLM] 流式内容解析失败：{e}"
                )

                traceback.print_exc()

                continue

            if chunk:

                partial_response += chunk

                yield partial_response

        # 模型自己输出的图片一律去掉（旧 FAQ 配图链接可能图文不符），
        # 只保留本地已审核图片库生成的卡片。
        partial_response = strip_model_images(partial_response)

        if image_html and partial_response:
            partial_response = partial_response + "\n\n" + image_html
            yield partial_response
        elif partial_response:
            yield partial_response

        print("[LLM] 本次生成结束")

    # =====================================================
    # 11. 全局异常处理
    # =====================================================

    except Exception as e:

        print("\n========== 程序异常详情 ==========")

        traceback.print_exc()

        print("==================================\n")

        yield f"【代码运行异常】：{str(e)}"


# =========================================================
# 12. 停止生成接口
# =========================================================

def stop_generation():

    global IS_STOPPED

    IS_STOPPED = True

    print("[LLM] 已设置停止生成标志")
