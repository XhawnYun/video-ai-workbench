"""
Phase 2.6.1: Script Generation Agent — optimizer.

Pipeline: generate → critic → rewrite → final script.
Every evaluation round is recorded in optimization_history,
including early-stop rounds where no rewrite occurs.
"""

from __future__ import annotations

import copy
from datetime import datetime

from loguru import logger

from .critic import evaluate_script
from .rewrite import rewrite_script


def optimize_script(script, max_rounds: int = 3) -> tuple:
    """Run generate → critic → rewrite loop.

    Returns (final_script, evaluation).

    Every round records a history entry with score, evaluation,
    and action taken. Script.script_score is updated after each evaluation.
    """
    current = script
    best_score = float(script.script_score or 0)
    best_eval = None

    for round_num in range(1, max_rounds + 1):
        prev_score = float(current.script_score or 0)
        evaluation = evaluate_script(current)
        new_score = evaluation.overall_score

        logger.info(
            f"Optimize round {round_num}: "
            f"hook={evaluation.hook_score:.0f} "
            f"struct={evaluation.structure_score:.0f} "
            f"emo={evaluation.emotion_score:.0f} "
            f"overall={new_score:.0f}"
        )

        # Always update the script's score after evaluation
        current.script_score = new_score

        if new_score >= 80:
            logger.info(f"Score >= 80, stopping early at round {round_num}")
            best_eval = evaluation

            # Record early-stop history entry
            current.optimization_history.append({
                "round": round_num,
                "score_before": prev_score,
                "score_after": new_score,
                "evaluation": evaluation.to_dict(),
                "improvement_points": list(evaluation.improvement_points),
                "action": "early_stop",
                "stopped_early": True,
                "timestamp": datetime.now().isoformat(),
            })
            break

        if new_score <= best_score and round_num > 1:
            logger.info(f"Score not improving ({new_score} <= {best_score}), stopping")
            best_eval = evaluation
            current.optimization_history.append({
                "round": round_num,
                "score_before": prev_score,
                "score_after": new_score,
                "evaluation": evaluation.to_dict(),
                "improvement_points": list(evaluation.improvement_points),
                "action": "stopped_no_improvement",
                "stopped_early": True,
                "timestamp": datetime.now().isoformat(),
            })
            break

        best_score = new_score
        best_eval = evaluation

        # Apply improvements via rewrite
        rewritten = rewrite_script(current, evaluation)
        # rewrite_script adds its own history entry; we just use the result
        current = rewritten

        # If no more improvements, stop
        if not evaluation.improvement_points:
            logger.info("No more improvements to apply, stopping")
            # Already has history from rewrite_script
            break

    return current, best_eval
