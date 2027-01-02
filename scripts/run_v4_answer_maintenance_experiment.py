"""Run a real-provider answer-maintenance experiment on V4 development episodes.

The experiment generates a prior answer from prior evidence, extracts its claims,
and compares full answer regeneration with V4-guided selective claim maintenance.
Current episode claims are the source-derived reference claims. Results are
development diagnostics only; they are not a sealed test or independent gold set.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
import os
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from axiom.llm import (
    GenerationError,
    configured,
    extract_atomic_claims,
    generate_grounded_answer,
)
from axiom.v4 import reconcile_claims

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUTS = [
    ROOT / "data/v4_researcher_pilot.jsonl",
    ROOT / "data/v4_public_source_seed.jsonl",
    ROOT / "data/v4_kubernetes_source_seed.jsonl",
    ROOT / "data/v4_python_source_seed.jsonl",
    ROOT / "data/v4_terraform_provider_seed.jsonl",
]
PROMPT_VERSION = "axiom-v4-answer-maintenance-e2e-v1"


def read_rows(paths: list[Path]) -> list[dict]:
    rows = []
    for path in paths:
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number}: invalid JSON") from exc
            row["_dataset_file"] = path.name
            rows.append(row)
    return rows


def evidence_blocks(claims: list[str], row: dict, version: str) -> list[dict]:
    source = row.get("source") or {}
    source_name = " — ".join(
        value for value in (source.get("publisher"), source.get("title"), version) if value
    ) or f"{row['id']}:{version}"
    return [{"source_name": source_name, "content": claim} for claim in claims]


def selective_claims(previous: list[str], current: list[str], threshold: float) -> tuple[list[str], list[dict]]:
    transitions = reconcile_claims(previous, current, threshold=threshold)["transitions"]
    by_target: dict[int, str] = {}
    for edge in transitions:
        sources = edge["source_indices"]
        targets = edge["target_indices"]
        relation = edge["relation"]
        if relation in {"UNCHANGED", "PARAPHRASE"} and len(sources) == 1 and len(targets) == 1:
            by_target[targets[0]] = previous[sources[0]]
        else:
            # Changed, new, split/merge and inconclusive targets use current source text.
            # This deliberately prefers current evidence over carrying uncertain old claims.
            for target in targets:
                by_target[target] = current[target]
    return [by_target[index] for index in range(len(current))], transitions


def normalized(values: list[str]) -> list[str]:
    return [" ".join(value.casefold().split()).strip(" .,!?:;") for value in values]


def run(rows: list[dict], *, threshold: float, limit: int | None) -> dict:
    if not configured():
        raise GenerationError(
            "Set AXIOM_LLM_BASE_URL, AXIOM_LLM_MODEL and (if required) AXIOM_LLM_API_KEY."
        )
    selected = rows[:limit] if limit is not None else rows
    results = []
    skipped = []
    relation_counts: Counter[str] = Counter()
    for row in selected:
        previous, current = row.get("previous", []), row.get("current", [])
        if not previous or not current:
            skipped.append({"episode_id": row["id"], "reason": "requires non-empty previous and current claim sets"})
            continue
        question = row.get(
            "question",
            "What does the source state about the system's behavior, capabilities, limits and conditions?",
        )
        prior_answer = generate_grounded_answer(
            question, evidence_blocks(previous, row, "previous source version")
        )
        prior_answer_claims = extract_atomic_claims(question, prior_answer)
        selective, transitions = selective_claims(prior_answer_claims, current, threshold)
        selective_answer = generate_grounded_answer(
            question, evidence_blocks(selective, row, "V4-selected current evidence")
        )
        selective_answer_claims = extract_atomic_claims(question, selective_answer)
        regenerated_answer = generate_grounded_answer(
            question, evidence_blocks(current, row, "current source version")
        )
        regenerated_claims = extract_atomic_claims(question, regenerated_answer)

        current_norm = normalized(current)
        selective_norm = normalized(selective_answer_claims)
        regenerated_norm = normalized(regenerated_claims)
        results.append({
            "episode_id": row["id"],
            "dataset_file": row["_dataset_file"],
            "split": row["split"],
            "provenance": row["provenance"],
            "annotation_status": row["annotation_status"],
            "previous_answer": prior_answer,
            "previous_answer_claims": prior_answer_claims,
            "current_source_claims": current,
            "full_regenerated_answer": regenerated_answer,
            "full_regenerated_claims": regenerated_claims,
            "v4_selected_evidence_claims": selective,
            "v4_selective_answer": selective_answer,
            "v4_selective_answer_claims": selective_answer_claims,
            "transitions": transitions,
            "exact_source_claim_coverage": {
                "full_regeneration": round(len(set(regenerated_norm) & set(current_norm)) / len(current_norm), 4),
                "v4_selective": round(len(set(selective_norm) & set(current_norm)) / len(current_norm), 4),
            },
            "generation_calls": {"full_regeneration": 1, "v4_selective_answer_generation": 0},
            "evidence_chars": {
                "full_regeneration": sum(len(x) for x in current),
                "v4_selective": sum(len(x) for x in current),
            },
        })
        relation_counts.update(edge["relation"] for edge in transitions)

    def mean(values: list[float]) -> float:
        return round(sum(values) / len(values), 4) if values else 0.0

    return {
        "report_version": "1.0",
        "run_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "experiment": "real_provider_answer_maintenance_development_evaluation",
        "prompt_version": PROMPT_VERSION,
        "provider_base_host": urlsplit(os.environ["AXIOM_LLM_BASE_URL"]).netloc,
        "model": os.environ["AXIOM_LLM_MODEL"],
        "threshold": threshold,
        "episodes_requested": len(selected),
        "episodes_evaluated": len(results),
        "episodes_skipped": skipped,
        "relation_counts_from_model_extracted_prior_claims": dict(sorted(relation_counts.items())),
        "aggregate_metrics": {
            "mean_exact_source_claim_coverage_full_regeneration": mean([
                x["exact_source_claim_coverage"]["full_regeneration"] for x in results
            ]),
            "mean_exact_source_claim_coverage_v4_selective": mean([
                x["exact_source_claim_coverage"]["v4_selective"] for x in results
            ]),
            "full_regeneration_answer_generation_calls": len(results),
            "v4_selective_answer_generation_calls": len(results),
            "generation_calls_saved_by_selective_path": 0,
        },
        "limitations": [
            "Development-only episodes; no sealed test data are used.",
            "The current source claim arrays are source-derived reference statements, not a complete independent answer-quality oracle.",
            "Exact normalized claim coverage is a surface metric and does not establish semantic entailment.",
            "Both V4 selective maintenance and full regeneration invoke the configured provider once for answer generation; selective maintenance receives V4-selected evidence while full regeneration receives all current source claims.",
            "This harness compares answer-generation quality under different evidence-selection strategies; it does not claim generation-call savings. Token, latency and cost comparisons require provider usage metadata and repeated controlled runs.",
            "Prior answers and full-regeneration answers are generated by the configured provider; model stochasticity and provider details must be considered when comparing runs.",
            "This experiment does not establish production latency, token cost, factuality, or superiority without a larger controlled study and independent review.",
        ],
        "episodes": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", action="append", type=Path, help="JSONL input; repeatable")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--threshold", type=float, default=0.48)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    if not 0 < args.threshold <= 1:
        parser.error("--threshold must be in (0, 1]")
    paths = args.input or DEFAULT_INPUTS
    rows = read_rows(paths)
    report = run(rows, threshold=args.threshold, limit=args.limit)
    report["input_manifest"] = [
        {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "bytes": path.stat().st_size}
        for path in paths
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "episodes_evaluated": report["episodes_evaluated"],
        "episodes_skipped": len(report["episodes_skipped"]),
        "aggregate_metrics": report["aggregate_metrics"],
    }, indent=2))


if __name__ == "__main__":
    main()
