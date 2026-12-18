# -*- coding: utf-8 -*-
"""
创新点三 · 面向用户需求的动态旅游决策支持（planner engine）

依赖：项目根目录 knowledge/faq.json（六类记录混在一起的 870 条），
不依赖网络、不依赖大模型——所有数字来自 02/03/04/05 表，可复现、可解释。

对外主要接口：
    plan_route(profile)                 -> dict   行程 + 预算
    format_plan_markdown(itinerary)     -> str    可直接给 Gradio / 大模型
    calc_budget(itinerary, ...)         -> dict   预算区间
    adjust_plan(itinerary, change)      -> dict   动态调整（局部修复）
    parse_profile_from_text(text)       -> dict|None
    try_plan_from_text(text)            -> str|""  给 llm_client 的钩子
"""
import json
import math
import os
import re
from typing import Any, Dict, List, Optional, Tuple

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KNOWLEDGE_PATH = os.path.join(ROOT_DIR, "knowledge", "faq.json")
TBD = "待核验"

PACE_CAP = {"relaxed": 2, "standard": 3, "intensive": 4}
DAILY_HOURS = {"relaxed": 6, "standard": 9, "intensive": 12}
PACE_LABEL = {"relaxed": "轻松", "standard": "标准", "intensive": "紧凑"}
GROUP_LABEL = {"solo": "独自", "couple": "情侣", "friends": "朋友结伴", "family": "家庭"}

# 兴趣 → 匹配规则
INTEREST_RULES = {
    "历史": {"cat1": ("人文历史",), "kw": ("历史", "遗址", "博物馆", "古迹", "城墙", "钟楼", "塔", "碑")},
    "美食": {"cat2": ("美食街", "夜市", "民俗街区"), "kw": ("美食", "小吃", "泡馍", "肉夹馍", "甑糕")},
    "自然": {"cat1": ("自然风光",), "kw": ("山", "森林", "峡谷", "湿地", "湖")},
    "拍照": {"kw": ("拍照", "机位", "打卡", "夜景")},
    "夜游": {"kw": ("夜游", "夜市", "夜景", "晚上", "夜间")},
    "购物": {"cat1": ("商业购物",), "kw": ("购物", "商场", "文创")},
}


# =========================================================
# 0. 基础解析
# =========================================================
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def _num(v) -> Optional[float]:
    if v is None:
        return None
    s = str(v).strip()
    if not s or s == TBD:
        return None
    try:
        return float(s)
    except ValueError:
        m = _NUM_RE.search(s)
        return float(m.group()) if m else None


def parse_price_range(text) -> Optional[Tuple[float, float]]:
    """'2–3元（按里程计价规则）' -> (2,3)；'待核验'/空 -> None"""
    s = str(text or "").strip()
    if not s or TBD in s:
        return None
    nums = [float(x) for x in _NUM_RE.findall(s)]
    if not nums:
        return None
    return (min(nums), max(nums))


def parse_minutes(text) -> Optional[int]:
    """'10分钟以内' -> 10; '约1.5小时' -> 90; '待核验' -> None"""
    s = str(text or "")
    if not s or TBD in s:
        return None
    m = re.search(r"([\d.]+)\s*小时", s)
    if m:
        return int(float(m.group(1)) * 60)
    m = re.search(r"([\d.]+)\s*分钟", s)
    if m:
        return int(float(m.group(1)))
    return None


def parse_duration_hours(value) -> float:
    """'1小时'->1 '1-2小时'->1.5 '半天'->4 '一天'->8"""
    s = str(value or "")
    if "半天" in s:
        return 4.0
    if "一天" in s or "全天" in s:
        return 8.0
    nums = [float(x) for x in _NUM_RE.findall(s)]
    if not nums:
        return 2.0
    return (min(nums) + max(nums)) / 2


def _slot_order(slot_text: str) -> float:
    s = str(slot_text or "")
    head = s.split("；")[0] if s else ""
    return {"上午": 0, "中午": 1, "下午": 2, "晚上": 3, "全天": 1.5}.get(head, 2.0)


# =========================================================
# 1. 数据层
# =========================================================
class KnowledgeBase:
    """把六类记录从 faq.json 里分开索引。"""

    def __init__(self, path: Optional[str] = None):
        self.path = path or KNOWLEDGE_PATH
        with open(self.path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        self.raw = raw
        self.locations = [x for x in raw if "地点名称" in x]
        self.relations = [x for x in raw if "地点A_ID" in x]
        self.transports = [x for x in raw if "交通记录ID" in x]
        self.costs = [x for x in raw if "消费记录ID" in x]
        self.faqs = [x for x in raw if "问题" in x and "地点名称" not in x]

        self.loc_by_id = {x["序号"]: x for x in self.locations}
        self.name_alias = {}
        for x in self.locations:
            for n in [x.get("地点名称", "")] + re.split(r"[；;、]", x.get("别名", "") or ""):
                n = n.strip()
                if n:
                    self.name_alias.setdefault(n, x["序号"])

        self._adj: Optional[Dict[str, List[Tuple[str, dict]]]] = None
        self._rel_by_loc: Optional[Dict[str, list]] = None
        # 每个地点的“关联度”（它参与了 03 表里多少分值的关联）
        self.hub: Dict[str, float] = {}
        for r in self.relations:
            sc = _num(r.get("推荐价值评分")) or 0
            for lid in (r.get("地点A_ID"), r.get("地点B_ID")):
                if lid:
                    self.hub[lid] = self.hub.get(lid, 0) + sc

        # 热度：该地点在其 100 条问答里被提到多少次（问 01 表借信号）
        faq_text = " ".join(str(x.get("问题", "")) + str(x.get("答案（基于真实帖子的总结）", ""))
                            for x in self.faqs)
        self.popularity: Dict[str, int] = {}
        for l in self.locations:
            names = [l.get("地点名称", "").split("（")[0]]
            names += [x.strip() for x in re.split(r"[；;、]", l.get("别名", "") or "")]
            cnt = sum(faq_text.count(n) for n in names if len(n) >= 2)
            self.popularity[l["序号"]] = cnt

    # ---- 名称 → ID ----
    def resolve(self, text: str) -> Optional[str]:
        text = (text or "").strip()
        if text in self.loc_by_id:
            return text
        if text in self.name_alias:
            return self.name_alias[text]
        # 包含匹配（取最长）
        cands = [(n, i) for n, i in self.name_alias.items() if n and n in text]
        if cands:
            return max(cands, key=lambda t: len(t[0]))[1]
        return None

    # ---- 03 关联图（只保留高价值 + 强/中 的边，按“顺序”定向）----
    def adjacency(self) -> Dict[str, List[Tuple[str, dict]]]:
        if self._adj is not None:
            return self._adj
        adj: Dict[str, List[Tuple[str, dict]]] = {}
        for r in self.relations:
            score = _num(r.get("推荐价值评分")) or 0
            if score < 4 or r.get("关联强度") not in ("强", "中"):
                continue
            a, b = r.get("地点A_ID"), r.get("地点B_ID")
            if not a or not b:
                continue
            order = (r.get("推荐游览顺序") or "").strip()
            if order == "地点B先游览":
                adj.setdefault(b, []).append((a, r))
            elif order == "地点A先游览":
                adj.setdefault(a, []).append((b, r))
            else:  # 顺序灵活
                adj.setdefault(a, []).append((b, r))
                adj.setdefault(b, []).append((a, r))
        for k in adj:
            adj[k].sort(key=lambda t: -(_num(t[1].get("推荐价值评分")) or 0))
        self._adj = adj
        return adj

    def relations_of(self, lid: str) -> List[dict]:
        return [r for r in self.relations
                if r.get("地点A_ID") == lid or r.get("地点B_ID") == lid]

    def transport_options(self, a: str, b: str) -> List[dict]:
        return [t for t in self.transports
                if (t.get("出发地点ID") == a and t.get("目的地点ID") == b)
                or (t.get("出发地点ID") == b and t.get("目的地点ID") == a)]

    def transport_between(self, a: str, b: str) -> Optional[dict]:
        """A→B 或 B→A 的交通记录；优先“优先推荐”。"""
        cands = [t for t in self.transports
                 if (t.get("出发地点ID") == a and t.get("目的地点ID") == b)
                 or (t.get("出发地点ID") == b and t.get("目的地点ID") == a)]
        if not cands:
            return None
        pri = {"优先推荐": 0, "可选": 1, "不推荐": 5}
        cands.sort(key=lambda t: pri.get((t.get("推荐程度") or "").strip(), 3))
        return cands[0]

    def ticket_options(self, lid: str) -> List[dict]:
        """该地点的门票记录（不含电瓶车/讲解/自行车等加项）。"""
        out = []
        for c in self.costs:
            if c.get("消费类别") != "门票" or c.get("关联地点ID") != lid:
                continue
            sub = c.get("消费子类别") or ""
            if sub in ("景区内加项", "讲解服务"):
                continue
            out.append(c)
        return out


_KB: Optional[KnowledgeBase] = None


def get_kb(path: Optional[str] = None) -> KnowledgeBase:
    global _KB
    if _KB is None or (path and _KB.path != path):
        _KB = KnowledgeBase(path)
    return _KB


# =========================================================
# 2. 用户画像
# =========================================================
DEFAULT_PROFILE = {
    "days": 1,
    "pace": "standard",
    "group": {"type": "friends", "size": 2, "has_student_card": True,
              "with_elderly": False, "with_children": False},
    "budget_total": None,          # 总预算（一行人的总预算）
    "interests": ["历史", "美食"],
    "must_go": [],
    "avoid": [],
    "dates": {"weekday": True, "holiday": False},
    "transport": "公共交通",   # 公共交通 | 步行 | 打车 | 自驾 | 不限
    "special": [],             # 带老人 / 带儿童 / 少走路
    "frugal": False,           # 省钱模式（住宿换青旅）
}


def normalize_profile(profile: Optional[dict] = None) -> dict:
    """补齐缺省值，容忍用户只传 days / budget 这种写法。"""
    p = json.loads(json.dumps(DEFAULT_PROFILE))  # deep copy
    if not profile:
        return p

    for k in ("days", "pace", "interests", "must_go", "avoid"):
        if k in profile and profile[k] is not None:
            p[k] = profile[k]

    p["days"] = max(1, min(int(_num(p["days"]) or 1), 5))
    if p.get("pace") not in PACE_CAP:
        p["pace"] = "standard"
    if isinstance(p.get("interests"), str):
        p["interests"] = [x.strip() for x in re.split(r"[，,、;；\s]+", p["interests"]) if x.strip()]
    p["interests"] = [x for x in p["interests"] if x in INTEREST_RULES] or ["历史", "美食"]

    grp = p.get("group") or {}
    if isinstance(grp, str):
        grp = {"type": grp}
    for k, v in (profile.get("group") or {}).items() if isinstance(profile.get("group"), dict) else []:
        grp[k] = v
    p["group"] = {**DEFAULT_PROFILE["group"], **grp}
    p["group"]["size"] = max(1, int(_num(p["group"].get("size")) or 2))

    for k in ("budget_total",):
        if k in profile and profile[k] is not None:
            p[k] = _num(profile[k])
    p["must_go"] = [x for x in (p.get("must_go") or []) if x]
    p["avoid"] = [x for x in (p.get("avoid") or []) if x]
    for k in ("transport", "special", "frugal"):
        if k in profile and profile[k] is not None:
            p[k] = profile[k]
    if p.get("transport") not in ("公共交通", "步行", "打车", "自驾", "不限"):
        p["transport"] = "公共交通"
    if isinstance(p.get("special"), str):
        p["special"] = [p["special"]]
    if p["special"]:  # 带老人/儿童/少走路 → 写入 group 标记，让打分和降强度生效
        sp_text = " ".join(str(x) for x in p["special"])
        if "老人" in sp_text:
            p["group"]["with_elderly"] = True
        if "儿童" in sp_text or "小孩" in sp_text:
            p["group"]["with_children"] = True
        if "少走路" in sp_text:
            p["group"]["low_mobility"] = True
    return p


def _group_scene_hit(loc: dict, p: dict) -> float:
    tags = str(loc.get("场景标签", ""))
    gtype = p["group"].get("type")
    if gtype == "couple" and "情侣" in tags:
        return 1.5
    if gtype == "family" and ("亲子" in tags or "家庭" in tags):
        return 1.5
    if gtype == "friends" and ("朋友" in tags or "社交" in tags):
        return 1.0
    if gtype == "solo" and ("独行" in tags or "自习" in tags or "散步" in tags):
        return 1.0
    return 0.0


def _interest_match(cat1: str, cat2: str, blob: str, interest: str,
                    scene: str = "", slot: str = "") -> bool:
    """兴趣匹配以分类/场景标签为准，避免把“大雁塔观景平台”的“塔”当成历史兴趣。"""
    if interest == "历史":
        return cat1 == "人文历史"
    if interest == "自然":
        return cat1 == "自然风光"
    if interest == "美食":
        return cat2 in ("美食街", "夜市", "民俗街区") or "美食打卡" in scene
    if interest == "拍照":
        return "拍照" in scene
    if interest == "夜游":
        return "夜间" in scene or "夜游" in scene or "晚上" in slot
    if interest == "购物":
        return cat1 == "商业购物"
    return False


def score_location(loc: dict, p: dict, kb: KnowledgeBase) -> float:
    s = 0.0
    cat1, cat2 = loc.get("一级分类", ""), loc.get("二级分类", "")
    blob = " ".join(str(loc.get(k, "")) for k in
                    ("主要特色", "主要体验", "场景标签", "地点介绍", "二级分类"))
    scene = str(loc.get("场景标签", ""))
    slot = str(loc.get("推荐时段", ""))

    hits = [i for i in p.get("interests", [])
            if _interest_match(cat1, cat2, blob, i, scene, slot)]
    if hits:
        s += 4.0 + 1.5 * (len(hits) - 1)   # 首项兴趣权重大，重复命中递减

    if p["group"].get("has_student_card") and loc.get("是否适合学生党") == "是":
        s += 1.0
    s += _group_scene_hit(loc, p)

    # 低预算：免费景点加分
    if p.get("budget_total"):
        per_person_day = p["budget_total"] / max(1, p["group"]["size"]) / max(1, p["days"])
        if per_person_day < 300 and loc.get("门票信息") == "免费":
            s += 1.5

    # 关联活跃度：在 03 表里参与高分关联越多的点，越适合被组合（城墙/钟楼/不夜城等）
    s += min(1.5, kb.hub.get(loc["序号"], 0) / 20.0)

    # 热度：问答语料里的被提及次数（兵马俑/钟楼/大雁塔这类更该优先）
    pop = kb.popularity.get(loc["序号"], 0)
    # 只有“命中兴趣 + 高热度”才给标志性加分，避免“自然游”被城墙/大雁塔占满
    s += 3.0 if (pop >= 40 and hits) else min(2.0, pop / 10.0)

    # 亲子/老人/少走路：避免长距离登山
    if (p["group"].get("with_children") or p["group"].get("with_elderly")
            or p["group"].get("low_mobility")):
        if cat1 == "自然风光" and "山" in cat2:
            s -= 2.0
    return s


def build_candidates(kb: KnowledgeBase, p: dict) -> List[Tuple[str, float]]:
    avoid = {kb.resolve(x) for x in p.get("avoid", [])}
    must = {kb.resolve(x) for x in p.get("must_go", [])}
    scored = []
    for loc in kb.locations:
        lid = loc["序号"]
        if lid in avoid:
            continue
        sc = score_location(loc, p, kb)
        if lid in must:
            sc += 100.0
        scored.append((lid, sc))
    scored.sort(key=lambda t: -t[1])
    return scored


# =========================================================
# 3. 行程生成
# =========================================================
def _loc_matches_interest(kb: KnowledgeBase, lid: str, interest: str) -> bool:
    loc = kb.loc_by_id.get(lid) or {}
    cat1, cat2 = loc.get("一级分类", ""), loc.get("二级分类", "")
    blob = " ".join(str(loc.get(k, "")) for k in ("主要特色", "主要体验", "场景标签"))
    return _interest_match(cat1, cat2, blob, interest,
                           str(loc.get("场景标签", "")), str(loc.get("推荐时段", "")))


def _build_days(kb: KnowledgeBase, p: dict, ranked: List[Tuple[str, float]]) -> List[List[str]]:
    """贪心：每天从一个种子点出发，沿 03 的高分关联边走，走满容量为止。"""
    cap = PACE_CAP.get(p["pace"], 3)
    adj = kb.adjacency()
    allowed = {lid for lid, _ in ranked[: 50]}
    remaining = [lid for lid, _ in ranked if lid in allowed]
    must = [kb.resolve(x) for x in p.get("must_go", [])]
    must = [x for x in must if x]

    days: List[List[str]] = []
    used: List[str] = []
    for di in range(p["days"]):
        if not remaining:
            break
        seed = None
        while must:
            m = must.pop(0)
            if m in remaining:
                seed = m
                break
        # 兴趣覆盖：后面几天优先把还没覆盖到的兴趣补上
        if seed is None and di > 0:
            uncovered = [i for i in p.get("interests", [])
                         if not any(_loc_matches_interest(kb, x, i) for x in used)]
            if uncovered:
                for lid, _ in ranked:
                    if lid in remaining and any(_loc_matches_interest(kb, lid, i) for i in uncovered):
                        seed = lid
                        break
        if seed is None:
            seed = remaining[0]
        remaining.remove(seed)

        chain = [seed]
        score_map = dict(ranked)
        hours_used = parse_duration_hours(kb.loc_by_id[seed].get("推荐游玩时长"))
        while len(chain) < cap:
            last = chain[-1]
            nxt = None
            neigh = [(c, r) for c, r in adj.get(last, []) if c in remaining and c not in chain]
            neigh.sort(key=lambda t: -((_num(t[1].get("推荐价值评分")) or 0)
                                       + 0.15 * score_map.get(t[0], 0)))
            if neigh:
                nxt = neigh[0][0]
            if nxt is None:
                break
            h = parse_duration_hours(kb.loc_by_id[nxt].get("推荐游玩时长"))
            if hours_used + h > DAILY_HOURS.get(p["pace"], 9):
                break   # 单日游玩时长到顶（还有下一个候选也不排了）
            chain.append(nxt)
            remaining.remove(nxt)
            hours_used += h
        days.append(chain)
        used.extend(chain)
    return days


def _relation_between(kb: KnowledgeBase, a: str, b: str) -> Optional[dict]:
    for r in kb.relations:
        if (r.get("地点A_ID") == a and r.get("地点B_ID") == b) or \
           (r.get("地点A_ID") == b and r.get("地点B_ID") == a):
            return r
    return None


def _ticket_for(loc: dict, p: dict, kb: KnowledgeBase) -> Tuple[Optional[float], Optional[float], str]:
    """返回 (low, high, 说明)。"""
    lid = loc["序号"]
    opts = kb.ticket_options(lid)
    if not opts:
        if loc.get("门票信息") == "免费":
            return 0.0, 0.0, "免费"
        if loc.get("门票信息") == TBD:
            return None, None, TBD
        return None, None, "未找到票价记录"
    student = p["group"].get("has_student_card")
    # 学生票优先（有学生证）
    if student:
        stu = [c for c in opts if "学生" in str(c.get("适用对象", ""))]
        if stu:
            opts = stu
    lows = [_num(c.get("最低价格")) for c in opts]
    highs = [_num(c.get("最高价格")) for c in opts]
    lows = [x for x in lows if x is not None]
    highs = [x for x in highs if x is not None]
    if not lows and not highs:
        return None, None, TBD
    lo = min(lows) if lows else None
    hi = max(highs) if highs else None
    name = opts[0].get("消费项目名称", "")
    return lo, hi, name


def choose_transport(kb: KnowledgeBase, a: str, b: str, pref: str = "公共交通") -> Optional[dict]:
    """按用户交通方式偏好，从 04 表的候选里挑一条。"""
    opts = kb.transport_options(a, b)
    if not opts:
        return None
    pri = {"优先推荐": 0, "可选": 1, "不推荐": 5}
    if pref and pref != "不限":
        want = {
            "公共交通": ("地铁", "公交", "景区接驳", "高铁"),
            "步行": ("步行",),
            "打车": ("出租车", "网约车"),
            "自驾": ("自驾",),
        }.get(pref, ())
        if want:
            hit = [t for t in opts if any(w in str(t.get("交通方式", "")) for w in want)]
            if hit:
                opts = hit
    opts = sorted(opts, key=lambda t: pri.get((t.get("推荐程度") or "").strip(), 3))
    return opts[0] if opts else None


def plan_route(profile: Optional[dict] = None, kb: Optional[KnowledgeBase] = None) -> dict:
    kb = kb or get_kb()
    p = normalize_profile(profile)
    ranked = build_candidates(kb, p)
    day_ids = _build_days(kb, p, ranked)

    days_out = []
    caveats: List[str] = []
    used_relations: List[dict] = []

    for di, ids in enumerate(day_ids, 1):
        # 保持 03 关联决定的顺序（推荐游览顺序），时段只作展示，不重排
        stops, legs = [], []
        for i, lid in enumerate(ids, 1):
            loc = kb.loc_by_id[lid]
            lo, hi, tname = _ticket_for(loc, p, kb)
            ticket_txt = "免费" if (lo == hi == 0) else (
                f"{tname} {lo:g}–{hi:g} 元" if lo is not None and hi is not None and lo != hi
                else f"{tname} {lo:g} 元" if lo is not None else "待核验")
            if lo is None:
                caveats.append(f"{loc['地点名称']} 门票待核验")
            stops.append({
                "order": i, "id": lid, "name": loc.get("地点名称"),
                "cat1": loc.get("一级分类"), "cat2": loc.get("二级分类"),
                "slot": loc.get("推荐时段"),
                "hours": parse_duration_hours(loc.get("推荐游玩时长")),
                "ticket": ticket_txt, "ticket_low": lo, "ticket_high": hi,
                "need_reserve": loc.get("预约要求"),
                "highlight": loc.get("主要特色"),
            })
            if i > 1:
                prev = ids[i - 2]
                rel = _relation_between(kb, prev, lid)
                tr = choose_transport(kb, prev, lid, p.get("transport", "公共交通"))
                minutes = parse_minutes(tr.get("预计交通时间")) if tr else None
                fare = parse_price_range(tr.get("预计交通费用")) if tr else None
                if tr is None:
                    caveats.append(f"{kb.loc_by_id[prev]['地点名称']}→{loc['地点名称']} 无交通记录，按同区估 30 分钟")
                    minutes = minutes or 30
                    fare = fare or (0.0, 6.0)
                else:
                    if minutes is None:
                        minutes = 30
                        caveats.append(f"{tr.get('交通记录ID')} 交通时间待核验，已按 30 分钟兜底")
                    if fare is None:
                        fare = (4.0, 6.0)
                leg = {
                    "from": prev, "to": lid,
                    "mode": tr.get("交通方式") if tr else "待核验",
                    "minutes": minutes, "fare": fare,
                    "record": tr.get("交通记录ID") if tr else "",
                }
                if rel:
                    leg["why"] = rel.get("关联原因")
                    leg["rel_type"] = rel.get("关联类型")
                    if rel not in used_relations:
                        used_relations.append(rel)
                legs.append(leg)

        days_out.append({"day": di, "stops": stops, "legs": legs,
                         "total_hours": sum(s["hours"] for s in stops)})

    itinerary = {
        "profile": p,
        "days": days_out,
        "used_relations": [r.get("序号") for r in used_relations],
        "caveats": list(dict.fromkeys(caveats)),
    }
    itinerary["budget"] = calc_budget(itinerary, kb, p)
    return itinerary


# =========================================================
# 4. 预算
# =========================================================
def calc_budget(itinerary: dict, kb: Optional[KnowledgeBase] = None,
                p: Optional[dict] = None) -> dict:
    kb = kb or get_kb()
    p = p or itinerary.get("profile") or normalize_profile()
    people = max(1, p["group"]["size"])
    days = max(1, len(itinerary.get("days", [])))
    nights = max(0, days - 1)

    items = []
    ticket_lo = ticket_hi = 0.0
    unknown_tickets = 0
    for d in itinerary.get("days", []):
        for s in d.get("stops", []):
            lo, hi = s.get("ticket_low"), s.get("ticket_high")
            if lo is None or hi is None:
                unknown_tickets += 1
                continue
            ticket_lo += lo
            ticket_hi += hi
    items.append({"name": "门票", "low": round(ticket_lo), "high": round(ticket_hi),
                  "basis": f"{sum(len(d['stops']) for d in itinerary.get('days', []))} 个景点，按 05 表票价"
                           + (f"（{unknown_tickets} 个待核验未计入）" if unknown_tickets else "")})

    # 餐饮：05 表「一日餐饮总预算（经济）」80–130 元/人·天
    meal = next((c for c in kb.costs if c.get("消费子类别") == "一日餐饮"), None)
    mlo = _num(meal.get("最低价格")) if meal else None
    mhi = _num(meal.get("最高价格")) if meal else None
    if mlo is None:
        mlo, mhi = 80.0, 130.0
    items.append({"name": "餐饮", "low": round(mlo * people * days), "high": round(mhi * people * days),
                  "basis": f"{mlo:g}–{mhi:g} 元/人·天 × {people} 人 × {days} 天"})

    # 住宿
    per_person_day = (p.get("budget_total") or 99999) / people / days
    if nights <= 0:
        items.append({"name": "住宿", "low": 0, "high": 0, "basis": "一日游，不过夜"})
    elif per_person_day < 300 or p.get("frugal"):
        items.append({"name": "住宿", "low": round(40 * people * nights),
                      "high": round(80 * people * nights),
                      "basis": f"青旅床位 40–80 元/床位·晚 × {people} 人 × {nights} 晚"})
    else:
        rooms = max(1, math.ceil(people / 2))
        items.append({"name": "住宿", "low": round(150 * rooms * nights),
                      "high": round(200 * rooms * nights),
                      "basis": f"连锁/经济型 150–200 元/晚 × {rooms} 间 × {nights} 晚"})

    # 交通：行程里每段的 04 费用，解析失败按地铁 4–6 元
    tlo = thi = 0.0
    for d in itinerary.get("days", []):
        for leg in d.get("legs", []):
            fare = leg.get("fare")
            if fare is None:
                tlo += 4.0
                thi += 6.0
            else:
                tlo += fare[0]
                thi += fare[1]
    items.append({"name": "市内交通", "low": round(tlo), "high": round(thi),
                  "basis": "逐段累加 04 表『预计交通费用』，缺失按地铁 4–6 元/段"})

    total_lo = sum(i["low"] for i in items)
    total_hi = sum(i["high"] for i in items)
    result = {"min": round(total_lo), "max": round(total_hi), "items": items,
              "people": people, "days": days, "nights": nights}
    # 每项占“上限合计”的比例，方便看出钱花在哪
    for it in items:
        it["share"] = (round(it["high"] / total_hi * 100) if total_hi else 0)

    budget = p.get("budget_total")
    if budget:
        if budget < total_lo:
            result["verdict"] = "预算不足"
            result["advice"] = [
                "减少 1 天，或改成一日游",
                "住青旅床位（40–80 元/床位·晚）",
                "多选免费景点（02 表 门票信息=免费）",
                "餐饮按 05 表小吃档（80–130 元/人·天）控制",
            ]
        elif budget < total_hi:
            result["verdict"] = "勉强够"
            result["advice"] = ["按最低档执行，住青旅、少进收费景点"]
        else:
            result["verdict"] = "预算充足"
            result["advice"] = []
    return result


# =========================================================
# 5. 动态调整（局部修复）
# =========================================================
def _clone(it: dict) -> dict:
    return json.loads(json.dumps(it, ensure_ascii=False))


def adjust_plan(itinerary: dict, change: dict, kb: Optional[KnowledgeBase] = None) -> dict:
    """
    change 支持：
      {"budget": 500}            改总预算
      {"pace": "relaxed"}        改节奏（删掉每天的点）
      {"rainy": True}            把当天的自然风光换成博物馆
      {"remove": "回民街"}        删掉一个点
      {"add": "兵马俑"}           加一个点
    """
    kb = kb or get_kb()
    it = _clone(itinerary)
    p = normalize_profile(it.get("profile") or {})
    changes: List[str] = []

    if "budget" in change and change["budget"] is not None:
        p["budget_total"] = _num(change["budget"])
        changes.append(f"预算改为 {p['budget_total']:g} 元")

    if change.get("pace") in PACE_CAP and change["pace"] != p.get("pace"):
        p["pace"] = change["pace"]
        cap = PACE_CAP[p["pace"]]
        for d in it["days"]:
            while len(d["stops"]) > cap:
                s = d["stops"].pop()
                d["legs"] = [l for l in d["legs"] if l.get("to") != s["id"]]
                changes.append(f"第{d['day']}天 删去『{s['name']}』（节奏调为 {PACE_LABEL[p['pace']]}）")
            d["total_hours"] = sum(x.get("hours", 0) for x in d["stops"])

    if change.get("rainy"):
        used = {s["id"] for d in it["days"] for s in d["stops"]}
        for d in it["days"]:
            for i, s in enumerate(list(d["stops"])):
                if s.get("cat1") != "自然风光":
                    continue
                # 找同城博物馆候选
                alt = next((l for l in kb.locations
                            if l.get("二级分类") == "博物馆" and l["序号"] not in used), None)
                if alt:
                    d["stops"][i] = {
                        **s, "id": alt["序号"], "name": alt.get("地点名称"),
                        "cat1": alt.get("一级分类"), "cat2": alt.get("二级分类"),
                        "slot": alt.get("推荐时段"),
                        "hours": parse_duration_hours(alt.get("推荐游玩时长")),
                        "highlight": alt.get("主要特色"),
                    }
                    used.add(alt["序号"])
                    changes.append(f"第{d['day']}天 下雨：『{s['name']}』→『{alt.get('地点名称')}』（博物馆，室内）")
                    break

    if change.get("remove"):
        rid = kb.resolve(change["remove"]) or change["remove"]
        for d in it["days"]:
            before = len(d["stops"])
            d["stops"] = [s for s in d["stops"] if s["id"] != rid]
            d["legs"] = [l for l in d["legs"] if l.get("from") != rid and l.get("to") != rid]
            if len(d["stops"]) != before:
                _rebuild_legs_for_day(kb, d, p)
                d["total_hours"] = sum(x.get("hours", 0) for x in d["stops"])
                changes.append(f"第{d['day']}天 删去『{kb.loc_by_id.get(rid, {}).get('地点名称', rid)}』")
                break

    if change.get("add"):
        nid = kb.resolve(change["add"])
        if nid:
            used = {s["id"] for d in it["days"] for s in d["stops"]}
            if nid in used:
                changes.append("该地点已在行程中")
            elif not it["days"]:
                changes.append("当前行程为空，请先生成行程再添加地点")
            else:
                target = next((d for d in it["days"] if len(d["stops"]) < PACE_CAP[p["pace"]]), it["days"][-1])
                loc = kb.loc_by_id[nid]
                lo, hi, tname = _ticket_for(loc, p, kb)
                target["stops"].append({
                    "order": len(target["stops"]) + 1, "id": nid, "name": loc.get("地点名称"),
                    "cat1": loc.get("一级分类"), "cat2": loc.get("二级分类"),
                    "slot": loc.get("推荐时段"),
                    "hours": parse_duration_hours(loc.get("推荐游玩时长")),
                    "ticket": f"{tname} {lo:g}元" if lo is not None else "待核验",
                    "ticket_low": lo, "ticket_high": hi,
                    "need_reserve": loc.get("预约要求"), "highlight": loc.get("主要特色"),
                })
                # 🌟 新加的点要重算当天交通段，否则没有交通方式/费用，预算也少算
                _rebuild_legs_for_day(kb, target, p)
                target["total_hours"] = sum(x.get("hours", 0) for x in target["stops"])
                changes.append(f"第{target['day']}天 新增『{loc.get('地点名称')}』")

    it["profile"] = p
    it["budget"] = calc_budget(it, kb, p)
    it["changes"] = changes
    return it


def parse_adjustment_text(text: str) -> dict:
    """把一句“调整需求”变成 adjust_plan 的 change 字典。"""
    t = (text or "").strip()
    ch = {}
    m = re.search(r"预算\D{0,4}(\d+)", t) or re.search(r"(\d+)\s*(?:元|块)", t)
    if m:
        ch["budget"] = float(m.group(1))
    if any(k in t for k in ("下雨", "雨天", "下雪")):
        ch["rainy"] = True
    if any(k in t for k in ("太赶", "太累", "轻松", "别太赶")):
        ch["pace"] = "relaxed"
    if any(k in t for k in ("紧凑", "特种兵")):
        ch["pace"] = "intensive"
    m = re.search(r"(?:不去|不想去|去掉|删掉|别去|避开)([\u4e00-\u9fa5A-Za-z0-9（）()]+)", t)
    if m:
        ch["remove"] = m.group(1).strip()
    m = re.search(r"(?:必须去|一定要去|加上|增加|(?<!不)想去)([\u4e00-\u9fa5A-Za-z0-9（）()]+)", t)
    if m and "不去" not in t[:m.start()]:
        ch["add"] = m.group(1).strip()
    return ch



# =========================================================
# 5.5 多轮画像 · 槽位抽取 · ProfileState
# =========================================================
def extract_slots(text: str) -> dict:
    """从一句话里抽出能确定的槽位（不依赖“规划”关键词，供多轮追问用）。"""
    t = (text or "").strip()
    out: Dict[str, Any] = {}
    if not t:
        return out

    m = re.search(r"([一二两三四五六七\d]+)\s*[天日]", t)
    if m:
        n = _cn_to_int(m.group(1))
        if n:
            out["days"] = max(1, min(n, 5))
    elif "周末" in t:
        out["days"] = 2

    m = re.search(r"预算\D{0,6}(\d+)", t) or re.search(r"(\d+)\s*(?:元|块)", t)
    if m:
        out["budget_total"] = float(m.group(1))

    grp = {}
    if any(k in t for k in ("情侣", "男朋友", "女朋友")):
        grp.update(type="couple", size=2)
    if any(k in t for k in ("一个人", "独自", "单人")):
        grp.update(type="solo", size=1)
    if any(k in t for k in ("亲子", "带娃", "带孩子", "一家")):
        grp.update(type="family", with_children=True)
    m = re.search(r"(?<![均每])(\d+)\s*(?:个)?人", t) or re.search(r"([一二两三四五六七八九十\d]+)\s*(?:个|位)(?:人)?", t)
    if m:
        n = _cn_to_int(m.group(1))
        if n:
            grp["size"] = max(1, min(n, 8))
    if any(k in t for k in ("学生证", "学生党", "大学生", "学生")):
        grp["has_student_card"] = True
    if grp:
        out["group"] = grp

    hits = [i for i in INTEREST_RULES if i in t]
    if hits:
        out["interests"] = hits

    if any(k in t for k in ("地铁", "公交", "公共交通")):
        out["transport"] = "公共交通"
    if any(k in t for k in ("打车", "网约车", "出租车")):
        out["transport"] = "打车"
    if any(k in t for k in ("自驾", "开车")):
        out["transport"] = "自驾"
    if "步行" in t:
        out["transport"] = "步行"

    sp = []
    if "老人" in t: sp.append("带老人")
    if any(k in t for k in ("小孩", "儿童", "孩子")): sp.append("带儿童")
    if any(k in t for k in ("少走路", "不想走太多", "别走太多")): sp.append("少走路")
    if sp:
        out["special"] = sp

    m = re.search(r"(?:不想去|不去|别去|避开)([\u4e00-\u9fa5A-Za-z0-9（）()]+)", t)
    if m:
        out.setdefault("avoid", []).append(m.group(1).strip())
    m = re.search(r"(?:必须去|一定要去|(?<!不)想去)([\u4e00-\u9fa5A-Za-z0-9（）()]+)", t)
    if m and "不去" not in t[:m.start()]:
        out.setdefault("must_go", []).append(m.group(1).strip())

    if any(k in t for k in ("轻松", "不累", "不太累", "不想太累", "别太赶")):
        out["pace"] = "relaxed"
    if any(k in t for k in ("紧凑", "特种兵")):
        out["pace"] = "intensive"
    return out


SLOT_QUESTIONS = {
    "days": "计划玩几天？",
    "budget_total": "总预算大概多少（一行人合计）？",
    "interests": "更想要哪类体验？（历史 / 美食 / 自然 / 拍照 / 夜游 / 购物，可多选）",
    "group": "几个人、和谁一起？（独自 / 情侣 / 朋友 / 家庭）",
}


class ProfileState:
    """多轮画像：只增不减；记住用户已确认过的条件。"""

    def __init__(self, profile: Optional[dict] = None):
        self.data: Dict[str, Any] = dict(profile or {})
        self.history: List[str] = []

    # 每轮把新说法并进去；只覆盖用户明确说到的槽位
    def update(self, text: str) -> dict:
        got = extract_slots(text)
        for k, v in got.items():
            if k == "group":
                self.data.setdefault("group", {}).update(v)
            elif k in ("interests", "avoid", "must_go", "special"):
                prev = self.data.get(k) or []
                self.data[k] = list(dict.fromkeys(prev + list(v)))
            else:
                self.data[k] = v
        self.history.append(text or "")
        return got

    def profile(self) -> dict:
        return normalize_profile(self.data)

    def missing_slots(self) -> List[str]:
        miss = []
        if not self.data.get("days"):
            miss.append("days")
        if self.data.get("budget_total") is None:
            miss.append("budget_total")
        if not self.data.get("interests"):
            miss.append("interests")
        g = self.data.get("group") or {}
        if not g or not (g.get("size") or g.get("type")):
            miss.append("group")
        return miss

    def next_question(self) -> str:
        miss = self.missing_slots()
        return SLOT_QUESTIONS.get(miss[0], "") if miss else ""

    def summary(self) -> str:
        p = self.profile()
        g = p["group"]
        bits = [f"{p['days']}天"]
        if p.get("budget_total"):
            bits.append(f"预算{p['budget_total']:g}元")
        bits.append(f"{g.get('size', 2)}人/{GROUP_LABEL.get(g.get('type'), '')}")
        bits.append("兴趣：" + "、".join(p.get("interests") or []))
        if p.get("transport"):
            bits.append("交通：" + p["transport"])
        if p.get("special"):
            bits.append("特殊：" + "、".join(p["special"]))
        return " · ".join(bits)


# =========================================================
# 5.6 超预算时的替代方案
# =========================================================
def _stop_from_loc(kb: KnowledgeBase, loc: dict, p: dict, order: int = 0) -> dict:
    lid = loc["序号"]
    lo, hi, tname = _ticket_for(loc, p, kb)
    ticket_txt = "免费" if (lo == hi == 0) else (
        f"{tname} {lo:g} 元" if lo == hi else f"{tname} {lo:g}–{hi:g} 元") if lo is not None else "待核验"
    return {
        "order": order, "id": lid, "name": loc.get("地点名称"),
        "cat1": loc.get("一级分类"), "cat2": loc.get("二级分类"),
        "slot": loc.get("推荐时段"),
        "hours": parse_duration_hours(loc.get("推荐游玩时长")),
        "ticket": ticket_txt, "ticket_low": lo, "ticket_high": hi,
        "need_reserve": loc.get("预约要求"), "highlight": loc.get("主要特色"),
    }


def _rebuild_legs_for_day(kb: KnowledgeBase, day: dict, p: dict) -> None:
    """换了景点之后，重算当天的交通段（否则 legs 还指向旧景点）。"""
    legs = []
    stops = day.get("stops", [])
    for i in range(1, len(stops)):
        a, b = stops[i - 1]["id"], stops[i]["id"]
        rel = _relation_between(kb, a, b)
        tr = choose_transport(kb, a, b, p.get("transport", "公共交通"))
        minutes = parse_minutes(tr.get("预计交通时间")) if tr else None
        fare = parse_price_range(tr.get("预计交通费用")) if tr else None
        leg = {
            "from": a, "to": b,
            "mode": tr.get("交通方式") if tr else "待核验",
            "minutes": minutes if minutes is not None else 30,
            "fare": fare if fare else (0.0, 6.0),
            "record": tr.get("交通记录ID") if tr else "",
        }
        if rel:
            leg["why"] = rel.get("关联原因")
            leg["rel_type"] = rel.get("关联类型")
        legs.append(leg)
    day["legs"] = legs


def trim_for_budget(itinerary: dict, kb: Optional[KnowledgeBase] = None):
    """超预算时按代价从小到大替换：住宿→青旅、收费景点→同主题免费、再不够就减点。"""
    kb = kb or get_kb()
    it = _clone(itinerary)
    p = normalize_profile(it.get("profile") or {})
    budget = p.get("budget_total")
    msgs: List[str] = []
    if not budget:
        return it, ["没有设置预算，无法判断是否超支"]
    if it["budget"]["max"] <= budget:
        return it, ["当前方案最高估算未超预算，无需调整"]

    # 1) 住宿 → 青旅
    if not p.get("frugal") and len(it["days"]) > 1:
        p["frugal"] = True
        it["profile"] = p
        it["budget"] = calc_budget(it, kb, p)
        msgs.append("住宿改为青旅床位（40–80 元/床位·晚）")

    # 2) 收费景点 → 同主题免费点（按票价从高到低换）
    while it["budget"]["max"] > budget:
        used = {s["id"] for d in it["days"] for s in d["stops"]}
        paid = [(s.get("ticket_high") or 0, d, i)
                for d in it["days"] for i, s in enumerate(d["stops"])
                if (s.get("ticket_high") or 0) > 0]
        if not paid:
            break
        paid.sort(key=lambda x: -x[0])
        _, day, idx = paid[0]
        old = day["stops"][idx]
        alt = None
        for loc in kb.locations:
            if loc["序号"] in used or loc.get("门票信息") != "免费":
                continue
            if loc.get("一级分类") != old.get("cat1"):
                continue
            alt = loc
            break
        if alt is None:
            break
        day["stops"][idx] = _stop_from_loc(kb, alt, p, idx + 1)
        _rebuild_legs_for_day(kb, day, p)
        msgs.append(f"『{old['name']}』(收费) → 『{alt['地点名称']}』(免费，同主题)")
        it["budget"] = calc_budget(it, kb, p)

    if it["budget"]["max"] > budget and it["days"]:
        msgs.append("仍然超出，请考虑减少 1 天，或把「必去」换近一点的地点")
    return it, msgs


# =========================================================
# 5.7 基于反馈的动态调整（分类级）
# =========================================================
CATEGORY_WORDS = {
    "博物馆": ("cat2", "博物馆"),
    "自然": ("cat1", "自然风光"),
    "山": ("cat1", "自然风光"),
    "购物": ("cat1", "商业购物"),
    "商场": ("cat1", "商业购物"),
}


def apply_feedback(itinerary: dict, text: str, kb: Optional[KnowledgeBase] = None):
    """对一句话反馈做局部调整，返回 (新行程, 调整说明列表)。"""
    kb = kb or get_kb()
    t = (text or "").strip()
    if not t:
        return itinerary, ["没有收到调整内容"]

    # ① 便宜 / 超预算
    if any(k in t for k in ("贵", "便宜", "省钱", "超预算", "超支", "预算超")):
        return trim_for_budget(itinerary, kb)

    # ② 第 X 天太赶 → 只改那一天
    m = re.search(r"第([一二三四五\d]+)天", t)
    if m and any(k in t for k in ("赶", "累", "轻松", "松快")):
        day_no = _cn_to_int(m.group(1))
        it = _clone(itinerary)
        d = next((x for x in it["days"] if x["day"] == day_no), None)
        if d and len(d["stops"]) > 1:
            s = d["stops"].pop()
            d["legs"] = [l for l in d.get("legs", []) if l.get("to") != s["id"]]
            d["total_hours"] = sum(x.get("hours", 0) for x in d["stops"])
            it["budget"] = calc_budget(it, kb, normalize_profile(it.get("profile")))
            return it, [f"第{day_no}天 去掉『{s['name']}』，当天只剩 {len(d['stops'])} 个点"]

    # ③ 不去某类（博物馆/自然/购物）
    if any(k in t for k in ("不想去", "不去", "别去", "不要")):
        cat = None
        for w, (field, val) in CATEGORY_WORDS.items():
            if w in t:
                cat = (field, val)
                break
        if cat:
            it = _clone(itinerary)
            field = {"cat2": "二级分类", "cat1": "一级分类"}[cat[0]]
            used = {s["id"] for d in it["days"] for s in d["stops"]}
            changed = []
            for d in it["days"]:
                # 🌟 重建列表而不是边遍历边 pop，避免副本索引和原列表错位删错点
                new_stops = []
                for s in d["stops"]:
                    if s.get(cat[0]) != cat[1]:
                        new_stops.append(s)
                        continue
                    alt = next((l for l in kb.locations
                                if l["序号"] not in used and field in l
                                and l.get(field) != cat[1]), None)
                    if alt:
                        new_stops.append(_stop_from_loc(kb, alt, it["profile"], len(new_stops) + 1))
                        used.add(alt["序号"])
                        changed.append(f"『{s['name']}』→『{alt['地点名称']}』")
                    else:
                        used.discard(s["id"])
                        changed.append(f"删去『{s['name']}』")
                d["stops"] = new_stops
                for i, s in enumerate(d["stops"], 1):
                    s["order"] = i
                d["total_hours"] = sum(x.get("hours", 0) for x in d["stops"])
            if not changed:
                return itinerary, [f"当前行程里没有「{t[-4:]}」类的地点，无需调整"]
            for d in it["days"]:
                _rebuild_legs_for_day(kb, d, it["profile"])
            it["budget"] = calc_budget(it, kb, it["profile"])
            return it, ["按类别替换：" + "；".join(changed)]

    # ④ 其余走通用算子
    ch = parse_adjustment_text(t)
    if ch:
        return adjust_plan(itinerary, ch, kb), [f"已按你的要求调整（{t}）"]
    return itinerary, ["没识别到可执行的调整。可以试试：便宜一点 / 第2天太赶 / 不想去博物馆 / 预算500"]


# =========================================================
# 6. 文本 → 画像（给聊天入口用）
# =========================================================
_CN_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7,
           "八": 8, "九": 9, "十": 10}


def _cn_to_int(s: str) -> Optional[int]:
    if s.isdigit():
        return int(s)
    return _CN_NUM.get(s)


def parse_profile_from_text(text: str, base: Optional[dict] = None) -> Optional[dict]:
    """从一句自然语言里抽画像；识别不到规划/预算意图就返回 None。"""
    t = (text or "").strip()
    if not t:
        return None
    planning = any(k in t for k in ("规划", "行程", "安排", "路线", "几天", "一日游", "两日游",
                                    "三日游", "怎么玩", "玩两天", "玩三天", "周末", "假期"))
    if not planning:
        return None

    p = normalize_profile(base or {})
    m = re.search(r"([一二两三四五六七\d]+)\s*[天日]", t)
    if m:
        d = _cn_to_int(m.group(1))
        if d:
            p["days"] = max(1, min(d, 5))
    elif "周末" in t:
        p["days"] = 2

    m = re.search(r"预算\D{0,6}(\d+)", t) or re.search(r"(\d+)\s*(?:元|块)", t)
    if m:
        p["budget_total"] = float(m.group(1))

    if any(k in t for k in ("学生证", "学生党", "大学生")):
        p["group"]["has_student_card"] = True
    if "情侣" in t or "男朋友" in t or "女朋友" in t:
        p["group"].update(type="couple", size=2)
    if "一个人" in t or "独自" in t or "单人" in t:
        p["group"].update(type="solo", size=1)
    if "亲子" in t or "带娃" in t or "带孩子" in t or "一家" in t:
        p["group"].update(type="family", size=3, with_children=True)
    m = re.search(r"(?<![均每])(\d+)\s*(?:个)?人", t)
    if m:
        p["group"]["size"] = max(1, min(int(m.group(1)), 8))

    if any(k in t for k in ("不累", "轻松", "悠闲", "别太赶", "不太累", "不想太累")):
        p["pace"] = "relaxed"
    if any(k in t for k in ("紧凑", "特种兵")):
        p["pace"] = "intensive"

    for k in ("历史", "美食", "自然", "拍照", "夜游", "购物"):
        if k in t:
            if k not in p["interests"]:
                p["interests"] = p["interests"] + [k] if p["interests"] != ["历史", "美食"] else [k]
    return p


def try_plan_from_text(text: str) -> str:
    """llm_client 钩子：是规划类问题就返回 markdown 方案，否则返回空串。"""
    p = parse_profile_from_text(text)
    if not p:
        return ""
    try:
        it = plan_route(p)
        return format_plan_markdown(it)
    except Exception as exc:  # 决策层异常不能拖垮问答
        print(f"[Planner] 生成失败：{exc}")
        return ""


# =========================================================
# 7. 输出
# =========================================================
def format_plan_markdown(it: dict) -> str:
    p = it.get("profile", {})
    g = p.get("group", {})
    lines = []
    lines.append(f"## 🧭 {p.get('days', 1)} 天 {max(0, p.get('days', 1) - 1)} 夜 · "
                 f"{GROUP_LABEL.get(g.get('type'), '出行')} {g.get('size', 2)} 人 · "
                 f"兴趣：{'、'.join(p.get('interests', []))}")
    if p.get("budget_total"):
        lines.append(f"预算上限：{p['budget_total']:g} 元 · 节奏：{PACE_LABEL.get(p.get('pace'), '标准')}")
    lines.append("")

    for d in it.get("days", []):
        lines.append(f"### Day {d['day']}")
        for i, s in enumerate(d["stops"], 1):
            lines.append(f"{i}. **{s['name']}** — {s.get('slot','')} · 约 {s.get('hours',2):g} 小时 · "
                         f"门票 {s.get('ticket','待核验')}")
            if s.get("highlight"):
                lines.append(f"   - 看点：{s['highlight']}")
            nr = str(s.get("need_reserve") or "")
            if "预约" in nr and "不需要" not in nr and nr != "待核验":
                lines.append(f"   - ⚠️ {nr}")
        for leg in d.get("legs", []):
            mins = leg.get("minutes")
            fare = leg.get("fare")
            lines.append(f"   🚌 {leg['mode']} → {kb_name(leg['to'])}："
                         f"{mins} 分钟 · {fare[0]:g}–{fare[1]:g} 元")
        lines.append("")

    b = it.get("budget", {})
    lines.append("### 💰 预算（参考区间）")
    for item in b.get("items", []):
        lines.append(f"- {item['name']}：{item['low']}–{item['high']} 元（{item['basis']}）")
    lines.append(f"**合计：约 {b.get('min', 0)}–{b.get('max', 0)} 元**"
                 + (f" · 判定：{b.get('verdict')}" if b.get("verdict") else ""))
    for a in b.get("advice", []):
        lines.append(f"- 建议：{a}")

    if it.get("caveats"):
        lines.append("")
        lines.append("⚠️ 待核验：" + "；".join(it["caveats"][:6]))
    return "\n".join(lines)


def kb_name(lid: str) -> str:
    try:
        return get_kb().loc_by_id.get(lid, {}).get("地点名称", lid)
    except Exception:
        return lid


# =========================================================
# 8. 自测
# =========================================================
if __name__ == "__main__":
    print("记录数：", len(get_kb().locations), "地点 /", len(get_kb().relations), "关联 /",
          len(get_kb().transports), "交通 /", len(get_kb().costs), "消费")
    it = plan_route({"days": 2, "budget_total": 800, "interests": ["历史", "美食"], "pace": "standard"})
    print(format_plan_markdown(it))
    print("\n--- 调整后 ---")
    it2 = adjust_plan(it, {"rainy": True})
    print(it2.get("changes"))
    print(it2["budget"]["min"], it2["budget"]["max"], it2["budget"].get("verdict"))
