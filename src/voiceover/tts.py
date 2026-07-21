"""
Phase 2.2: Voiceover/TTS — generate narration audio from storyboard.

Supports: edge-tts (Microsoft Edge TTS, free, high quality Chinese voices).
Fallback: pyttsx3 (offline, no API key needed).
"""
import asyncio
import json
import subprocess
from pathlib import Path

from loguru import logger


# Chinese voice mapping for edge-tts
VOICE_MAP = {
    "female_cn": "zh-CN-XiaoxiaoNeural",    # 晓晓 — clear female
    "male_cn": "zh-CN-YunxiNeural",          # 云希 — male narration
    "female_tw": "zh-TW-HsiaoChenNeural",    # 台湾女声
    "female_hk": "zh-HK-HiuMaanNeural",      # 粤语女声
}

DEFAULT_VOICE = "zh-CN-XiaoxiaoNeural"


def synth_storyboard(storyboard_path: str | Path, output_path: str | Path = "",
                     voice: str = DEFAULT_VOICE, rate: str = "+10%") -> str:
    """Generate TTS narration from a storyboard JSON.

    Reads narration_text from each shot, concatenates with pauses,
    and synthesizes a single voiceover audio file.

    Args:
        storyboard_path: Path to storyboard JSON.
        output_path: Where to write the mp3. Default: outputs/voiceovers/<name>.mp3
        voice: edge-tts voice name. Default: zh-CN-XiaoxiaoNeural.
        rate: Speaking rate modifier. Default: "+10%".

    Returns:
        Path to the generated mp3 file, or empty string on failure.
    """
    sb_path = Path(storyboard_path)
    if not sb_path.exists():
        logger.error(f"Storyboard not found: {sb_path}")
        return ""

    data = json.loads(sb_path.read_text("utf-8"))
    shots = data.get("storyboard", [])

    # Collect narration texts
    texts = []
    for s in shots:
        narration = s.get("narration_text", "") or s.get("display_subtitle", "")
        if narration:
            from src.utils.text_normalize import normalize_zh
            texts.append(normalize_zh(narration))

    if not texts:
        logger.error("No narration_text found in storyboard")
        return ""

    full_text = "。\n".join(texts)
    logger.info(f"TTS text: {len(full_text)} chars, {len(texts)} segments")

    # Determine output path
    if not output_path:
        output_path = Path("outputs/voiceovers") / f"{sb_path.stem}.mp3"
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Try edge-tts first
    try:
        return _synth_edge_tts(full_text, str(output_path), voice, rate)
    except Exception as e:
        logger.warning(f"edge-tts failed: {e}")

    # Try pyttsx3 fallback
    try:
        import pyttsx3
        engine = pyttsx3.init()
        engine.setProperty("rate", 160)
        engine.save_to_file(full_text, str(output_path))
        engine.runAndWait()
        if output_path.exists():
            logger.info(f"TTS (pyttsx3) saved: {output_path} ({output_path.stat().st_size} bytes)")
            return str(output_path)
    except ImportError:
        logger.error("edge-tts not available. Install: pip install edge-tts")
    except Exception as e:
        logger.error(f"pyttsx3 fallback also failed: {e}")

    logger.error(
        "TTS generation failed. Install edge-tts:\n"
        "  pip install edge-tts\n"
        "Or use an external voiceover file with --voiceover-file."
    )
    return ""


def _synth_edge_tts(text: str, output_path: str, voice: str, rate: str) -> str:
    """Generate TTS using edge-tts (async)."""
    async def _run():
        import edge_tts
        communicate = edge_tts.Communicate(text, voice, rate=rate)
        await communicate.save(output_path)

    # Run async in sync context
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            # In async context, create task
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as pool:
                future = pool.submit(lambda: asyncio.run(_run()))
                future.result(timeout=60)
        else:
            asyncio.run(_run())
    except RuntimeError:
        asyncio.run(_run())

    op = Path(output_path)
    if op.exists() and op.stat().st_size > 1000:
        dur = _probe_duration(str(op))
        logger.info(f"TTS (edge-tts) saved: {output_path} ({op.stat().st_size} bytes, {dur:.1f}s)")
        return str(op)
    logger.error(f"edge-tts output missing or too small: {output_path}")
    return ""


def _probe_duration(file_path: str) -> float:
    """Get audio/video duration via ffprobe."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", file_path],
            capture_output=True, text=True, timeout=15,
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            return float(data.get("format", {}).get("duration", 0))
    except Exception:
        pass
    return 0.0


def voiceover_duration(file_path: str | Path) -> float:
    """Get duration of a voiceover file."""
    return _probe_duration(str(file_path))
