# -*- coding: utf-8 -*-
"""
创新点三 · 动态旅游决策支持 —— Gradio 界面组件

用法（放进 App/main.py 的 with gr.Sidebar(...) 里）：

    from planner_ui import build_planner_panel
    ...
    with gr.Sidebar(...):
        ...
        build_planner_panel()      # ← 加这一行

也可以单独跑 demo：python planner_ui.py
"""
import re
from urllib.parse import quote

import gradio as gr

from src.planner import (
    plan_route, adjust_plan, format_plan_markdown, parse_adjustment_text,
    ProfileState, apply_feedback, normalize_profile,
)

INTERESTS = ["历史", "美食", "自然", "拍照", "夜游", "购物"]
GROUP_LABELS = ["朋友结伴", "情侣", "独自", "家庭"]
GROUP_MAP = {"朋友结伴": "friends", "情侣": "couple", "独自": "solo", "家庭": "family"}
PACE_MAP = {"轻松": "relaxed", "标准": "standard", "紧凑": "intensive"}
TRANSPORT_CHOICES = ["公共交通", "步行", "打车", "自驾", "不限"]


def route_link_md(itinerary, guide_port: int = 8999) -> str:
    """从行程里按天、按顺序提取景点名，拼出 3D 沙盘金线路线链接。

    沙盘端 route.js 会读取 ?route= 参数，把各站用金色动态线串起来；
    沙盘上没有点位的地点会被自动跳过并在卡片里注明。
    """
    if not isinstance(itinerary, dict):
        return ""
    names = [
        s.get("name", "").strip()
        for d in itinerary.get("days", [])
        for s in d.get("stops", [])
        if s.get("name")
    ]
    if not names:
        return ""
    url = f"http://127.0.0.1:{guide_port}/?route=" + quote(",".join(names))
    btn_style = (
        "display:block;text-align:center;padding:12px;margin:6px 0;"
        "background:var(--button-primary-background-fill);color:var(--button-primary-text-color);"
        "text-decoration:none;border-radius:8px;font-weight:bold;"
    )
    return (
        "\n\n---\n"
        f'<a class="guide-open-link" href="{url}" target="_blank" rel="noopener" style="{btn_style}">'
        "🗺️ 在 3D 沙盘查看金线路线（点击新标签打开）</a>"
        '<div style="font-size:12px;opacity:.7;margin-top:4px;">'
        "金色动态线按顺序串联各站，附序号标签与流动光点；沙盘无点位的地点会自动跳过。</div>"
    )


def _build_profile(days, pace_label, group_label, size, budget, interests, must_text,
                   transport="公共交通", special=None):
    must = [x.strip() for x in re.split(r"[，,、;；\s]+", must_text or "") if x.strip()]
    return {
        "days": int(days),
        "pace": PACE_MAP.get(pace_label, "standard"),
        "group": {
            "type": GROUP_MAP.get(group_label, "friends"),
            "size": int(size),
            "has_student_card": True,
            "with_children": group_label == "家庭",
        },
        "budget_total": budget if budget else None,
        "interests": interests or ["历史", "美食"],
        "must_go": must,
        "transport": transport,
        "special": special or [],
    }


def build_planner_panel(open_: bool = False, guide_port: int = 8999):
    """在 Gradio Blocks 上下文里调用，生成「智能行程规划」面板。

    guide_port：3D 沙盘服务端口（main.py 的 GUIDE_PORT），用于生成金线路线链接。
    """
    with gr.Accordion("🧭 智能行程规划（动态决策）", open=open_):
        gr.Markdown("填 4 项 → 生成行程 + 预算区间；下方可以多轮补充需求 / 提调整要求。")

        with gr.Row():
            days = gr.Radio([1, 2, 3], value=2, label="天数")
            pace = gr.Radio(["轻松", "标准", "紧凑"], value="标准", label="节奏")
        with gr.Row():
            group = gr.Dropdown(GROUP_LABELS, value="朋友结伴", label="同行")
            size = gr.Slider(1, 6, value=2, step=1, label="人数")
        budget = gr.Number(value=800, label="总预算（元，可留空）")
        interests = gr.CheckboxGroup(INTERESTS, value=["历史", "美食"], label="兴趣")
        with gr.Row():
            transport = gr.Dropdown(TRANSPORT_CHOICES, value="公共交通", label="交通偏好")
            special = gr.CheckboxGroup(["带老人", "带儿童", "少走路"], label="特殊需求")
        must = gr.Textbox(label="必去地点（可留空）", placeholder="例如：兵马俑")

        plan_btn = gr.Button("🧭 生成行程", variant="primary")
        plan_md = gr.Markdown()
        state = gr.State({"profile": {}, "itinerary": None})

        gr.Markdown("**💬 多轮补充需求**（例如：预算 800、两个学生、喜欢历史和美食）")
        need_text = gr.Textbox(label=None, show_label=False,
                               placeholder="一句话说需求，可以连说几轮；系统会记住已确认的条件")
        need_btn = gr.Button("📝 记录需求")
        need_md = gr.Markdown()

        gr.Markdown("**🔄 对方案提意见**（例如：预算超了便宜一点 / 第二天太赶 / 不想去博物馆）")
        adjust_text = gr.Textbox(label=None, show_label=False, placeholder="说一句就想改的地方")
        adjust_btn = gr.Button("🔄 调整行程")

        # ---------- 回调 ----------
        def ui_plan(d, p, g, n, b, ints, m, tr, sp, st):
            st = st if isinstance(st, dict) else {}
            prof = _build_profile(d, p, g, n, b, ints, m, tr, sp)
            # 🌟 合并「多轮补充需求」里用户明确说过的槽位（画像优先于表单默认值）
            chat_prof = st.get("profile") or {}
            if isinstance(chat_prof, dict):
                for k, v in chat_prof.items():
                    if k == "group" and isinstance(v, dict):
                        prof["group"].update(v)
                    elif v not in (None, [], {}):
                        prof[k] = v
            try:
                it = plan_route(prof)
            except Exception as exc:  # 决策层异常不能拖垮页面
                return f"❌ 生成失败：{exc}", {"profile": st.get("profile", {}), "itinerary": None}
            st["itinerary"] = it
            return format_plan_markdown(it) + route_link_md(it, guide_port), st

        def ui_need(text, st):
            st = st if isinstance(st, dict) else {}
            ps = ProfileState(st.get("profile") or {})
            ps.update(text or "")
            st["profile"] = ps.data
            miss = ps.missing_slots()
            msg = f"**当前画像**：{ps.summary()}"
            if miss:
                msg += f"\n\n🤔 还想知道：{ps.next_question()}"
            else:
                msg += "\n\n✅ 信息齐了，点上面的「生成行程」即可（或直接把偏好填进上面的表单）。"
            return msg, st

        plan_btn.click(ui_plan,
                       inputs=[days, pace, group, size, budget, interests, must, transport, special, state],
                       outputs=[plan_md, state])
        need_btn.click(ui_need, inputs=[need_text, state], outputs=[need_md, state])

        # 调整需要同时更新 state 里的行程，才能连续多轮调整
        def _adjust_both(text, st):
            st = st if isinstance(st, dict) else {}
            it = st.get("itinerary")
            if not it:
                return "请先点「生成行程」，再提调整意见。", st
            try:
                it2, msgs = apply_feedback(it, text or "")
            except Exception as exc:
                return f"❌ 调整失败：{exc}", st
            st["itinerary"] = it2
            md = format_plan_markdown(it2) + route_link_md(it2, guide_port)
            if msgs:
                md = "### 🔄 本次调整\n" + "\n".join("- " + m for m in msgs) + "\n\n" + md
            return md, st

        adjust_btn.click(_adjust_both, inputs=[adjust_text, state], outputs=[plan_md, state])


if __name__ == "__main__":
    # 单独预览用
    with gr.Blocks(title="行程决策支持 Demo") as demo:
        gr.Markdown("# 🧭 动态旅游决策支持 Demo")
        build_planner_panel(open_=True)
    demo.launch(server_name="127.0.0.1", server_port=7861, share=False)
