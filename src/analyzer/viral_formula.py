"""
Viral formula synthesizer — distills replicable patterns from all analysis dimensions.

Takes the full analysis picture (script structure, audio features, editing rhythm,
visual style, emotion curve) and produces a structured "viral formula" that
describes WHAT made the video work and HOW to replicate it.

Pure Python — rule-based synthesis from dimension scores.
"""

from loguru import logger


# ═══════════════════════════════════════════════════════════════
# Formula building blocks
# ═══════════════════════════════════════════════════════════════

_HOOK_FORMULAS: dict[str, str] = {
    "数字型": "用具体数字制造冲击感，'90%的人不知道'、'3个方法'",
    "反差型": "制造认知反差，'以为...其实...'、'原来这么简单'",
    "痛点型": "直击用户痛点提问，'你是不是也...'、'别再...了'",
    "争议型": "抛出争议性观点引发讨论，'说实话...'、'我不同意...'",
    "悬念型": "前3秒留悬念不揭底，'答案在最后'、'原因竟然是...'",
    "利益型": "承诺直接利益，'免费白嫖'、'省下500元'",
    "情绪型": "用强烈情绪词引爆，'哭了'、'太绝了'",
}

_EMOTION_FORMULAS: dict[str, str] = {
    "curiosity": "好奇驱动 — 用未知信息钓住用户，每3秒抛一个新信息点",
    "surprise": "意外驱动 — 连续制造小反转，保持用户'没想到'的状态",
    "anxiety": "焦虑驱动 — 制造紧迫感，'再不...就...'、'错过...'",
    "excitement": "兴奋驱动 — 高能量节奏，短句+快速切换+BGM强节奏",
    "anger": "愤怒驱动 — 揭露问题/不公，激发用户正义感",
    "sadness": "共情驱动 — 情感叙事，慢节奏+温暖画面+柔光滤镜",
    "neutral": "信息驱动 — 干货型，快节奏+数据支撑+字幕强化",
}

_EDITING_FORMULAS: dict[tuple, str] = {
    (0.0, 1.5): "快切风格 — 每1-1.5秒切换镜头，制造紧迫节奏感",
    (1.5, 3.0): "标准快节奏 — 2-3秒/镜头，适合口播+产品展示",
    (3.0, 5.0): "中等节奏 — 3-5秒/镜头，适合教程/测评类",
    (5.0, 99.9): "慢节奏 — 5秒以上/镜头，适合Vlog/情感叙事",
}

_SUBTITLE_STYLES: list[str] = [
    "大号黄字描边 — 居中底部，适合强调关键词",
    "分段弹出 — 逐句显示，适合口播类",
    "关键词高亮 — 重点词语放大+变色，适合教程",
    "底部横条 — 半透明底+白字，适合Vlog",
    "全屏文字 — 大字居中，适合情绪类",
]

_BGM_TYPES: dict[int, str] = {
    0: "无BGM — 纯人声或环境音",
    60: "慢速BGM (60-80BPM) — 情感/叙事",
    100: "中速BGM (80-120BPM) — 口播/Vlog",
    140: "快节奏BGM (120-160BPM) — 快切/混剪",
    180: "高强度BGM (>160BPM) — 卡点/节奏视频",
}


# ═══════════════════════════════════════════════════════════════
# Top-level API
# ═══════════════════════════════════════════════════════════════

def synthesize_formula(
    script_result: dict,
    audio_result: dict,
    editing_result: dict,
    visual_result: list[dict],
    emotion_result: dict,
    hook_result: dict = None,
) -> dict:
    """Synthesize a complete viral formula from all analysis dimensions.

    Args:
        script_result: Script analysis dict from script.py.
        audio_result: Audio analysis dict from audio.py.
        editing_result: Editing analysis dict from editing.py.
        visual_result: Visual analysis list from visual.py.
        emotion_result: Emotion summary dict from emotion.py.
        hook_result: Hook classification dict from hook.py (optional).

    Returns:
        {
            "hook": str,
            "emotion": str,
            "editing": str,
            "subtitle_style": str,
            "bgm_type": str,
            "replicable_elements": [str],
            "viral_score": float,
        }
    """
    # ── Hook formula ────────────────────────────────────────
    hook_type = hook_result.get("type", "利益型") if hook_result else "利益型"
    hook_formula = _HOOK_FORMULAS.get(hook_type, _HOOK_FORMULAS["利益型"])

    # ── Emotion formula ─────────────────────────────────────
    dominant_emotion = emotion_result.get("dominant_emotion", "neutral")
    emotion_formula = _EMOTION_FORMULAS.get(
        dominant_emotion, _EMOTION_FORMULAS["neutral"]
    )

    # ── Editing formula ─────────────────────────────────────
    avg_shot = editing_result.get("avg_shot_duration_sec", 3.0)
    editing_formula = "标准快节奏 — 2-3秒/镜头，适合口播+产品展示"
    for (lo, hi), formula in _EDITING_FORMULAS.items():
        if lo <= avg_shot < hi:
            editing_formula = formula
            break

    # ── Subtitle style ──────────────────────────────────────
    text_count = len(editing_result.get("text_appearances", []))
    shot_count = editing_result.get("shot_count", 1)
    if text_count == 0:
        subtitle_formula = _SUBTITLE_STYLES[3]  # bottom bar
    elif text_count / max(shot_count, 1) > 0.8:
        subtitle_formula = _SUBTITLE_STYLES[0]  # large yellow
    elif emotion_result.get("avg_intensity", 0) > 0.5:
        subtitle_formula = _SUBTITLE_STYLES[2]  # keyword highlight
    else:
        subtitle_formula = _SUBTITLE_STYLES[1]  # segment popup

    # ── BGM type ────────────────────────────────────────────
    bpm = audio_result.get("bgm_bpm", 0) if audio_result else 0
    bgm_formula = _BGM_TYPES.get(
        min(_BGM_TYPES.keys(), key=lambda k: abs(k - bpm)),
        _BGM_TYPES[100],
    )

    # ── Replicable elements ─────────────────────────────────
    replicable: list[str] = []

    # From script
    structure = script_result.get("structure", {})
    if structure.get("hook_pct", 0) > 0.15:
        replicable.append(f"强钩子占比{int(structure['hook_pct']*100)}% — 前3秒信息密度高")
    if structure.get("cta_pct", 0) > 0.05:
        replicable.append("结尾有明确CTA引导互动")
    if script_result.get("speech_rate_chars_per_sec", 0) > 4:
        replicable.append(f"语速{script_result['speech_rate_chars_per_sec']:.0f}字/秒 — 快语速保持注意力")

    # From editing
    variance = editing_result.get("tempo_variance", 0)
    if variance > 0.5:
        replicable.append(f"节奏变化丰富(tempo={variance:.1f}) — 避免视觉疲劳")
    trans_count = len(editing_result.get("transitions", []))
    if trans_count > 1:
        types = set(t.get("type", "") for t in editing_result.get("transitions", []))
        replicable.append(f"转场多样化: {', '.join(types)}")

    # From audio
    if audio_result:
        has_bgm = audio_result.get("has_bgm", False)
        if has_bgm:
            bgm_key = audio_result.get("bgm_key", "")
            key_str = f" ({bgm_key}调)" if bgm_key else ""
            replicable.append(f"有BGM{key_str} — {bpm}BPM节奏基调")
        sfx_count = len(audio_result.get("sfx_events", []))
        if sfx_count > 0:
            replicable.append(f"{sfx_count}个音效事件 — 增强关键节点")

    # From emotion
    peak_emotion = emotion_result.get("peak_emotion", "")
    peak_intensity = emotion_result.get("peak_intensity", 0)
    if peak_intensity > 0.6:
        replicable.append(f"情绪峰值在{emotion_result.get('peak_sec', 0)}s处 — {peak_emotion}强度{peak_intensity}")

    # From visual
    if visual_result:
        motions = set()
        for v in visual_result:
            motion = v.get("camera_motion", "static")
            if motion and motion != "static":
                motions.add(motion)
        if motions:
            replicable.append(f"运镜多样性: {', '.join(motions)}")

        avg_sat = sum(v.get("saturation", 0.5) for v in visual_result) / max(len(visual_result), 1)
        if avg_sat > 0.6:
            replicable.append("偏高饱和度 — 画面鲜亮吸睛")
        elif avg_sat < 0.3:
            replicable.append("低饱和度 — 高级/冷淡风格")

    # ── Composite viral score ────────────────────────────────
    viral_score = _compute_viral_score(script_result, editing_result, audio_result, emotion_result, hook_result)

    logger.info(f"爆款公式合成完成: hook={hook_type}, "
                f"emotion={dominant_emotion}, score={viral_score:.1f}")

    return {
        "hook": hook_formula,
        "emotion": emotion_formula,
        "editing": editing_formula,
        "subtitle_style": subtitle_formula,
        "bgm_type": bgm_formula,
        "replicable_elements": replicable,
        "viral_score": round(viral_score, 1),
    }


def _compute_viral_score(
    script: dict,
    editing: dict,
    audio: dict,
    emotion: dict,
    hook: dict = None,
) -> float:
    """Compute a formula-level viral potential score (0-100).

    Different from the 5-dimension radar score — this weights the
    combinatorial synergy of all elements together.
    """
    score = 50.0  # baseline

    # Hook quality
    if hook:
        score += hook.get("score", 0.3) * 25

    # Emotional engagement
    intensity = emotion.get("avg_intensity", 0)
    diversity = emotion.get("emotion_diversity", 0)
    score += intensity * 15
    score += min(diversity * 5, 10)

    # Editing energy
    avg_shot = editing.get("avg_shot_duration_sec", 5.0)
    if 1.0 <= avg_shot <= 2.5:
        score += 12  # Optimal short-video pacing
    elif 0.5 <= avg_shot <= 4.0:
        score += 6

    # Audio synergy
    if audio and audio.get("has_bgm"):
        bpm = audio.get("bgm_bpm", 100)
        if 100 <= bpm <= 140:
            score += 8  # BPM sweet spot for short video
        elif 60 <= bpm <= 160:
            score += 4

    # Script richness
    structure = script.get("structure", {})
    struct_coverage = sum(1 for v in structure.values() if v > 0.05)
    score += struct_coverage * 3

    return min(score, 100.0)


# ═══════════════════════════════════════════════════════════════
# Class-based API
# ═══════════════════════════════════════════════════════════════

class ViralFormulaEngine:
    """Viral formula synthesis engine — distills replicable patterns.

    Usage:
        engine = ViralFormulaEngine()
        formula = engine.synthesize(script, audio, editing, visual, emotion, hook)
    """

    def synthesize(
        self,
        script_result: dict,
        audio_result: dict,
        editing_result: dict,
        visual_result: list[dict],
        emotion_result: dict,
        hook_result: dict = None,
    ) -> dict:
        """Synthesize a viral formula from all dimensions.

        Returns:
            {hook, emotion, editing, subtitle_style, bgm_type,
             replicable_elements, viral_score}
        """
        return synthesize_formula(
            script_result, audio_result, editing_result,
            visual_result, emotion_result, hook_result,
        )
