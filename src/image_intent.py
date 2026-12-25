# -*- coding: utf-8 -*-
"""
创新点四 · 阶段五：用户图片需求识别（规则 + 词表 + 多轮继承）

放置位置：<项目根>/src/image_intent.py

输入：一句中文旅游问题（可带上一轮 intent）
输出：一个 intent dict：
  needs_image   bool      要不要给图
  spots         [str]     识别到的景点（与 DB `v_image_full.spot_name` 同名 = 可与库对上）
  spot_ids      [str]     这些景点在 place 表里的 place_id（对不上就是空）
  areas         [str]     识别到的具体区域
  scene_types   [str]     受控场景类型（来自 metadata/taxonomy.csv）
  time_of_day   str|None  白天/黄昏日落/夜晚/未确认
  themes        [str]     图片主题词（夜景、内部、喷泉…）
  query_type    str       none | specific | overall | generic
  requested_count int|None 用户点名的图片张数（“给我两张钟楼的图片”→2）
  unresolved    [str]     没对上但用户提到的景点（不强行匹配）
  clip_query    str       给 CLIP 的文本
  inherited     bool      是否继承了上一轮的条件
  confidence    float
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------
# 词表（scene_type 的取值来自 metadata/taxonomy.csv，这里是关键词映射）
# ---------------------------------------------------------------
SCENE_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "内部展厅/坑道": ("里面", "内部", "内景", "展厅", "坑道", "坑内", "馆内", "展馆",
                    "陶俑", "铜车马", "兵马俑坑", "墓道", "地宫", "地下博物馆",
                    "地下遗址", "地下展厅"),
    "建筑外观": ("外观", "外景", "城楼", "门楼", "城墙长什么样", "塔身", "建筑", "立面"),
    "整体全景": ("整体", "全景", "全貌", "俯瞰", "远景"),
    "入口/售票": ("入口", "门口", "大门", "检票", "售票", "游客中心"),
    "细节特写": ("细节", "特写", "局部", "雕刻", "纹样", "雕塑", "近景",
                 "碑刻", "碑文", "碑石", "石刻", "铭文", "砖雕"),
    "街区街景": ("街区", "街道", "步行街", "街景", "巷子"),
    "活动演出": ("演出", "表演", "喷泉", "灯光秀", "长恨歌", "摔碗酒", "巡游"),
    "游玩体验": ("骑行", "骑车", "骑", "登塔", "游船", "体验"),
    "美食餐饮": ("美食", "好吃", "吃什么", "小吃", "吃的", "餐厅", "泡馍", "肉夹馍",
                 "凉皮", "甑糕", "biang", "羊肉", "夜市"),
    "交通换乘": ("地铁", "公交", "打车", "交通", "换乘", "站牌", "几号线"),
    "周边环境": ("周边", "附近", "环境"),
    "人群排队": ("排队", "人多", "人流", "拥挤"),
    "文创商品": ("文创", "纪念品", "特产", "商品"),
}

TIME_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "夜晚": ("夜晚", "晚上", "夜景", "夜间", "夜游", "亮灯", "天黑", "夜市"),
    "黄昏日落": ("黄昏", "日落", "傍晚", "夕阳", "晚霞"),
    "白天": ("白天", "日景", "日光", "大白天"),
}

# 泛化主题词：用户没点名具体景点、但点名了"哪一类"图（如"博物馆的图片"）。
# 键 = 用于标签/描述匹配的短词（LIKE 召回 + 打分都用它），值 = 查询里的触发词。
# 只放能稳定命中库里标签/描述的词，避免误伤普通查询。
TOPIC_TERMS: Dict[str, Tuple[str, ...]] = {
    "博物": ("博物馆", "博物院", "展览馆", "看展", "展馆"),
    "公园": ("公园",),
    "寺": ("寺庙", "寺院"),
}

# 只要出现就"多半想要图"的视觉线索
IMAGE_CUES = (
    "图片", "照片", "看图", "图呢", "实拍", "看看", "看一下", "长什么样", "什么样", "什么样子", "什么模样",
    "长啥样", "啥样", "的图", "给我看",
    "外观", "内景", "夜景", "拍照", "机位", "好看", "美吗", "风景", "景色",
    "值得看", "值得去", "出片", "好玩吗", "有什么好玩", "有什么好看", "参观", "里面",
    "好吃", "有什么景点", "哪些景点", "出入口",
)
# 明显是"要文字/要办事"的物流型问题
NO_IMAGE_CUES = (
    "怎么去", "怎么坐", "怎么走", "几号线", "坐地铁", "坐公交", "打车", "多久", "多远",
    "怎么预约", "要预约吗", "几点", "开放时间", "营业时间", "闭馆", "周几闭馆",
    "门票多少", "多少钱", "票价", "价格", "预算", "花多少", "住在", "酒店在哪",
    "住宿多少钱", "电话", "地址", "怎么买票",
)
# 没有景点名的"泛推荐"也算要图
GENERIC_IMAGE_CUES = (
    "玩的地方", "好玩的地方", "去哪玩", "值得去的地方", "景点推荐", "推荐景点",
    "好玩的", "适合拍照", "哪里好看", "看夜景",
)

# 「钟楼地铁站」「大雁塔公交站」里的钟楼/大雁塔是交通设施名的一部分，
# 不能把它们当成景点去做 spot 硬过滤（否则会误杀真正的车站照片）。
_TRANSIT_FACILITY_WORDS = (
    "地铁站", "地铁口", "地铁出入口", "公交站", "公交站台", "公交车站",
)

# 用户会直接点名的具体演出/专有主题。它们不是景点名，单靠“活动演出”
# 这类泛场景召回会把别的演出/喷泉图当成答案。这里只负责识别，检索时
# 再要求候选的图片名/描述/标签里真的出现这个名字；以后补了对应图片
# 就会自动通过，不需要改逻辑。
_NAMED_VISUAL_SUBJECTS = (
    "长恨歌", "驼铃传奇", "西安千古情", "复活的军团", "大唐女皇",
    # 具体菜品也是“有名有姓”的主题：问肉夹馍不能拿羊肉泡馍充数。
    # 检索会要求候选的图名/描述/标签含这个词；库里没有对应图就返回空。
    "肉夹馍", "羊肉泡馍", "泡馍", "凉皮", "甑糕", "biang", "羊肉",
    "锅盔", "油泼面", "肉丸胡辣汤", "胡辣汤", "灌汤包", "酸梅汤", "烤肉",
    "葫芦鸡", "葫芦头", "酸汤水饺", "臊子面",
)

_CN_DIGITS = {
    "零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9,
}
_COUNT_RE = re.compile(
    r"(?<![\d一二两三四五六七八九十])([0-9]{1,2}|[一二两三四五六七八九十]{1,2})\s*(?:张|幅)")


def _to_count(token: str) -> Optional[int]:
    if token.isdigit():
        return int(token)
    if "十" in token:
        left, _, right = token.partition("十")
        tens = _CN_DIGITS.get(left, 1) if left else 1
        ones = _CN_DIGITS.get(right, 0) if right else 0
        return tens * 10 + ones
    # “两三张”“三四张”是口语里的约数，按上限取（例如“来两三张”最多给 3 张）。
    if len(token) == 2 and all(ch in _CN_DIGITS for ch in token):
        first, second = _CN_DIGITS[token[0]], _CN_DIGITS[token[1]]
        if second == first + 1:
            return second
    return _CN_DIGITS.get(token)


def parse_requested_image_count(query: str) -> Optional[int]:
    """解析“给我两张钟楼的图片”里的张数；只认 1–9，避免异常 top_k。"""
    m = _COUNT_RE.search(query or "")
    if not m:
        return None
    try:
        n = _to_count(m.group(1))
    except (TypeError, ValueError):
        return None
    return n if n and 1 <= n <= 9 else None


def _load_spot_aliases(conn=None, project_root: Optional[Path] = None) -> Dict[str, str]:
    """别名 -> 规范景点名（优先用 DB 里的 spot 名）。"""
    root = Path(project_root or PROJECT_ROOT)
    alias: Dict[str, str] = {}

    def add(a: str, canonical: str):
        a = (a or "").strip()
        # 城市名不能当景点别名（FAQ 里有「砂之船（西安）奥莱」这种名字）
        if a in ("西安", "西安市", "陕西", "陕西省"):
            return
        if len(a) >= 2:
            alias.setdefault(a, canonical)

    # 1) 图片库 place 表里实际有的 spot（最重要）
    if conn is not None:
        try:
            for r in conn.execute("SELECT name, aliases FROM place WHERE level='spot'"):
                name = r["name"]
                add(name, name)
                for part in re.split(r"[；;、,，]", r["aliases"] or ""):
                    add(part, name)
                inner = re.findall(r"[（(]([^）)]+)[）)]", name)
                for x in inner:
                    add(x, name)
        except Exception:
            pass

    # 2) FAQ 02 表的 100 个地点名 + 别名
    faq = root / "knowledge" / "faq.json"
    if faq.exists():
        try:
            data = json.loads(faq.read_text(encoding="utf-8"))
            for x in data:
                if "地点名称" in x:
                    name = str(x.get("地点名称", "")).strip()
                    if not name:
                        continue
                    add(name, name)
                    for part in re.split(r"[；;、,，]", str(x.get("别名", ""))):
                        add(part, name)
                    for inn in re.findall(r"[（(]([^）)]+)[）)]", name):
                        add(inn, name)
        except Exception:
            pass

    # 3) 阶段三的 spot_short（短名 -> 全名）
    tax = root / "metadata" / "taxonomy.csv"
    if tax.exists():
        try:
            with tax.open("r", encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    if row.get("dimension") == "spot_short":
                        add(row.get("value", ""), row.get("definition", ""))
        except Exception:
            pass

    # 4) 兜底：去掉"步行街"之类后缀
    for a, c in list(alias.items()):
        for suf in ("步行街", "非遗美食街"):
            if a.endswith(suf) and len(a) > len(suf) + 1:
                add(a[: -len(suf)], c)
    return alias


def _match_spots(query: str, aliases: Dict[str, str]) -> List[str]:
    """最长匹配 + 不重叠的 span：'大雁塔北广场' 不会同时算成 '大雁塔'。"""
    spans = []
    for a in sorted(aliases, key=len, reverse=True):
        start = 0
        while True:
            i = query.find(a, start)
            if i < 0:
                break
            spans.append((i, i + len(a), a))
            start = i + 1
    spans.sort(key=lambda x: (x[0], -(x[1] - x[0])))
    chosen, occupied = [], []
    for s, e, a in spans:
        if any(not (e <= os_ or s >= oe_) for os_, oe_ in occupied):
            continue
        occupied.append((s, e))
        chosen.append((s, aliases[a]))
    # 按出现顺序去重
    out = []
    for _, c in sorted(chosen):
        if c not in out:
            out.append(c)
    return out


class ImageIntentAnalyzer:
    def __init__(self, conn=None, project_root: Optional[str | Path] = None,
                 spot_aliases: Optional[Dict[str, str]] = None):
        self.conn = conn
        self.root = Path(project_root or PROJECT_ROOT)
        self.aliases = spot_aliases if spot_aliases is not None else _load_spot_aliases(conn, self.root)
        self.area_aliases = self._load_area_aliases()

    def _load_area_aliases(self) -> Dict[str, str]:
        out: Dict[str, str] = {}
        if self.conn is None:
            return out
        try:
            for r in self.conn.execute("SELECT name FROM place WHERE level='area'"):
                n = r["name"]
                out[n] = n
                for inner in re.findall(r"[（(]([^）)]+)[）)]", n):
                    if len(inner) >= 2:
                        out[inner] = n
                head = n.split("（")[0].split("(")[0]
                if len(head) >= 2 and head != n:
                    out[head] = n
        except Exception:
            pass
        return out

    # -----------------------------------------------------------
    def analyze(self, query: str, previous: Optional[dict] = None) -> dict:
        q = (query or "").strip()
        if not q:
            return self._empty(q, "empty query")

        spots = _match_spots(q, self.aliases)
        areas = _match_spots(q, self.area_aliases) if self.area_aliases else []
        requested_count = parse_requested_image_count(q)
        named_subjects = [x for x in _NAMED_VISUAL_SUBJECTS if x in q]

        scene_types, themes, matched_kw = [], [], []
        for scene, kws in SCENE_KEYWORDS.items():
            hit = [k for k in kws if k in q]
            if hit:
                scene_types.append(scene)
                themes.extend(hit)
                matched_kw.extend(hit)

        time_of_day = None
        time_hits = []
        for t, kws in TIME_KEYWORDS.items():
            hit = [k for k in kws if k in q]
            if hit:
                time_hits.append((t, hit))
                matched_kw.extend(hit)
        # “白天和晚上哪个好看”同时在比较两个时段：不能只取词表里靠前的
        # “夜晚”然后拿夜晚去硬过滤，否则会一张都不剩。多时段时不锁时段。
        if len(time_hits) == 1:
            time_of_day = time_hits[0][0]

        # ---- 泛化主题词（"博物馆的图片"里的"博物馆"）----
        # 不是具体景点、也不是场景，但要参与召回和打分，否则主题信息会整个丢掉
        topic_terms: List[str] = []
        for term, triggers in TOPIC_TERMS.items():
            if any(k in q for k in triggers):
                topic_terms.append(term)

        # ---- 多轮继承 ----
        inherited = False
        if previous and not spots and self._looks_like_followup(q):
            psp = previous.get("spots") or []
            if psp:
                spots = list(psp)
                inherited = True
            if not time_of_day and previous.get("time_of_day"):
                time_of_day = previous["time_of_day"]
                inherited = True
            if not scene_types and previous.get("scene_types"):
                # 只在用户这轮没说场景/主题时继承
                if not matched_kw:
                    scene_types = list(previous["scene_types"])
                    inherited = True
            # "西安有哪些好玩的博物馆？" → "给我来几张图片"：
            # 追问没提主题时，把上一轮的主题词（博物/公园/寺）一并继承
            if not topic_terms and previous.get("topic_terms"):
                topic_terms = list(previous["topic_terms"])
                inherited = True

        # 「音乐喷泉」「步行街」等词本身就是景点名的一部分（大雁塔北广场（音乐喷泉））：
        # 这类命中不是用户额外点名的场景，不能拿去硬过滤其它一起问到的景点。
        if spots and scene_types:
            kept_scenes = []
            for sc in scene_types:
                kws = [k for k in SCENE_KEYWORDS.get(sc, ()) if k in q]
                # 只有本次命中的关键词全都能在某个点名景点的名字里找到，
                # 才算「只是名字的一部分」；只要有一个词是用户额外说的场景，就保留。
                if kws and all(any(k in s for s in spots) for k in kws):
                    continue
                kept_scenes.append(sc)
            scene_types = kept_scenes

        # 「钟楼地铁站」「大雁塔公交站」问的是交通设施，不是钟楼/大雁塔这个景点：
        # 清掉景点约束，避免 spot_guard 把真正的车站图片删光。
        if any(w in q for w in _TRANSIT_FACILITY_WORDS):
            spots = []
            if "交通换乘" in scene_types:
                scene_types = [sc for sc in scene_types if sc != "入口/售票"]

        # ---- 判断要不要图 ----
        logistics = any(k in q for k in NO_IMAGE_CUES)
        visual = any(k in q for k in IMAGE_CUES)
        # “来两三张钟楼的图”这种把“图片”缩成“图”的口语说法也应当给图。
        if requested_count and any(k in q for k in ("的图", "图呢", "看图")):
            visual = True
        generic = any(k in q for k in GENERIC_IMAGE_CUES)

        if logistics and not visual and not inherited:
            needs_image = False
            why = "logistics"
        elif visual:
            needs_image = True
            why = "visual_cue"
        elif spots and (scene_types or time_of_day):
            needs_image = True
            why = "spot+scene/time"
        elif inherited:
            needs_image = True
            why = "followup"
        elif generic:
            needs_image = True
            why = "generic"
        else:
            needs_image = False
            why = "no_visual_cue"

        # ---- query_type ----
        if not needs_image:
            qtype = "none"
        elif spots and (scene_types or time_of_day):
            qtype = "specific"
        elif spots:
            qtype = "overall"
        else:
            qtype = "generic"

        # spot_ids：对得上 place 表里的 spot 才填
        spot_ids = []
        unresolved = []
        if self.conn is not None and spots:
            for s in spots:
                row = self.conn.execute(
                    "SELECT place_id FROM place WHERE level='spot' AND name=?", (s,)).fetchone()
                if row:
                    spot_ids.append(row[0])
                else:
                    unresolved.append(s)

        conf = 0.45
        if spots or areas:
            conf += 0.25
        if scene_types or time_of_day:
            conf += 0.15
        if visual:
            conf += 0.15
        conf = round(min(conf, 1.0), 2)

        clip_query = q
        if inherited and (spots or topic_terms):
            # 补上上一轮继承下来的地点/主题，CLIP 语义排序才有上下文
            clip_query = " ".join(spots + topic_terms) + " " + q

        return {
            "query": q,
            "needs_image": needs_image,
            "why": why,
            "spots": spots,
            "spot_ids": spot_ids,
            "areas": areas,
            "scene_types": scene_types,
            "time_of_day": time_of_day,
            "themes": list(dict.fromkeys(themes)),
            # 主题词并入 keywords：召回（LIKE）和 tag/desc 打分都会用到
            "keywords": list(dict.fromkeys(matched_kw + topic_terms)),
            "topic_terms": topic_terms,
            "query_type": qtype,
            "requested_count": requested_count,
            "named_subjects": named_subjects,
            "unresolved": unresolved,
            "clip_query": clip_query.strip(),
            "inherited": inherited,
            "confidence": conf,
        }

    @staticmethod
    def _looks_like_followup(q: str) -> bool:
        if len(q) > 24:
            return False
        cues = ("呢", "那", "还有", "它", "这个", "那里", "换一张", "别的", "再来",
                "再给", "内部", "晚上", "白天", "图")
        return any(c in q for c in cues)

    @staticmethod
    def _empty(q: str, why: str) -> dict:
        return {"query": q, "needs_image": False, "why": why, "spots": [], "spot_ids": [],
                "areas": [], "scene_types": [], "time_of_day": None, "themes": [],
                "keywords": [], "topic_terms": [], "query_type": "none", "unresolved": [],
                "clip_query": q, "inherited": False, "confidence": 0.0,
                "requested_count": None, "named_subjects": []}


# 便捷函数（带缓存 analyzer，避免每次重读 FAQ）
_ANALYZER: Optional[ImageIntentAnalyzer] = None


def get_analyzer(conn=None, project_root: Optional[str | Path] = None) -> ImageIntentAnalyzer:
    global _ANALYZER
    key = (str(project_root or PROJECT_ROOT), id(conn) if conn is not None else None)
    if _ANALYZER is None or getattr(_ANALYZER, "_key", None) != key:
        _ANALYZER = ImageIntentAnalyzer(conn, project_root)
        _ANALYZER._key = key  # type: ignore[attr-defined]
    return _ANALYZER


def analyze_image_intent(query: str, conn=None, previous: Optional[dict] = None,
                         project_root: Optional[str | Path] = None) -> dict:
    return get_analyzer(conn, project_root).analyze(query, previous)


if __name__ == "__main__":
    import sqlite3

    from src.image_database import get_connection

    c = get_connection()
    an = ImageIntentAnalyzer(c)
    tests = [
        "西安有哪些适合大学生去玩的地方？",
        "大唐不夜城晚上好看吗？",
        "兵马俑里面是什么样子的？",
        "洒金桥有什么好吃的？",
        "从钟楼怎么坐地铁去大雁塔？",
        "西安城墙和兵马俑的图片",
    ]
    for t in tests:
        r = an.analyze(t)
        print(f"{t}\n   needs={r['needs_image']} type={r['query_type']} spots={r['spots']} "
              f"scenes={r['scene_types']} time={r['time_of_day']} why={r['why']}")
