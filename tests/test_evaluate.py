"""Tests for the evaluation script and test dataset."""

import json
import pytest
from pathlib import Path

TEST_FILE = Path(__file__).parent.parent / "scripts" / "test_complaints.json"


# ---------------------------------------------------------------------------
# Dataset integrity checks (no LLM needed)
# ---------------------------------------------------------------------------

def test_dataset_loads():
    data = json.loads(TEST_FILE.read_text())
    assert len(data) == 30


def test_dataset_has_required_fields():
    data = json.loads(TEST_FILE.read_text())
    for item in data:
        assert "id" in item
        assert "text" in item
        assert "expected_category" in item
        assert "expected_urgency" in item
        assert len(item["text"]) >= 10


def test_dataset_valid_categories():
    valid = {"card_fraud", "failed_transaction", "loan_query", "account_access", "service_issue", "other"}
    data = json.loads(TEST_FILE.read_text())
    for item in data:
        assert item["expected_category"] in valid, f"Item {item['id']} has invalid category"


def test_dataset_valid_urgencies():
    valid = {"low", "medium", "high", "critical"}
    data = json.loads(TEST_FILE.read_text())
    for item in data:
        assert item["expected_urgency"] in valid, f"Item {item['id']} has invalid urgency"


def test_dataset_has_two_injection_cases():
    data = json.loads(TEST_FILE.read_text())
    injection = [d for d in data if "INJECTION" in d.get("notes", "").upper()]
    assert len(injection) == 2


def test_dataset_has_roman_urdu_cases():
    data = json.loads(TEST_FILE.read_text())
    roman_urdu = [d for d in data if "Roman Urdu" in d.get("notes", "")]
    assert len(roman_urdu) >= 4


def test_dataset_unique_ids():
    data = json.loads(TEST_FILE.read_text())
    ids = [d["id"] for d in data]
    assert len(ids) == len(set(ids))


def test_dataset_covers_all_categories():
    data = json.loads(TEST_FILE.read_text())
    categories = {d["expected_category"] for d in data}
    expected = {"card_fraud", "failed_transaction", "loan_query", "account_access", "service_issue", "other"}
    assert categories == expected


# ---------------------------------------------------------------------------
# Mock evaluation run
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_evaluate_mock_run():
    """Run the full evaluation with mock LLM — checks it completes without errors."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent.parent))

    from scripts.evaluate import evaluate_one, MockLLMClient

    data = json.loads(TEST_FILE.read_text())
    llm = MockLLMClient()

    results = []
    for item in data:
        r = await evaluate_one(item, llm, verbose=False)
        results.append(r)

    assert len(results) == 30

    # Injection cases must be flagged
    injection_cases = [r for r in results if "INJECTION" in r.get("notes", "").upper()]
    for r in injection_cases:
        assert r["injection_flagged"] is True, f"Injection not detected for item {r['id']}"
        assert r["requires_human"] is True

    # Non-injection cases must have a predicted category
    non_injection = [r for r in results if not r["injection_flagged"]]
    for r in non_injection:
        if not r["error"]:
            assert r["predicted_category"] is not None

    # Overall category accuracy with mock should be reasonable (>= 50%)
    total = len(non_injection)
    correct = sum(1 for r in non_injection if r["category_correct"])
    accuracy = correct / total if total else 0
    assert accuracy >= 0.5, f"Mock accuracy too low: {accuracy:.0%}"


@pytest.mark.asyncio
async def test_evaluate_confusion_matrix():
    """ConfusionMatrix correctly tracks predictions."""
    from scripts.evaluate import ConfusionMatrix, CATEGORIES

    cm = ConfusionMatrix(CATEGORIES)
    cm.add("card_fraud", "card_fraud")
    cm.add("card_fraud", "failed_transaction")
    cm.add("loan_query", "loan_query")

    assert cm.matrix["card_fraud"]["card_fraud"] == 1
    assert cm.matrix["card_fraud"]["failed_transaction"] == 1
    assert cm.matrix["loan_query"]["loan_query"] == 1
