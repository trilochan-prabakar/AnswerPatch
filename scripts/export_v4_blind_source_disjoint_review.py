"""Export a blinded, source-disjoint AXIOM V4 review packet.

The packet intentionally excludes provisional labels, rationales, AXIOM predictions,
and prior annotation records. It is for a distinct model family to annotate before
any comparison with the existing labels or predictions.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from axiom.v4_dataset import load_jsonl

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUTS = (
    "data/v4_openssl_source_disjoint_test.jsonl",
    "data/v4_ietf_http_caching_source_disjoint_test.jsonl",
    "data/v4_postgresql_source_disjoint_test.jsonl",
)


def build_blind_packet(rows: list[dict]) -> dict:
    episodes = []
    seen: set[str] = set()
    for row in sorted(rows, key=lambda item: item["id"]):
        episode_id = row["id"]
        if episode_id in seen:
            raise ValueError(f"duplicate episode id: {episode_id}")
        seen.add(episode_id)
        if not row.get("previous") or not row.get("current"):
            raise ValueError(f"{episode_id}: previous/current claims must be non-empty")
        episodes.append({
            "episode_id": episode_id,
            "previous": row["previous"],
            "current": row["current"],
            "source_context": {
                "source": row.get("source"),
                "source_history": row.get("source_history", []),
            },
            "annotation": {
                "transitions": [],
                "uncertainties": [],
                "source_notes": "",
            },
        })
    return {
        "packet_version": "axiom-v4-blind-source-disjoint-review-1.0",
        "purpose": (
            "Independent source-grounded annotation of previous/current claim "
            "lineage. Do not infer labels from episode IDs."
        ),
        "blinding": {
            "provisional_gold_excluded": True,
            "gold_rationales_excluded": True,
            "axiom_predictions_excluded": True,
            "prior_annotation_records_excluded": True,
        },
        "instructions": [
            "Read the cited primary source sections and any supplied source_history.",
            "Annotate every previous-to-current lineage transition; preserve one-to-many and many-to-one edges where justified.",
            "Use only the canonical relation names listed below.",
            "Use INCONCLUSIVE when the evidence does not justify a definite transition; do not infer WITHDRAWAL from absence alone.",
            "Cite exact source passages or section locators in each transition rationale.",
            "Record genuine uncertainty rather than forcing a match.",
            "Do not access AXIOM predictions or existing provisional labels before locking this submission.",
        ],
        "canonical_relations": [
            "PARAPHRASE", "QUALIFICATION", "REFINEMENT",
            "FACTUAL_MODIFICATION", "SUPERSESSION",
            "POLARITY_OR_MODALITY_CHANGE", "SPLIT", "MERGE",
            "WITHDRAWAL", "INCONCLUSIVE",
        ],
        "episodes": episodes,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="artifacts/v4_source_disjoint_blind_review_packet.json")
    args = parser.parse_args()
    rows = [row for path in DEFAULT_INPUTS for row in load_jsonl(ROOT / path)]
    packet = build_blind_packet(rows)
    output = Path(args.output)
    if not output.is_absolute():
        output = ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(packet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Exported {len(packet['episodes'])} blinded episodes to {output}")


if __name__ == "__main__":
    main()
