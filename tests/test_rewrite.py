from pathlib import Path
import json

from src.rewriter.script_gen import ScriptGenerator


def main():

    report = Path(
        r"D:\video-ai-workbench\outputs\太好了短剧卷起来了我们有救了穿回80我带文工团全员出道了_短剧_搞笑_短剧推荐_report.json"
    )

    if not report.exists():
        print("报告不存在：")
        print(report)
        return

    with open(report, "r", encoding="utf-8") as f:
        analysis = json.load(f)

    generator = ScriptGenerator()

    result = generator.generate(
        analysis=analysis,
        target_platform="douyin",
        duration=40,
        style="搞笑吐槽"
    )

    print("=" * 80)
    print("标题：")
    print(result.title)

    print("=" * 80)
    print("脚本：")
    print(result.script)

    print("=" * 80)
    print("分镜：")
    for shot in result.storyboard:
        print(shot)


if __name__ == "__main__":
    main()