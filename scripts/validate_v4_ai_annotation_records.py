"""Validate the checked-in AXIOM V4 AI annotation evidence bundle.

This checks provenance and structural consistency only. It cannot establish
semantic correctness, blinding, model independence, or ground-truth quality.
"""
from __future__ import annotations

import json
from pathlib import Path

from axiom.v4_dataset import CANONICAL_RELATIONS, load_jsonl

ROOT = Path(__file__).resolve().parents[1]


def read_json(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def read_jsonl(path: str) -> list[dict]:
    return [
        json.loads(line)
        for line in (ROOT / path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"AI annotation evidence validation failed: {message}")


def graph(row: dict) -> tuple:
    return (
        tuple(row.get("source_indices", [])),
        tuple(row.get("target_indices", [])),
        row.get("relation"),
    )


def validate_adjudication(report: dict, expected_ids: set[str], name: str,
                          pass_a: dict, pass_b: dict) -> set[str]:
    details = report.get("episodes_detail", [])
    ids = {row.get("episode_id") for row in details}
    require(ids == expected_ids, f"{name} adjudication does not cover its declared corpus subset")
    method = report.get("annotation_method", "")
    require("same-assistant-model" in method, f"{name} does not disclose same-model dependence")
    require("non-blind" in method, f"{name} does not disclose retrospective non-blind review")
    for row in details:
        episode_id = row["episode_id"]
        require(row.get("pass_agreement") is True, f"{episode_id}: adjudication pass disagreement")
        require(row.get("relation") == pass_a[episode_id]["relation"] == pass_b[episode_id]["relation"],
                f"{episode_id}: adjudicated relation differs from review passes")
        require(row.get("adjudication_status") == "provisional_ai_review_consensus",
                f"{episode_id}: invalid provisional adjudication status")
    return ids


def main() -> None:
    dataset_paths = [
        "data/v4_researcher_pilot.jsonl",
        "data/v4_public_source_seed.jsonl",
        "data/v4_kubernetes_source_seed.jsonl",
        "data/v4_python_source_seed.jsonl",
        "data/v4_terraform_provider_seed.jsonl",
    ]
    corpus = [episode for path in dataset_paths for episode in load_jsonl(ROOT / path)]
    episode_by_id = {episode["id"]: episode for episode in corpus}
    require(len(episode_by_id) == len(corpus), "duplicate episode IDs in corpus")

    pass_a = read_jsonl("research/v4_ai_annotation_pass_a.jsonl")
    pass_b = read_jsonl("research/v4_ai_annotation_pass_b.jsonl")
    expected = set(episode_by_id)
    for name, records in (("pass A", pass_a), ("pass B", pass_b)):
        ids = [record.get("episode_id") for record in records]
        require(len(ids) == len(set(ids)), f"duplicate episode IDs in {name}")
        require(set(ids) == expected, f"{name} coverage differs from the {len(expected)}-episode corpus")
        for record in records:
            episode = episode_by_id[record["episode_id"]]
            require(record.get("relation") in CANONICAL_RELATIONS,
                    f"{record['episode_id']}: non-canonical relation in {name}")
            require(record.get("annotator_id") in {"ai-review-pass-A", "ai-review-pass-B"},
                    f"{record['episode_id']}: unexpected reviewer in {name}")
            require(isinstance(record.get("source_indices"), list)
                    and isinstance(record.get("target_indices"), list),
                    f"{record['episode_id']}: missing endpoint arrays in {name}")
            require(all(type(i) is int and 0 <= i < len(episode["previous"])
                        for i in record["source_indices"]),
                    f"{record['episode_id']}: invalid source endpoint in {name}")
            require(all(type(i) is int and 0 <= i < len(episode["current"])
                        for i in record["target_indices"]),
                    f"{record['episode_id']}: invalid target endpoint in {name}")
            require(isinstance(record.get("rationale"), str) and record["rationale"].strip(),
                    f"{record['episode_id']}: missing rationale in {name}")

    a_by_id = {row["episode_id"]: row for row in pass_a}
    b_by_id = {row["episode_id"]: row for row in pass_b}
    disagreements = [
        episode_id for episode_id in expected
        if graph(a_by_id[episode_id]) != graph(b_by_id[episode_id])
    ]
    require(not disagreements, f"pass graph disagreements: {sorted(disagreements)}")

    legacy_agreement = read_json("research/v4_ai_annotation_agreement.json")
    legacy_adjudication = read_json("research/v4_ai_annotation_adjudication.json")
    python_adjudication = read_json("research/v4_ai_annotation_python_adjudication.json")
    terraform_adjudication = read_json("research/v4_ai_annotation_terraform_adjudication.json")
    legacy_ids = {row["episode_id"] for row in legacy_adjudication["episodes_detail"]}
    python_ids = {row["id"] for row in load_jsonl(ROOT / "data/v4_python_source_seed.jsonl")}
    terraform_ids = {row["id"] for row in load_jsonl(ROOT / "data/v4_terraform_provider_seed.jsonl")}

    require(legacy_agreement["episodes"] == 30 and len(legacy_ids) == 30,
            "original 30-episode agreement/adjudication record is incomplete")
    require(len(python_ids) == 11, "Python seed does not contain exactly 11 episodes")
    require(len(terraform_ids) == 8, "Terraform seed does not contain exactly 8 episodes")
    adjudicated_sets = [legacy_ids, python_ids, terraform_ids]
    require(set.union(*adjudicated_sets) == expected
            and sum(len(group) for group in adjudicated_sets) == len(expected),
            "adjudication subsets do not partition the complete development corpus")

    python_ids_checked = validate_adjudication(
        python_adjudication, python_ids, "Python", a_by_id, b_by_id
    )
    terraform_ids_checked = validate_adjudication(
        terraform_adjudication, terraform_ids, "Terraform", a_by_id, b_by_id
    )
    require(all(row.get("annotation_status") == "ai_assisted_provisional"
                for row in load_jsonl(ROOT / "data/v4_python_source_seed.jsonl")),
            "Python labels must remain AI-assisted provisional")
    require(all(row.get("annotation_status") == "ai_assisted_provisional"
                for row in load_jsonl(ROOT / "data/v4_terraform_provider_seed.jsonl")),
            "Terraform labels must remain AI-assisted provisional")

    print(
        "AXIOM V4 AI annotation evidence: PASS; "
        f"{len(corpus)} corpus episodes; {len(pass_a)} pass-A records; "
        f"{len(pass_b)} pass-B records; {len(legacy_ids)} original researcher-pilot "
        f"adjudication records; {len(python_ids_checked)} Python AI-adjudication records; "
        f"{len(terraform_ids_checked)} Terraform AI-adjudication records; "
        f"{len(expected)}/{len(expected)} exact same-model review graph agreement. "
        "Structural/provenance validation only; not independent ground truth."
    )


if __name__ == "__main__":
    main()
