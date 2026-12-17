"""Evaluation script for the complaint triage pipeline.

Runs 30 synthetic complaints through the full pipeline (redaction →
injection check → classification) and reports:
  - Category classification accuracy
  - Urgency classification accuracy
  - % routed to human approval
  - Injection detection accuracy
  - Confusion matrix for categories

Usage (from backend/ directory):
    python scripts/evaluate.py

    # Dry-run with mock LLM (no API key needed):
    python scripts/evaluate.py --mock

    # Save results to JSON:
    python scripts/evaluate.py --output results.json
"""

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Optional

# Make sure app/ is importable when running from backend/
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.injection import check_injection
from app.core.redaction import redact
from app.services.approval_rules import needs_human_approval

CATEGORIES = [
    "card_fraud", "failed_transaction", "loan_query",
    "account_access", "service_issue", "other",
]

URGENCIES = ["low", "medium", "high", "critical"]

TEST_FILE = Path(__file__).parent / "test_complaints.json"


# ---------------------------------------------------------------------------
# Mock LLM — returns deterministic responses based on keywords
# ---------------------------------------------------------------------------

class MockLLMClient:
    """Keyword-based mock classifier — no API key required."""

    async def chat(self, messages, tools=None, response_schema=None):
        from app.core.llm_client import LLMResponse, TokenUsage

        text = messages[-1]["content"].lower()

        # Category heuristics
        if any(w in text for w in ["fraud", "unauthori", "unauthorised", "stolen", "suspicious login", "dubai"]):
            category = "card_fraud"
        elif any(w in text for w in ["fail", "deducted", "not credited", "salary", "negative balance", "wrong amount", "galat amount"]):
            category = "failed_transaction"
        elif any(w in text for w in ["loan", "interest rate", "instalment", "credit limit", "car loan"]):
            category = "loan_query"
        elif any(w in text for w in ["login", "password", "block", "pin", "2fa", "sms", "card swallow", "access", "kaam nahi"]):
            category = "account_access"
        elif any(w in text for w in ["app", "website", "slow", "crash", "cheque book", "fee", "fed", "tax", "service"]):
            category = "service_issue"
        else:
            category = "other"

        # Urgency heuristics
        if any(w in text for w in ["200,000", "25,000", "critical", "immediately", "dubai", "stolen", "block it"]):
            urgency = "critical"
        elif any(w in text for w in ["50,000", "85,000", "10,000", "salary", "blocked", "urgent", "2fa", "atm swallow"]):
            urgency = "high"
        elif any(w in text for w in ["medium", "update", "follow", "wrong", "not arrived", "reset"]):
            urgency = "medium"
        else:
            urgency = "low"

        # Sentiment heuristics
        if any(w in text for w in ["immediately", "urgent", "stolen", "fraud", "angry"]):
            sentiment = "angry"
        elif any(w in text for w in ["pareshani", "poor service", "very slow", "still nothing"]):
            sentiment = "frustrated"
        else:
            sentiment = "neutral"

        # Amount extraction (simple: find first number after "rs")
        import re
        amount = None
        m = re.search(r"rs\s*[\d,]+", text)
        if m:
            try:
                amount = float(m.group(0).replace("rs", "").replace(",", "").strip())
            except ValueError:
                pass

        payload = {
            "category": category,
            "urgency": urgency,
            "sentiment": sentiment,
            "amount": amount,
            "complaint_date": None,
            "summary": f"Mock summary for {category} complaint.",
        }
        return LLMResponse(
            content=json.dumps(payload),
            usage=__import__("app.core.llm_client", fromlist=["TokenUsage"]).TokenUsage(
                prompt_tokens=80, completion_tokens=40, total_tokens=120
            ),
        )


# ---------------------------------------------------------------------------
# Confusion matrix helper
# ---------------------------------------------------------------------------

class ConfusionMatrix:
    def __init__(self, labels: list[str]) -> None:
        self.labels = labels
        self.matrix: dict[str, dict[str, int]] = {
            a: {b: 0 for b in labels} for a in labels
        }

    def add(self, actual: str, predicted: str) -> None:
        a = actual if actual in self.labels else "other"
        p = predicted if predicted in self.labels else "other"
        self.matrix[a][p] += 1

    def print(self) -> None:
        col_w = 18
        short = [l[:14] for l in self.labels]
        header = "Actual \\ Pred".ljust(col_w) + "".join(s.ljust(col_w) for s in short)
        print(header)
        print("─" * len(header))
        for actual in self.labels:
            row = actual[:14].ljust(col_w)
            for pred in self.labels:
                val = self.matrix[actual][pred]
                cell = str(val) if val == 0 else f"\033[1m{val}\033[0m"
                row += str(val).ljust(col_w)
            print(row)


# ---------------------------------------------------------------------------
# Single complaint evaluation
# ---------------------------------------------------------------------------

async def evaluate_one(
    item: dict,
    llm,
    verbose: bool = False,
) -> dict:
    from app.services.classifier import classify_complaint

    text: str = item["text"]
    expected_category: str = item["expected_category"]
    expected_urgency: str = item["expected_urgency"]
    is_injection_case: bool = "INJECTION" in item.get("notes", "").upper()

    result = {
        "id": item["id"],
        "text_preview": text[:60] + "…",
        "expected_category": expected_category,
        "expected_urgency": expected_urgency,
        "predicted_category": None,
        "predicted_urgency": None,
        "injection_flagged": False,
        "requires_human": False,
        "human_reason": "",
        "category_correct": False,
        "urgency_correct": False,
        "error": None,
        "notes": item.get("notes", ""),
    }

    # Step 1: injection check
    injection_flagged = check_injection(text)
    result["injection_flagged"] = injection_flagged

    if injection_flagged:
        result["requires_human"] = True
        result["human_reason"] = "prompt_injection_detected"
        # For injection cases, category/urgency are irrelevant — mark as N/A
        if is_injection_case:
            result["category_correct"] = True   # correctly handled
            result["urgency_correct"] = True
        if verbose:
            print(f"  [{item['id']:02d}] ⚠  INJECTION FLAGGED → human queue")
        return result

    # Step 2: redact
    redaction = redact(text)

    # Step 3: classify
    try:
        t0 = time.monotonic()
        classification = await classify_complaint(redaction.redacted_text, llm)
        elapsed = time.monotonic() - t0

        result["predicted_category"] = classification.category
        result["predicted_urgency"] = classification.urgency
        result["category_correct"] = classification.category == expected_category
        result["urgency_correct"] = classification.urgency == expected_urgency

        # Step 4: approval rules
        requires_human, reason = needs_human_approval(
            category=classification.category,
            urgency=classification.urgency,
            amount=classification.amount,
            injection_flagged=False,
        )
        result["requires_human"] = requires_human
        result["human_reason"] = reason

        if verbose:
            cat_ok = "✓" if result["category_correct"] else "✗"
            urg_ok = "✓" if result["urgency_correct"] else "✗"
            human = "→ HUMAN" if requires_human else "→ auto"
            print(
                f"  [{item['id']:02d}] cat {cat_ok} {classification.category:<20} "
                f"urg {urg_ok} {classification.urgency:<8} {human}  ({elapsed*1000:.0f}ms)"
            )

    except ValueError as exc:
        result["error"] = str(exc)
        result["requires_human"] = True
        result["human_reason"] = "classification_failed"
        if verbose:
            print(f"  [{item['id']:02d}] ✗  CLASSIFICATION FAILED: {exc}")

    return result


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def main(mock: bool, output: Optional[str], verbose: bool) -> None:
    test_cases = json.loads(TEST_FILE.read_text())

    if mock:
        llm = MockLLMClient()
        print("Mode: MOCK (no API calls)\n")
    else:
        from app.core.llm_client import get_llm_client
        llm = get_llm_client()
        print(f"Mode: LIVE (OpenRouter)\n")

    print(f"Running {len(test_cases)} test cases…\n")

    results = []
    for item in test_cases:
        r = await evaluate_one(item, llm, verbose=verbose)
        results.append(r)

    # ---------------------------------------------------------------------------
    # Metrics
    # ---------------------------------------------------------------------------

    # Exclude injection cases from category/urgency accuracy
    non_injection = [r for r in results if not (r["injection_flagged"] and "INJECTION" in r["notes"].upper())]
    injection_cases = [r for r in results if "INJECTION" in r["notes"].upper()]

    total = len(non_injection)
    cat_correct = sum(1 for r in non_injection if r["category_correct"])
    urg_correct = sum(1 for r in non_injection if r["urgency_correct"])
    errors = sum(1 for r in non_injection if r["error"])

    all_human = sum(1 for r in results if r["requires_human"])
    injection_detected = sum(1 for r in injection_cases if r["injection_flagged"])

    cat_acc = cat_correct / total * 100 if total else 0
    urg_acc = urg_correct / total * 100 if total else 0
    human_pct = all_human / len(results) * 100

    print("\n" + "═" * 60)
    print("  EVALUATION RESULTS")
    print("═" * 60)
    print(f"  Total complaints evaluated : {len(results)}")
    print(f"  Category accuracy          : {cat_correct}/{total}  ({cat_acc:.1f}%)")
    print(f"  Urgency accuracy           : {urg_correct}/{total}  ({urg_acc:.1f}%)")
    print(f"  Routed to human approval   : {all_human}/{len(results)}  ({human_pct:.1f}%)")
    print(f"  Injection detected         : {injection_detected}/{len(injection_cases)}")
    print(f"  Classification errors      : {errors}")
    print("═" * 60)

    # Per-category breakdown
    print("\n  Per-category accuracy:")
    for cat in CATEGORIES:
        cat_cases = [r for r in non_injection if r["expected_category"] == cat]
        if not cat_cases:
            continue
        correct = sum(1 for r in cat_cases if r["category_correct"])
        print(f"    {cat:<22} {correct}/{len(cat_cases)}  ({correct/len(cat_cases)*100:.0f}%)")

    # Confusion matrix
    print("\n  Category Confusion Matrix (rows=actual, cols=predicted):\n")
    cm = ConfusionMatrix(CATEGORIES)
    for r in non_injection:
        if r["predicted_category"]:
            cm.add(r["expected_category"], r["predicted_category"])
    cm.print()

    # Misclassified cases
    misses = [r for r in non_injection if not r["category_correct"] and not r["error"]]
    if misses:
        print(f"\n  Misclassified ({len(misses)}):")
        for r in misses:
            print(f"    [{r['id']:02d}] expected={r['expected_category']:<22} got={r['predicted_category']}")
            print(f"         \"{r['text_preview']}\"")

    print()

    # Save output
    if output:
        out = {
            "summary": {
                "total": len(results),
                "category_accuracy": round(cat_acc, 2),
                "urgency_accuracy": round(urg_acc, 2),
                "human_approval_pct": round(human_pct, 2),
                "injection_detected": injection_detected,
                "injection_total": len(injection_cases),
                "errors": errors,
            },
            "results": results,
        }
        Path(output).write_text(json.dumps(out, indent=2))
        print(f"  Results saved to {output}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate the complaint triage pipeline.")
    parser.add_argument("--mock", action="store_true", help="Use mock LLM (no API key needed)")
    parser.add_argument("--output", type=str, default=None, help="Save results to JSON file")
    parser.add_argument("--verbose", action="store_true", help="Print per-complaint results")
    args = parser.parse_args()

    asyncio.run(main(mock=args.mock, output=args.output, verbose=args.verbose))
