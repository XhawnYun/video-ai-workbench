"""Phase 2.1.1: Unified Chinese text normalization — traditional→simplified, cleanup."""
import re

# Traditional → Simplified character mapping (Phase 2.1.1)
# Only chars where simplified form DIFFERS from traditional
T2S_MAP = {
    "沒": "没", "這": "这", "劇": "剧", "終": "终", "於": "于",
    "輕": "轻", "鬆": "松", "還": "还", "傳": "传", "達": "达",
    "壞": "坏", "讓": "让", "搶": "抢", "蚊": "吻", "稱": "称",
    "舊": "旧", "後": "后", "義": "义", "說": "说", "來": "来",
    "們": "们", "個": "个", "時": "时", "會": "会", "裡": "里",
    "裏": "里", "過": "过", "對": "对", "開": "开", "關": "关",
    "頭": "头", "為": "为", "實": "实", "體": "体", "現": "现",
    "點": "点", "臺": "台", "檯": "台", "颱": "台", "麼": "么",
    "麽": "么", "寧": "宁", "確": "确", "愛": "爱", "門": "门",
    "學": "学", "機": "机", "長": "长", "當": "当", "電": "电",
    "話": "话", "國": "国", "種": "种", "動": "动", "從": "从",
    "無": "无", "見": "见", "覺": "觉", "樣": "样", "戰": "战",
    "應": "应", "選": "选", "邊": "边", "進": "进", "業": "业",
    "極": "极", "氣": "气", "條": "条", "發": "发", "馬": "马",
    "魚": "鱼", "萬": "万", "場": "场", "節": "节", "準": "准",
    "經": "经", "統": "统", "廠": "厂", "張": "张", "壓": "压",
    "際": "际", "與": "与", "興": "兴", "產": "产", "線": "线",
    "變": "变", "單": "单", "風": "风", "衛": "卫", "標": "标",
    "寫": "写", "識": "识", "號": "号", "層": "层", "員": "员",
    "質": "质", "際": "际", "爭": "争", "飛": "飞", "導": "导",
    "處": "处", "術": "术", "際": "际",
}

# Multi-character phrases for replacement (applied before char-by-char)
PHRASE_MAP = {
    "沒有": "没有",
    "這次": "这次",
    "短劇": "短剧",
    "終於": "终于",
    "輕鬆": "轻松",
    "傳達": "传达",
    "壞了": "坏了",
    "背後": "背后",
    "女性主義": "女性主义",
    "全稱": "全程",
    "依舊": "依旧",
    "讓渡": "让渡",
    "關注": "关注",
    "畫面": "画面",
    "時候": "时候",
    "過去": "过去",
    "將來": "将来",
    "原來": "原来",
    "產生": "产生",
    "發生": "发生",
    "發現": "发现",
}


def _is_traditional_char(c: str) -> bool:
    """Check if a single character is in our traditional mapping."""
    return c in T2S_MAP


def has_traditional(text: str) -> bool:
    """Check if text contains any known traditional Chinese characters (only where trad != simp)."""
    if not text:
        return False
    return any(c in T2S_MAP for c in text)


def normalize_zh(text: str, max_len: int = 0) -> str:
    """Normalize Chinese text: traditional→simplified, clean artifacts.

    Args:
        text: Input text (may contain traditional chars, English residue).
        max_len: If > 0, truncate to this many characters.

    Returns:
        Cleaned simplified Chinese text.
    """
    if not text:
        return ""

    result = str(text)

    # 1. Apply phrase replacements (longer first)
    for trad, simp in sorted(PHRASE_MAP.items(), key=lambda x: -len(x[0])):
        result = result.replace(trad, simp)

    # 2. Apply character-level replacements
    result = "".join(T2S_MAP.get(c, c) for c in result)

    # 3. Remove HTML/XML tags
    result = re.sub(r"<[^>]+>", "", result)

    # 4. Remove English-like residue (partial sentences like "Here are a few...")
    # If result starts with English sentence pattern, strip it
    result = re.sub(r"^[A-Za-z].*?(?=[一-鿿])", "", result)

    # 5. Remove standalone English words/phrases that leaked through
    result = re.sub(r"\b[A-Za-z]{4,}\b", "", result)

    # 6. Collapse multiple punctuation marks
    result = re.sub(r"([。！？，,]){2,}", r"\1", result)
    result = re.sub(r"\s+", " ", result).strip()

    # 7. Remove leading/trailing garbage
    result = re.sub(r"^[,，。！？\s]+", "", result)
    result = re.sub(r"[,，。！？\s]+$", "", result)

    # 8. Truncate if needed
    if max_len > 0 and len(result) > max_len:
        result = result[:max_len]

    return result.strip()
