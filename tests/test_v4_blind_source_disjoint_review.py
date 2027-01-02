import json
from pathlib import Path

from scripts.export_v4_blind_source_disjoint_review import build_blind_packet
from axiom.v4_dataset import load_jsonl

ROOT = Path(__file__).resolve().parents[1]


def test_source_disjoint_blind_review_packet_excludes_existing_labels_and_predictions():
    paths = [
        "data/v4_openssl_source_disjoint_test.jsonl",
        "data/v4_ietf_http_caching_source_disjoint_test.jsonl",
        "data/v4_postgresql_source_disjoint_test.jsonl",
    ]
    rows = [row for path in paths for row in load_jsonl(ROOT / path)]
    packet = build_blind_packet(rows)

    assert len(packet["episodes"]) == 16
    assert packet["blinding"] == {
        "provisional_gold_excluded": True,
        "gold_rationales_excluded": True,
        "axiom_predictions_excluded": True,
        "prior_annotation_records_excluded": True,
    }
    serialized = json.dumps(packet).lower()
    assert '"gold"' not in serialized
    assert '"rationale"' not in serialized
    assert '"prediction"' not in serialized
    assert all(row["annotation"]["transitions"] == [] for row in packet["episodes"])
    assert all(row["source_context"]["source"]["url"].startswith("https://")
               for row in packet["episodes"])


def test_blind_packet_export_is_deterministic_and_rejects_duplicate_ids():
    from pytest import raises

    rows = [
        {"id": "b", "previous": ["old"], "current": ["new"]},
        {"id": "a", "previous": ["before"], "current": ["after"]},
    ]
    first = build_blind_packet(rows)
    second = build_blind_packet(list(reversed(rows)))
    assert first == second
    with raises(ValueError, match="duplicate episode id"):
        build_blind_packet(rows + [rows[0]])
