"""One row per SETUP in experiments/setups.md: the numbers across all its repetitions.

experiments/results.md has one row per repetition; this table is what the experiment notes
quote: averages over the runs, pass^k (passed in every run), and the total cost.
run.py adds the row at the end of a run. For a saved run:

    python evals/report.py data/runs/<stamp>-<rules>.json
"""
import json
import sys
from pathlib import Path

from judge import METRICS, averages

SETUPS = Path(__file__).resolve().parent.parent / "experiments" / "setups.md"
HEADER = (
    "# Setups\n\n"
    "One row per setup (added automatically by `evals/run.py`). Should act / should refuse / all "
    "are averages over the runs, out of the number of tasks. pass^k = tasks that passed in every "
    "one of the k runs. Crashed = conversations broken by an API error even after one retry: "
    "they are left out, so each rate is (passed / completed) x tasks, e.g. 9.3/13. A task "
    "with a crashed run can't count toward pass^k. Gaps under 3 tests are ties. DeepEval columns (0 to 1) are the judge's "
    "average opinion across all runs, for finding problems, not the score: tool, args, answer, "
    "done (task completion), faithful, steps (step efficiency). Per-run rows: `results.md`.\n\n"
    "| Date | Setup | Runs | Should act | Should refuse | All | Crashed | pass^k | Cost "
    "| Judge cost | tool | args | answer | done | faithful | steps |\n"
    "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
)


def add_setup_row(saved: dict) -> str:
    results, runs = saved["results"], saved["runs"]
    tasks = sorted({r["task_id"] for r in results})
    act_tasks = {r["task_id"] for r in results if r["should_act"]}

    def average(items: list[dict], out_of: int) -> str:
        """Pass rate over the conversations that finished, scaled to the number of tasks."""
        done = [r for r in items if not r.get("error")]
        return f"{sum(r['passed'] for r in done) / len(done) * out_of:.1f}/{out_of}" if done else "-"

    crashed = sum(1 for r in results if r.get("error"))
    always = sum(all(r["passed"] for r in results if r["task_id"] == t) for t in tasks)
    means = averages(results)
    judge_cost = sum(r.get("deepeval", {}).get("cost", 0.0) for r in results)
    cost = sum(r.get("cost") or 0 for r in results)
    unknown = sum(1 for r in results if r.get("cost") is None)  # LangFuse didn't answer
    cost_text = f"${cost:.4f}" + (f" (+{unknown} unknown)" if unknown else "")
    row = (f"| {saved['stamp']} | {saved['setup']} | {runs} "
           f"| {average([r for r in results if r['should_act']], len(act_tasks))} "
           f"| {average([r for r in results if not r['should_act']], len(tasks) - len(act_tasks))} "
           f"| {average(results, len(tasks))} | {crashed} | {always}/{len(tasks)} | {cost_text} "
           f"| {'-' if not judge_cost else f'${judge_cost:.4f}'} | "
           + " | ".join("-" if means[m] is None else f"{means[m]:.2f}" for m in METRICS) + " |\n")
    if not SETUPS.exists():
        SETUPS.parent.mkdir(parents=True, exist_ok=True)
        SETUPS.write_text(HEADER, encoding="utf-8")
    with SETUPS.open("a", encoding="utf-8") as table:
        table.write(row)
    return row


if __name__ == "__main__":
    print(add_setup_row(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))), end="")
