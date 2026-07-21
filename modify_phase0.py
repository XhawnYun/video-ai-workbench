import os
import re
from pathlib import Path

PROJECT_ROOT = Path(r"D:\video-ai-workbench")
REWRITER_DIR = PROJECT_ROOT / "src" / "rewriter"

# 1. 在 data_models.py 中追加 AnalysisReport（如果不存在）
data_models_path = REWRITER_DIR / "data_models.py"
if data_models_path.exists():
    content = data_models_path.read_text(encoding="utf-8")
    if "class AnalysisReport" not in content:
        # 追加类定义
        append = '''
# ═══════════════════════════════════════════════════════════════════════════
# 13. AnalysisReport — 完整拆解报告（用于 analyzer 输出）
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class AnalysisReport:
    """完整的视频拆解分析报告。

    由 analyzer 模块生成，作为 rewriter 流水线的输入。
    包含 meta, scenes, visual, audio, script, editing,
    hook, emotion_curve, viral_formula, platform, speech_rate 等所有维度。
    """

    meta: dict[str, Any] = field(default_factory=dict)
    scenes: list[dict[str, Any]] = field(default_factory=list)
    visual: list[dict[str, Any]] = field(default_factory=list)
    audio: dict[str, Any] = field(default_factory=dict)
    script: dict[str, Any] = field(default_factory=dict)
    editing: dict[str, Any] = field(default_factory=dict)
    hook: dict[str, Any] = field(default_factory=dict)
    emotion_curve: list[dict[str, Any]] = field(default_factory=list)
    viral_formula: dict[str, Any] = field(default_factory=dict)
    platform: dict[str, Any] = field(default_factory=dict)
    speech_rate: dict[str, Any] = field(default_factory=dict)
    scores: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "meta": self.meta,
            "scenes": self.scenes,
            "visual": self.visual,
            "audio": self.audio,
            "script": self.script,
            "editing": self.editing,
            "hook": self.hook,
            "emotion_curve": self.emotion_curve,
            "viral_formula": self.viral_formula,
            "platform": self.platform,
            "speech_rate": self.speech_rate,
            "scores": self.scores,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "AnalysisReport":
        return cls(
            meta=d.get("meta", {}),
            scenes=d.get("scenes", []),
            visual=d.get("visual", []),
            audio=d.get("audio", {}),
            script=d.get("script", {}),
            editing=d.get("editing", {}),
            hook=d.get("hook", {}),
            emotion_curve=d.get("emotion_curve", []),
            viral_formula=d.get("viral_formula", {}),
            platform=d.get("platform", {}),
            speech_rate=d.get("speech_rate", {}),
            scores=d.get("scores", {}),
        )

    def to_json(self, indent: int = 2) -> str:
        import json
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "AnalysisReport":
        import json
        return cls.from_dict(json.loads(s))
'''
        # 在 __all__ 之前插入
        if "__all__" in content:
            content = content.replace("__all__", append + "\n\n__all__")
        else:
            content += "\n\n" + append
        data_models_path.write_text(content, encoding="utf-8")
        print("[OK] data_models.py 已追加 AnalysisReport")
    else:
        print("[INFO] AnalysisReport 已存在，跳过")

# 2. 修改 analyzer/run.py
analyzer_run_path = PROJECT_ROOT / "src" / "analyzer" / "run.py"
if analyzer_run_path.exists():
    content = analyzer_run_path.read_text(encoding="utf-8")

    # 确保导入 AnalysisReport
    if "from src.rewriter.data_models import AnalysisReport" not in content:
        # 在文件顶部插入导入
        import_line = "from src.rewriter.data_models import AnalysisReport\n"
        # 找到现有的 from ... import 块末尾插入
        lines = content.splitlines()
        insert_pos = 0
        for i, line in enumerate(lines):
            if line.startswith("from ") or line.startswith("import "):
                insert_pos = i + 1
            elif insert_pos > 0 and not (line.startswith("from ") or line.startswith("import ")):
                break
        lines.insert(insert_pos, import_line)
        content = "\n".join(lines)

    # 替换返回部分（需要定位到 analyze_video 函数的 return 语句）
    # 简单做法：用正则替换整个 return dict 为 return AnalysisReport(...)
    # 由于代码较复杂，我们直接用一个安全替换：找到 "return {" 并替换为 "return AnalysisReport("，然后匹配闭合括号。
    # 更稳妥：定位到 return 行并替换为新的返回。
    # 这里我们用简单的字符串替换，只改 return 的键值对。
    # 更精准：使用 ast 或直接按行替换，但为了通用，我们直接用正则。
    import re

    # 匹配 analyze_video 函数中的最后 return 块
    # 先找到函数定义行，然后找到函数内的 return 语句
    # 使用更直接的方式：将原 return dict 替换为新结构
    old_return = r"""return \{
    "meta": full_report\.get\("meta", \{\}\)\,
    "scenes": full_report\.get\("scenes", \[\]\)\,
    "visual": visual_results\,
    "audio": audio_result\,
    "editing": editing_result\,
    "script": script_result\,
    "hook": hook_result\,
    "emotion_curve": emotion_curve\,
    "viral_formula": viral_formula\,
    "platform": platform_result\,
    "speech_rate": speech_result\.to_dict\(\)\,
    "scores": full_report\.get\("viral_factors", \{\}\)\,
\}"""
    new_return = """return AnalysisReport(
    meta=full_report.get("meta", {}),
    scenes=full_report.get("scenes", []),
    visual=visual_results,
    audio=audio_result,
    editing=editing_result,
    script=script_result,
    hook=hook_result,
    emotion_curve=emotion_curve,
    viral_formula=viral_formula,
    platform=platform_result,
    speech_rate=speech_result.to_dict(),
    scores=full_report.get("viral_factors", {}),
)"""
    content = re.sub(old_return, new_return, content, flags=re.DOTALL)
    analyzer_run_path.write_text(content, encoding="utf-8")
    print("[OK] analyzer/run.py 已修改为返回 AnalysisReport")
else:
    print("[WARN] analyzer/run.py 不存在")

# 3. 修改 rewriter/script_gen.py 的导入
script_gen_path = REWRITER_DIR / "script_gen.py"
if script_gen_path.exists():
    content = script_gen_path.read_text(encoding="utf-8")
    content = content.replace("from .models_v2 import (", "from .data_models import (")
    content = content.replace("from .models_v2 import", "from .data_models import")
    script_gen_path.write_text(content, encoding="utf-8")
    print("[OK] script_gen.py 导入已改为 data_models")
else:
    print("[WARN] script_gen.py 不存在")

# 4. 修改 rewriter/asset_query.py 的导入
asset_query_path = REWRITER_DIR / "asset_query.py"
if asset_query_path.exists():
    content = asset_query_path.read_text(encoding="utf-8")
    content = content.replace("from .models_v2 import (", "from .data_models import (")
    content = content.replace("from .models_v2 import", "from .data_models import")
    asset_query_path.write_text(content, encoding="utf-8")
    print("[OK] asset_query.py 导入已改为 data_models")
else:
    print("[WARN] asset_query.py 不存在")

# 5. 修改 rewriter/model_adapter.py 的导入
model_adapter_path = REWRITER_DIR / "model_adapter.py"
if model_adapter_path.exists():
    content = model_adapter_path.read_text(encoding="utf-8")
    content = content.replace("from .models_v2 import (", "from .data_models import (")
    content = content.replace("from .models_v2 import", "from .data_models import")
    model_adapter_path.write_text(content, encoding="utf-8")
    print("[OK] model_adapter.py 导入已改为 data_models")
else:
    print("[WARN] model_adapter.py 不存在")

# 6. 可选：修改 rewriter/__init__.py 导出新类（但保持兼容）
init_path = REWRITER_DIR / "__init__.py"
if init_path.exists():
    content = init_path.read_text(encoding="utf-8")
    # 如果尚未从 data_models 导出 AnalysisReport，则添加
    if "AnalysisReport" not in content:
        # 在顶层导出部分增加
        lines = content.splitlines()
        # 找到 __all__ 列表并添加
        for i, line in enumerate(lines):
            if line.strip().startswith("__all__"):
                # 在 __all__ 中插入 "AnalysisReport"
                lines[i] = lines[i].replace("]", ', "AnalysisReport"]')
                break
        # 同时增加导入
        insert_pos = 0
        for i, line in enumerate(lines):
            if line.startswith("from .data_models import"):
                insert_pos = i
                break
        if insert_pos == 0:
            # 没有导入 data_models 的话，添加
            for i, line in enumerate(lines):
                if line.startswith("from .llm_client import"):
                    insert_pos = i
                    break
            lines.insert(insert_pos, "from .data_models import AnalysisReport")
        content = "\n".join(lines)
        init_path.write_text(content, encoding="utf-8")
    print("[OK] __init__.py 已添加 AnalysisReport 导出")
else:
    print("[WARN] __init__.py 不存在")

print("\n=== Phase 0 自动修改完成 ===")
print("请运行以下命令验证：")
print("  python -c \"from src.rewriter.data_models import AnalysisReport; print('OK')\"")
print("  python -m src.analyzer.run --input outputs/test_video.mp4 --skip-whisper --skip-demucs --json-only > report.json")
print("  python -m src.rewriter.script_gen --analysis report.json --no-llm --no-asset-search")
