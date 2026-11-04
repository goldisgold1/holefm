from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.research import contracts, ids


def run() -> None:
    assert contracts.normalize_handle("@Creator_One") == "creator_one"
    assert contracts.normalize_handle("https://www.instagram.com/Creator_One/?hl=en") == "creator_one"
    assert contracts.normalize_ig_url("https://www.instagram.com/creator_one/reel/ABC123/?utm=1#about") == "https://www.instagram.com/creator_one/reel/ABC123"
    assert contracts.normalize_content_id("https://www.instagram.com/creator_one/reel/ABC123/") == "ig:ABC123"
    assert contracts.normalize_creator_id("ig-handle:Creator_One") == "ig-handle:creator_one"
    assert contracts.normalize_creator_id("@creator_one") == "ig-handle:creator_one"
    assert ids.deterministic_id("seed-abc") == ids.deterministic_id("seed-abc")
    assert ids.deterministic_id("seed-abc") != ids.deterministic_id("seed-xyz")
    assert contracts.normalize_content_id("ig:ABC123") == "ig:ABC123"
    print("research contract tests: ok")


if __name__ == "__main__":
    run()


def test_contract_norms() -> None:
    run()


def test_contract_invalid_inputs() -> None:
    from core.research.contracts import ResearchContractError, validate_reels_get_payload

    try:
        validate_reels_get_payload({"creator_id": "", "recent_count": 0})
        raise AssertionError("expected invalid input exception")
    except ResearchContractError as e:
        assert "creator_id is required" in str(e) or "creator id" in str(e).lower()

    assert validate_reels_get_payload(
        {
            "creator_id": "creator_one",
            "recent_count": 1,
            "older_strong_count": 1,
        },
    )["creator_id"] == "ig-handle:creator_one"


def test_reel_inspection_transcription_is_opt_in() -> None:
    default = contracts.validate_reel_inspect_payload({"content_id": "ig:ABC123"})
    selected = contracts.validate_reel_inspect_payload({"content_id": "ig:ABC123", "transcribe": True})
    assert default["transcribe"] is False
    assert selected["transcribe"] is True
