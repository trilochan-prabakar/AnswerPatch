from pathlib import Path

from axiom.v4 import reconcile_claims
from axiom.v4_dataset import load_jsonl

ROOT = Path(__file__).resolve().parents[1]


def test_terraform_provider_source_seed_has_exact_transition_graphs():
    episodes = load_jsonl(ROOT / "data/v4_terraform_provider_seed.jsonl")
    assert len(episodes) == 8
    mismatches = []

    for episode in episodes:
        predicted = reconcile_claims(
            episode["previous"],
            episode["current"],
            threshold=0.48,
        )["transitions"]
        actual_graph = sorted(
            (tuple(edge["source_indices"]), tuple(edge["target_indices"]), edge["relation"])
            for edge in predicted
        )
        expected_graph = sorted(
            (tuple(edge["source_indices"]), tuple(edge["target_indices"]), edge["relation"])
            for edge in episode["gold"]
        )
        if actual_graph != expected_graph:
            mismatches.append({"episode_id": episode["id"], "expected": expected_graph, "actual": actual_graph, "predicted": predicted})

    assert not mismatches, f"Terraform provider transition mismatches: {mismatches}"
