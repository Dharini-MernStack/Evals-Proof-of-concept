"""
Pipeline orchestration + scoring.
Provider-agnostic — unchanged from the CLI version.
"""

from collections import Counter


def score_question(writer_out, solver_runs, reviewer_out):
    claimed = writer_out["correct_answer"]

    picks = [r["chosen_answer"] for r in solver_runs]
    ambiguous_flags = sum(1 for r in solver_runs if r.get("is_ambiguous"))
    pick_counts = Counter(picks)
    majority, majority_count = pick_counts.most_common(1)[0]
    consistency = majority_count / len(solver_runs)
    solver_agrees = (majority == claimed) and (consistency >= 0.67)

    rev_fields = ["clarity", "accuracy", "single_correct", "difficulty_appropriate"]
    rev_scores = [reviewer_out[f] for f in rev_fields]
    reviewer_avg = sum(rev_scores) / len(rev_scores)
    reviewer_verdict = reviewer_out.get("verdict", "revise")

    score = 0.0
    score += 0.40 * (1.0 if solver_agrees else 0.0)
    score += 0.20 * consistency
    score += 0.30 * (reviewer_avg / 5.0)
    score += 0.10 * (0.0 if ambiguous_flags > 0 else 1.0)

    if ambiguous_flags >= len(solver_runs) / 2:
        decision = "reject_ambiguous"
    elif reviewer_avg < 3.0:
        decision = "reject_low_quality"
    elif not solver_agrees and reviewer_verdict == "pass":
        decision = "flag_answer_key_disputed"
    elif solver_agrees and reviewer_verdict == "pass" and ambiguous_flags == 0:
        decision = "pass"
    else:
        decision = "revise"

    return {
        "score": round(score, 3),
        "decision": decision,
        "solver_majority": majority,
        "solver_consistency": round(consistency, 2),
        "solver_agrees_with_writer": solver_agrees,
        "ambiguous_flags": ambiguous_flags,
        "reviewer_avg": round(reviewer_avg, 2),
        "reviewer_verdict": reviewer_verdict,
    }


def run_pipeline(writer, solver, reviewer, topic,
                 difficulty="medium", solver_runs=3,
                 progress_callback=None):
    """Run full pipeline. progress_callback(message, fraction) is called
    at each stage so a Streamlit progress bar can advance."""
    if progress_callback:
        progress_callback("Writer is generating a question...", 0.10)
    question = writer.generate(topic, difficulty)

    if progress_callback:
        progress_callback(f"Solver is answering {solver_runs} times (blind)...", 0.40)
    solver_results = solver.solve_multiple(
        question["question"], question["options"], n=solver_runs,
    )

    if progress_callback:
        progress_callback("Reviewer is evaluating the question...", 0.80)
    reviewer_result = reviewer.review(
        question["question"], question["options"], question["correct_answer"],
    )

    if progress_callback:
        progress_callback("Scoring...", 0.95)
    score = score_question(question, solver_results, reviewer_result)

    return {
        "topic": topic,
        "question": question,
        "solver_runs": solver_results,
        "reviewer": reviewer_result,
        "score": score,
    }
