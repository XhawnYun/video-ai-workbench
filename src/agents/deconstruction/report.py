"""
Phase 2.5.3: Viral Deconstruction Agent — report writer.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from loguru import logger

from .models import DeconstructionReport


def save_deconstruction_report(report: DeconstructionReport, output_dir: str | Path) -> Path:
    """Save a DeconstructionReport to JSON in the output directory."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"deconstruction_report_{ts}.json"
    output_path = output_dir / filename

    output_path.write_text(
        json.dumps(report.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info(f"Deconstruction report saved: {output_path}")
    return output_path


def print_deconstruction_summary(report: DeconstructionReport) -> None:
    """Print a human-readable summary."""
    print(f"Deconstruction Report")
    print(f"  Generated:      {report.generated_at}")
    print(f"  Items analyzed: {report.total_deconstructed}")
    print()
    if report.blueprints:
        print(f"{'#':<4} {'hook':<10} {'platform':<14} {'category':<10} {'pain_point':<36}")
        print("-" * 80)
        for i, bp in enumerate(report.blueprints[:20], 1):
            print(f"{i:<4} {bp['hook_pattern']:<10} {bp.get('platform',''):<14} "
                  f"{bp.get('category',''):<10} {bp.get('pain_point','')[:34]:<36}")
