# -*- coding: utf-8 -*-
"""
创新点三 · 动态旅游决策支持 —— Gradio 界面组件

用法（放进 App/main.py 的 with gr.Sidebar(...) 里）：

    from planner_ui import build_planner_panel
    ...
    with gr.Sidebar(...):
        ...
        build_planner_panel()      # ← 加这一行

也可以单独跑 demo：python planner_demo.py
"""
import re

import gradio as gr

from src.planner import (
    plan_route, adjust_plan, format_plan_markdown, parse_adjustment_text,
)

INTERESTS = ["历史", "美食", "自然", "拍照", "夜游", "购物"]
GROUP_LABELS = ["朋友结伴", "情侣", "独自", "家庭"]
GROUP_MAP = {"朋友结伴": "friends", "情侣": "couple", "独自": "solo", "家庭": "family"}
PACE_MAP = {"轻松": "relaxed", "标准": "standard", "紧凑": "intensive"}


def _build_profile(days, pace_label, group_label, size, budget, interests, must_text):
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
    }


def build_planner_panel(open_: bool = False):
    """在 Gradio Blocks 上下文里调用，生成「智能行程规划」面板。"""
    with gr.Accordion("🧭 智能行程规划（动态决策）", open=open_):
        gr.Markdown("填 4 项 → 生成行程 + 预算区间；下方可以继续提「调整需求」。")

        with gr.Row():
            days = gr.Radio([1, 2, 3], value=2, label="天数")
            pace = gr.Radio(["轻松", "标准", "紧凑"], value="标准", label="节奏")
        with gr.Row():
            group = gr.Dropdown(GROUP_LABELS, value="朋友结伴", label="同行")
            size = gr.Slider(1, 6, value=2, step=1, label="人数")
        budget = gr.Number(value=800, label="总预算（元，可留空）")
        interests = gr.CheckboxGroup(INTERESTS, value=["历史", "美食"], label="兴趣")
        must = gr.Textbox(label="必去地点（可留空）", placeholder="例如：兵马俑")

        plan_btn = gr.Button("🧭 生成行程", variant="primary")
        plan_md = gr.Markdown()
        state = gr.State(None)

        adjust_text = gr.Textbox(
            label="调整需求",
            placeholder="预算降到 500 ｜ 明天下雨 ｜ 太赶了 ｜ 不去回民街 ｜ 必须去兵马俑",
        )
        adjust_btn = gr.Button("🔄 调整行程")

        def ui_plan(d, p, g, n, b, ints, m):
            prof = _build_profile(d, p, g, n, b, ints, m)
            try:
                it = plan_route(prof)
            except Exception as exc:  # 决策层异常不能拖垮页面
                return f"❌ 生成失败：{exc}", None
            return format_plan_markdown(it), it

        def ui_adjust(it, text):
            if not it:
                return "请先生成行程，再提出调整需求。", it
            change = parse_adjustment_text(text or "")
            if not change:
                return "没识别到调整需求。可以试试：预算降到500 / 明天下雨 / 太赶了 / 不去回民街 / 必须去兵马俑", it
            try:
                it2 = adjust_plan(it, change)
            except Exception as exc:
                return f"❌ 调整失败：{exc}", it
            md = format_plan_markdown(it2)
            if it2.get("changes"):
                md = ("### 🔄 本次调整\n" + "\n".join("- " + c for c in it2["changes"])
                      + "\n\n" + md)
            return md, it2

        plan_btn.click(ui_plan,
                       inputs=[days, pace, group, size, budget, interests, must],
                       outputs=[plan_md, state])
        adjust_btn.click(ui_adjust, inputs=[state, adjust_text], outputs=[plan_md, state])


if __name__ == "__main__":
    # 单独预览用
    with gr.Blocks(title="行程决策支持 Demo") as demo:
        gr.Markdown("# 🧭 动态旅游决策支持 Demo")
        build_planner_panel(open_=True)
    demo.launch(server_name="127.0.0.1", server_port=7861, share=False)
