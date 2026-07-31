"""
Phase 2.5.2: Viral Analysis Agent — report writer.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from loguru import logger

from .models import ViralReport


def save_viral_report(report: ViralReport, output_dir: str | Path) -> Path:
    """Save a ViralReport to JSON in the output directory."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"viral_report_{ts}.json"
    output_path = output_dir / filename

    output_path.write_text(
        json.dumps(report.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info(f"Viral report saved: {output_path}")
    return output_path


def print_report_summary(report: ViralReport) -> None:
    """Print a human-readable summary of the report."""
    print(f"Viral Analysis Report")
    print(f"  Generated:     {report.generated_at}")
    print(f"  Items analyzed:{report.total_analyzed}")
    print(f"  Avg viral score:{report.avg_viral_score:.1f}")
    print(f"  Top category:  {report.top_category or '(none)'}")
    print(f"  Top platform:  {report.top_platform or '(none)'}")
    print()
    if report.analyses:
        print(f"{'#':<4} {'viral':<8} {'platform':<14} {'category':<10} {'title':<40}")
        print("-" * 80)
        for i, a in enumerate(report.analyses[:20], 1):
            print(f"{i:<4} {a['viral_score']:<8.1f} {a['platform']:<14} "
                  f"{a.get('category',''):<10} {a['title'][:38]:<40}")
