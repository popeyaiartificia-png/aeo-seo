"""Check a model-routing change before trusting it: run the same question-bank cases on the small model and the main one.

LLM_ROUTES sends task "questions" to the small tier (Claude Haiku 5.5) by default. This runs both models on the same
cases and reports what each delivered, what the app's own checks dropped (duplicates, brand leaks) and the cost, and
writes both question sets side by side for a person to read: that read is the real quality judgement.

Spends real API money on the workspace's Anthropic key: about $0.20 for the 5 default cases.
Run:  .venv\\Scripts\\python eval_routing.py [COMPANY::PROJECT] [main-model]
"""

import json
import sys
import tempfile
from pathlib import Path

import growth_routes as g
import llm_gateway as gw
import server  # noqa: F401 - wires growth_routes.srv

CASES = [  # (service, country, brand, competitors, mode)
    ("dental implants", "India", "BrightSmile Dental", ["Clove Dental"], "local"),
    ("SEO agency", "Australia", "Papermark", ["WebFX"], "b2b"),
    ("vitrified floor tiles", "India", "Orkay Tiles", ["Kajaria", "Somany"], "b2b"),
    ("payroll software", "United States", "PayFlow", ["Gusto", "ADP"], "b2b"),
    ("wedding photographer", "United Kingdom", "Lens & Lace", [], "local"),
]
COUNT = 30


def main() -> None:
    ws = sys.argv[1] if len(sys.argv) > 1 else "default::default"
    k = g._keys_for_ws(ws)
    main_model = sys.argv[2] if len(sys.argv) > 2 else (k.get("ANTHROPIC_MODEL") or "claude-sonnet-5-5")
    small = k.get("ANTHROPIC_MODEL_SMALL") or gw.SMALL["claude"][1]
    gw.reset(Path(tempfile.mkdtemp()) / "eval_usage.jsonl")  # this run's own log, so costs are this run's only
    out, stats = [], {small: [], main_model: []}
    for service, country, brand, comps, mode in CASES:
        row = {"case": f"{service} / {country}"}
        for model in (small, main_model):
            r = g.generate_questions(k, service, country, COUNT, brand, comps, model, mode if mode in g.QUESTION_MODES else "b2b")
            qs = [q["question"] for q in r["questions"]]
            stats[model].append({"delivered": len(qs), "dropped": r["dropped"],
                                 "words": sum(len(q.split()) for q in qs) / max(len(qs), 1),
                                 "transactional": sum(q["search_intent"] == "transactional" for q in r["questions"]) / max(len(qs), 1)})
            row[model] = qs
        out.append(row)
        print(f"done: {row['case']}")
    usd = {m: v["usd"] for m, v in gw.report("system")["by_model"].items()}
    print(f"\n{'model':<22}{'delivered':>10}{'dropped':>9}{'words/q':>9}{'transact.':>11}{'cost':>10}")
    for model, rows in stats.items():
        n = len(rows)
        print(f"{model:<22}{sum(r['delivered'] for r in rows) / n:>10.1f}{sum(r['dropped'] for r in rows) / n:>9.1f}"
              f"{sum(r['words'] for r in rows) / n:>9.1f}{sum(r['transactional'] for r in rows) / n:>11.0%}"
              f"{sum(v for m, v in usd.items() if m.startswith(model)):>10.4f}")
    path = Path(tempfile.gettempdir()) / "eval_routing_questions.json"
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\nBoth question sets, side by side: {path}")
    print("Keep the small model if it delivers about as many questions, drops no more, and the questions read as well.\n"
          'Otherwise set LLM_ROUTES={"questions":"default"} in API keys.')


if __name__ == "__main__":
    main()
