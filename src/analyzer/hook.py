"""
Hook pattern classifier — identifies the hook strategy used in the first seconds.

Recognizes 7 hook archetypes commonly found in viral short videos:
- 数字型 (numeric): uses numbers/stats to grab attention
- 反差型 (contrast): surprises with unexpected information
- 痛点型 (pain_point): identifies a relatable problem
- 争议型 (debate): provokes disagreement or discussion
- 悬念型 (cliffhanger): withholds information to build curiosity
- 利益型 (benefit): promises tangible value or reward
- 情绪型 (emotional): triggers strong emotional response

Pure Python — rule-based pattern matching on the opening script text.
"""

from loguru import logger


# ═══════════════════════════════════════════════════════════════
# Hook pattern definitions
# ═══════════════════════════════════════════════════════════════

_HOOK_PATTERNS: dict[str, dict] = {
    "数字型": {
        "keywords": [
            "万", "亿", "%", "倍", "个", "元", "天", "年", "月",
            "第", "排名", "十大", "Top", "TOP", "top",
        ],
        "patterns": [
            r"\d+[万亿千百]",      # "300万", "5亿"
            r"\d+%",               # "90%"
            r"\d+倍",              # "3倍"
            r"第\d+",              # "第1"
            r"\d+[元块]",           # "100元"
            r"[0-9]+",             # Any number at start
            r"[一二三四五六七八九十百千万亿]",  # Chinese numerals
        ],
        "weight": 1.0,
    },
    "反差型": {
        "keywords": [
            "但是", "却", "竟然", "原来", "没想", "居然",
            "不过", "然而", "相反", "实则", "表面",
        ],
        "patterns": [
            r".{0,10}但是.{0,20}",
            r".{0,10}竟然.{0,20}",
            r"以为.{0,15}其实",
            r"看起来.{0,15}实际",
        ],
        "weight": 1.1,
    },
    "痛点型": {
        "keywords": [
            "痛点", "问题", "烦恼", "困扰", "麻烦", "踩坑", "避坑",
            "别再", "不要", "后悔", "难用", "根本", "每次",
            "总是", "一直", "还在", "还在为",
        ],
        "patterns": [
            r"你是不是.{0,15}[？?]",
            r"每次.{0,15}都",
            r"还在.{0,10}[？?]",
            r"别再.{0,10}了",
        ],
        "weight": 0.95,
    },
    "争议型": {
        "keywords": [
            "争议", "反对", "不同意", "等等", "真话", "说实话",
            "有人", "很多人说", "大家都在", "你们觉得",
        ],
        "patterns": [
            r"有人说.{0,20}",
            r"你们觉得.{0,10}[？?]",
            r"我不同意.{0,20}",
            r"说实话.{0,15}",
        ],
        "weight": 0.85,
    },
    "悬念型": {
        "keywords": [
            "秘密", "原因", "真相", "到底", "究竟", "结果",
            "最后", "答案", "揭晓", "没想到的是",
        ],
        "patterns": [
            r".{0,5}为什么.{0,15}[？?]",
            r"怎么.{0,10}的[？?]",
            r"答案.{0,10}",
            r"最后.{0,15}",
            r"结果.{0,10}",
            r"你绝对.{0,10}",
        ],
        "weight": 1.05,
    },
    "利益型": {
        "keywords": [
            "免费", "赚钱", "省钱", "白嫖", "福利", "优惠",
            "变现", "到手", "送", "领", "0元", "便宜",
            "划算", "性价比", "攻略", "方法", "技巧",
        ],
        "patterns": [
            r"免费.{0,15}",
            r"省钱.{0,15}",
            r"\d+[元块].{0,5}到手",
            r"白嫖.{0,15}",
            r"教你.{0,15}",
        ],
        "weight": 0.9,
    },
    "情绪型": {
        "keywords": [
            "哭了", "笑了", "感动", "心疼", "泪目", "扎心",
            "破防", "破大防", "笑死", "绷不住", "忍不了",
            "震惊", "不敢相信", "怎么可能", "太强了", "绝了",
        ],
        "patterns": [
            r"太.{1,3}了",
            r".[哭笑哭].{0,5}了",
            r"我.{0,5}[了啦]",
            r"真的.{0,10}了",
        ],
        "weight": 0.8,
    },
}


# ═══════════════════════════════════════════════════════════════
# Top-level API
# ═══════════════════════════════════════════════════════════════

def classify_hook(
    script_result: dict,
    scenes: list[dict] = None,
    first_sec: float = 5.0,
) -> dict:
    """Classify the hook strategy used in the video opening.

    Args:
        script_result: Script analysis dict from script.py.
        scenes: Scene list (optional, for visual hook analysis).
        first_sec: How many seconds of the opening to analyze (default 5s).

    Returns:
        {
            "type": str,       # Primary hook type (Chinese label)
            "score": float,    # Confidence score 0.0-1.0
            "reason": [str],   # Evidence bullets (Chinese)
            "all_scores": {type: score},  # All type scores
        }
    """
    segments = script_result.get("segments", [])
    full_text = script_result.get("full_text", "")

    # Extract opening text — prefer segment data, fall back to raw text
    if segments:
        early_segs = [
            s for s in segments
            if s.get("start_sec", 99) < first_sec
        ]
        opening_text = " ".join(s.get("text", "") for s in early_segs)
    else:
        opening_text = full_text[:200] if full_text else ""

    if not opening_text.strip():
        logger.info("Hook分析: 无开篇文本，默认利益型")
        return {
            "type": "利益型",
            "score": 0.3,
            "reason": ["未检测到开篇文案，根据视频类型推测"],
            "all_scores": {"利益型": 0.3},
        }

    # Score each hook type
    import re
    scores: dict[str, float] = {}
    evidence: dict[str, list[str]] = {}

    for hook_type, config in _HOOK_PATTERNS.items():
        score = 0.0
        reasons: list[str] = []

        # Keyword matches
        kw_hits = []
        for kw in config["keywords"]:
            if kw in opening_text:
                kw_hits.append(kw)
        if kw_hits:
            kw_score = min(len(kw_hits) * 0.15, 0.5)
            score += kw_score
            reasons.append(f"关键词命中: {', '.join(kw_hits[:4])}")

        # Regex pattern matches
        pattern_hits = 0
        for pattern in config["patterns"]:
            if re.search(pattern, opening_text):
                pattern_hits += 1
        if pattern_hits:
            pattern_score = min(pattern_hits * 0.2, 0.5)
            score += pattern_score
            reasons.append(f"句式匹配: {pattern_hits}处")

        # Apply type weight
        score *= config["weight"]
        score = min(score, 1.0)

        scores[hook_type] = round(score, 2)
        if reasons:
            evidence[hook_type] = reasons

    # Pick best
    if not scores or max(scores.values()) == 0:
        logger.info("Hook分析: 无显著特征，默认利益型")
        return {
            "type": "利益型",
            "score": 0.25,
            "reason": ["开篇文案无明显hook特征"],
            "all_scores": scores,
        }

    best_type = max(scores, key=scores.get)
    best_score = scores[best_type]
    best_reasons = evidence.get(best_type, ["综合评分最优"])

    logger.info(f"Hook类型: {best_type} (置信度: {best_score:.2f})")
    for r in best_reasons:
        logger.debug(f"  - {r}")

    return {
        "type": best_type,
        "score": best_score,
        "reason": best_reasons,
        "all_scores": scores,
    }


# ═══════════════════════════════════════════════════════════════
# Class-based API
# ═══════════════════════════════════════════════════════════════

class HookAnalyzer:
    """Hook pattern analyzer — identifies the hook strategy in video openings.

    Usage:
        analyzer = HookAnalyzer()
        result = analyzer.analyze(script_result, scenes)
    """

    def analyze(
        self,
        script_result: dict,
        scenes: list[dict] = None,
        first_sec: float = 5.0,
    ) -> dict:
        """Analyze and classify the hook pattern.

        Args:
            script_result: Script analysis dict from script.py.
            scenes: Scene list (optional).
            first_sec: Seconds of the opening to analyze.

        Returns:
            {"type": str, "score": float, "reason": [str], "all_scores": dict}
        """
        return classify_hook(script_result, scenes, first_sec)
