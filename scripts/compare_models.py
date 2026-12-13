"""scripts/compare_models.py — Week 4 Day 3.

Runs the same questions through two models and writes a markdown report.

Usage:
    python3 scripts/compare_models.py --questions data/questions.csv \
        --models gpt-4o-mini,gpt-4o --out docs/lab4-model-comparison.md
"""
import argparse
import asyncio
import csv
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.pipeline.settings import Settings  # noqa: E402
from src.pipeline.cost import cost_from_usage  # noqa: E402


async def ask(client, model: str, question: str) -> dict:
    """One plain chat completion; never raises, records errors instead."""
    t0 = time.perf_counter()
    try:
        resp = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": question}],
        )
        text = (resp.choices[0].message.content or "").strip()
        return {
            "answer": text,
            "latency": time.perf_counter() - t0,
            "tokens_in": resp.usage.prompt_tokens,
            "tokens_out": resp.usage.completion_tokens,
            "cost": cost_from_usage(model, resp.usage),
            "error": None,
        }
    except Exception as e:  # keep going if one call fails
        return {"answer": "", "latency": time.perf_counter() - t0,
                "tokens_in": 0, "tokens_out": 0, "cost": 0.0, "error": str(e)[:200]}


def quote(text: str) -> str:
    return "\n".join("> " + line for line in text.splitlines()) or "> (empty)"


def write_report(path: Path, questions, models, results, source: str) -> None:
    lines = [
        "# Lab 4 — two-model comparison on the capstone corpus",
        "",
        f"- Date: {date.today().isoformat()}",
        f"- Questions: {len(questions)} from `{source}`",
        f"- Models: {', '.join(f'`{m}`' for m in models)}",
        "- Cost computed from `response.usage` with the rates in `src/pipeline/cost.py`.",
        "",
        "## 1. Summary",
        "",
        "| Model | Answered | Avg latency (s) | Tokens in | Tokens out | Total cost (USD) | Avg cost / answer (USD) |",
        "|---|---|---|---|---|---|---|",
    ]
    for m in models:
        rows = [results[(i, m)] for i in range(len(questions))]
        ok = [r for r in rows if not r["error"]]
        n = max(len(ok), 1)
        lines.append(
            f"| `{m}` | {len(ok)}/{len(rows)} "
            f"| {sum(r['latency'] for r in ok) / n:.2f} "
            f"| {sum(r['tokens_in'] for r in ok)} | {sum(r['tokens_out'] for r in ok)} "
            f"| {sum(r['cost'] for r in ok):.6f} | {sum(r['cost'] for r in ok) / n:.6f} |"
        )

    lines += ["", "## 2. Per-question results", "",
              "| # | Question | Model | Latency (s) | In | Out | Cost (USD) | Words |",
              "|---|---|---|---|---|---|---|---|"]
    for i, q in enumerate(questions):
        for m in models:
            r = results[(i, m)]
            words = len(r["answer"].split())
            status = "ERROR" if r["error"] else f"{r['cost']:.6f}"
            lines.append(f"| {i + 1} | {q.replace('|', '/')} | `{m}` | {r['latency']:.2f} "
                         f"| {r['tokens_in']} | {r['tokens_out']} | {status} | {words} |")

    lines += ["", "## 3. Full answers", ""]
    for i, q in enumerate(questions):
        lines += [f"### Q{i + 1}. {q}", ""]
        for m in models:
            r = results[(i, m)]
            body = f"> ERROR: {r['error']}" if r["error"] else quote(r["answer"])
            lines += [f"**`{m}`**", "", body, ""]

    lines += [
        "## 4. Side-by-side: where the answers differed",
        "",
        "TODO: pick one question from section 3, quote both answers, say what differed.",
        "",
        "## 5. Is the gap worth ~15x the input price?",
        "",
        "TODO: one paragraph, based on the numbers in section 1 and the answers in section 3.",
        "",
        "## 6. Default model and why",
        "",
        "TODO: state the default model for the capstone and the reason.",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--questions", default="data/questions.csv")
    p.add_argument("--models", default="gpt-4o-mini,gpt-4o")
    p.add_argument("--out", default="docs/lab4-model-comparison.md")
    p.add_argument("--limit", type=int, default=10)
    args = p.parse_args()

    if Settings().use_fake:
        sys.exit("No OPENAI_API_KEY found: the comparison needs real models.")
    from src.pipeline.pipeline import _client as client

    with open(args.questions, newline="", encoding="utf-8") as f:
        questions = [row["text"].strip() for row in csv.DictReader(f) if row["text"].strip()]
    questions = questions[: args.limit]
    models = [m.strip() for m in args.models.split(",") if m.strip()]

    results = {}
    for i, q in enumerate(questions):
        answers = await asyncio.gather(*(ask(client, m, q) for m in models))
        for m, r in zip(models, answers):
            results[(i, m)] = r
            flag = f"ERROR {r['error']}" if r["error"] else f"{r['latency']:.1f}s ${r['cost']:.6f}"
            print(f"Q{i + 1:>2} {m:<12} {flag}")

    write_report(Path(args.out), questions, models, results, args.questions)
    print(f"\nWrote {args.out}")


if __name__ == "__main__":
    asyncio.run(main())