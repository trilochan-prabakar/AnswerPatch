"""Validation and provenance manifest utilities for the AXIOM V4 natural-language dataset.

This module validates externally authored/adjudicated benchmark episodes. It does
not generate labels or imply that a dataset has been independently annotated.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit

CANONICAL_RELATIONS = {
    "UNCHANGED",
    "PARAPHRASE",
    "REFINEMENT",
    "QUALIFICATION",
    "FACTUAL_MODIFICATION",
    "POLARITY_OR_MODALITY_CHANGE",
    "CONTRADICTION",
    "SUPERSESSION",
    "SPLIT",
    "MERGE",
    "WITHDRAWAL",
    "NEW",
    "INCONCLUSIVE",
}
SPLITS = {"development", "calibration", "test"}
PROVENANCE_CLASSES = {
    "public_source_derived",
    "researcher_authored",
    "controlled_synthetic",
    "adapted_scenario",
}
ANNOTATION_STATUSES = {
    "researcher_labelled",
    "independently_annotated",
    "adjudicated",
    "ai_assisted_provisional",
}


class V4DatasetValidationError(ValueError):
    """Raised when a V4 benchmark dataset violates its declared contract."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise V4DatasetValidationError(message)


def validate_examples(
    examples: Iterable[dict[str, Any]],
    *,
    require_split_disjointness: bool = True,
) -> dict[str, Any]:
    """Validate episode structure, labels, endpoints, provenance and split groups.

    Each episode requires: id, split, provenance, source_group, scenario_family,
    annotation_status, previous, current and gold. The gold field is a list of
    transition-edge dictionaries. This function validates structure only; it
    cannot verify semantic correctness or annotator independence.
    """
    rows = list(examples)
    _require(bool(rows), "dataset must contain at least one episode")
    seen_ids: set[str] = set()
    split_groups: dict[str, dict[str, set[str]]] = {
        "source_group": defaultdict(set),
        "scenario_family": defaultdict(set),
        "source_url": defaultdict(set),
    }
    split_claims: dict[str, set[str]] = defaultdict(set)
    source_groups_by_split: dict[str, set[str]] = defaultdict(set)
    source_urls_by_split: dict[str, set[str]] = defaultdict(set)
    claims_by_split: dict[str, set[str]] = defaultdict(set)
    relation_counts: Counter[str] = Counter()
    provenance_counts: Counter[str] = Counter()
    annotation_counts: Counter[str] = Counter()
    split_counts: Counter[str] = Counter()

    for row_number, row in enumerate(rows, start=1):
        prefix = f"episode row {row_number}"
        _require(isinstance(row, dict), f"{prefix}: episode must be an object")
        required = {
            "id", "split", "provenance", "source_group", "scenario_family",
            "annotation_status", "previous", "current", "gold",
        }
        missing = sorted(required - set(row))
        _require(not missing, f"{prefix}: missing required fields: {', '.join(missing)}")

        episode_id = row["id"]
        _require(isinstance(episode_id, str) and episode_id.strip(),
                 f"{prefix}: id must be a non-empty string")
        _require(episode_id not in seen_ids, f"{prefix}: duplicate episode id {episode_id!r}")
        seen_ids.add(episode_id)

        split = row["split"]
        _require(isinstance(split, str) and split in SPLITS,
                 f"{prefix}: unsupported split {split!r}")
        split_counts[split] += 1

        provenance = row["provenance"]
        _require(isinstance(provenance, str) and provenance in PROVENANCE_CLASSES,
                 f"{prefix}: unsupported provenance class {provenance!r}")
        provenance_counts[provenance] += 1

        source_metadata = row.get("source")
        if provenance == "public_source_derived":
            _require(isinstance(source_metadata, dict),
                     f"{prefix}: public_source_derived episodes require source metadata")
        if source_metadata is not None:
            _require(isinstance(source_metadata, dict),
                     f"{prefix}: source metadata must be an object")
            for source_field in ("publisher", "title", "url", "locator"):
                source_value = source_metadata.get(source_field)
                _require(isinstance(source_value, str) and source_value.strip(),
                         f"{prefix}: source.{source_field} must be a non-empty string")
            parsed_source_url = urlsplit(source_metadata["url"])
            _require(parsed_source_url.scheme == "https" and bool(parsed_source_url.netloc),
                     f"{prefix}: source.url must be an absolute HTTPS URL")
            canonical_source_url = (
                f"https://{parsed_source_url.netloc.lower()}"
                f"{parsed_source_url.path.rstrip('/') or '/'}"
                f"{'?' + parsed_source_url.query if parsed_source_url.query else ''}"
            )
            split_groups["source_url"][canonical_source_url].add(split)
            source_urls_by_split[split].add(canonical_source_url)

        annotation_status = row["annotation_status"]
        _require(isinstance(annotation_status, str) and annotation_status in ANNOTATION_STATUSES,
                 f"{prefix}: unsupported annotation_status {annotation_status!r}")
        annotation_counts[annotation_status] += 1

        for field in ("source_group", "scenario_family"):
            value = row[field]
            _require(isinstance(value, str) and value.strip(),
                     f"{prefix}: {field} must be a non-empty string")
            split_groups[field][value].add(split)
            if field == "source_group":
                source_groups_by_split[split].add(value)

        for field in ("previous", "current"):
            claims = row[field]
            _require(isinstance(claims, list),
                     f"{prefix}: {field} must be a list")
            _require(all(isinstance(claim, str) and claim.strip() for claim in claims),
                     f"{prefix}: {field} must contain only non-empty strings")
            for claim in claims:
                normalized_claim = " ".join(claim.casefold().split())
                if normalized_claim:
                    split_claims[normalized_claim].add(split)
                    claims_by_split[split].add(normalized_claim)

        edges = row["gold"]
        _require(isinstance(edges, list) and edges,
                 f"{prefix}: gold must be a non-empty edge list")
        if any(isinstance(edge, dict) and edge.get("relation") == "WITHDRAWAL" for edge in edges):
            retirement = row.get("retirement_context")
            _require(isinstance(retirement, dict),
                     f"{prefix}: WITHDRAWAL requires explicit retirement_context")
            for field in ("provenance", "evidence"):
                value = retirement.get(field)
                _require(isinstance(value, str) and value.strip(),
                         f"{prefix}: retirement_context.{field} must be non-empty text")
            retirement_indices = retirement.get("source_indices")
            _require(isinstance(retirement_indices, list) and bool(retirement_indices),
                     f"{prefix}: retirement_context.source_indices must be a non-empty list")
            _require(all(type(index) is int for index in retirement_indices),
                     f"{prefix}: retirement_context.source_indices must contain integers")
            _require(len(retirement_indices) == len(set(retirement_indices)),
                     f"{prefix}: retirement_context.source_indices contains duplicates")
            _require(all(0 <= index < len(row["previous"]) for index in retirement_indices),
                     f"{prefix}: retirement_context.source_indices contains an out-of-range index")
            withdrawal_sources = {
                index for edge in edges if isinstance(edge, dict) and edge.get("relation") == "WITHDRAWAL"
                for index in (edge.get("source_indices") if isinstance(edge.get("source_indices"), list) else [])
                if type(index) is int
            }
            _require(withdrawal_sources == set(retirement_indices),
                     f"{prefix}: retirement_context source_indices must exactly match WITHDRAWAL sources")
        elif row.get("retirement_context") is not None:
            retirement = row["retirement_context"]
            _require(isinstance(retirement, dict), f"{prefix}: retirement_context must be an object")
            for field in ("provenance", "evidence"):
                value = retirement.get(field)
                _require(isinstance(value, str) and value.strip(),
                         f"{prefix}: retirement_context.{field} must be non-empty text")
            retirement_indices = retirement.get("source_indices")
            _require(isinstance(retirement_indices, list) and bool(retirement_indices),
                     f"{prefix}: retirement_context.source_indices must be a non-empty list")
            _require(all(type(index) is int and 0 <= index < len(row["previous"]) for index in retirement_indices),
                     f"{prefix}: retirement_context.source_indices contains an invalid index")
            _require(len(retirement_indices) == len(set(retirement_indices)),
                     f"{prefix}: retirement_context.source_indices contains duplicates")
        seen_edges: set[tuple[tuple[int, ...], tuple[int, ...], str]] = set()
        seen_source_endpoints: set[int] = set()
        seen_target_endpoints: set[int] = set()
        for edge_number, edge in enumerate(edges, start=1):
            edge_prefix = f"{prefix}, edge {edge_number}"
            _require(isinstance(edge, dict), f"{edge_prefix}: edge must be an object")
            for field in ("source_indices", "target_indices", "relation", "rationale"):
                _require(field in edge, f"{edge_prefix}: missing {field}")
            source = edge["source_indices"]
            target = edge["target_indices"]
            relation = edge["relation"]
            rationale = edge["rationale"]
            _require(isinstance(source, list) and isinstance(target, list),
                     f"{edge_prefix}: endpoints must be lists")
            _require(all(type(index) is int for index in source + target),
                     f"{edge_prefix}: endpoint indices must be integers")
            _require(len(source) == len(set(source)) and len(target) == len(set(target)),
                     f"{edge_prefix}: duplicate endpoint index")
            _require(all(0 <= index < len(row["previous"]) for index in source),
                     f"{edge_prefix}: source index out of range")
            _require(all(0 <= index < len(row["current"]) for index in target),
                     f"{edge_prefix}: target index out of range")
            _require(not (seen_source_endpoints & set(source)),
                     f"{edge_prefix}: source endpoint is assigned to more than one transition")
            _require(not (seen_target_endpoints & set(target)),
                     f"{edge_prefix}: target endpoint is assigned to more than one transition")
            seen_source_endpoints.update(source)
            seen_target_endpoints.update(target)
            _require(isinstance(relation, str) and relation in CANONICAL_RELATIONS,
                     f"{edge_prefix}: unsupported relation {relation!r}")
            _require(isinstance(rationale, str) and rationale.strip(),
                     f"{edge_prefix}: rationale must be a non-empty string")

            if relation == "NEW":
                _require(not source and bool(target),
                         f"{edge_prefix}: NEW requires no sources and at least one target")
            elif relation == "WITHDRAWAL":
                _require(bool(source) and not target,
                         f"{edge_prefix}: WITHDRAWAL requires sources and no targets")
            else:
                _require(bool(source) and bool(target),
                         f"{edge_prefix}: relation requires both source and target endpoints")

            if relation == "SPLIT":
                _require(len(source) == 1 and len(target) >= 2,
                         f"{edge_prefix}: SPLIT requires one source and at least two targets")
            if relation == "MERGE":
                _require(len(source) >= 2 and len(target) == 1,
                         f"{edge_prefix}: MERGE requires at least two sources and one target")
            if relation not in {"SPLIT", "MERGE", "NEW", "WITHDRAWAL"}:
                _require(len(source) == 1 and len(target) == 1,
                         f"{edge_prefix}: one-to-one relation requires exactly one endpoint per side")

            key = (tuple(source), tuple(target), relation)
            _require(key not in seen_edges, f"{edge_prefix}: duplicate transition edge")
            seen_edges.add(key)
            relation_counts[relation] += 1

        _require(seen_source_endpoints == set(range(len(row["previous"]))),
                 f"{prefix}: gold graph must cover every previous claim exactly once")
        _require(seen_target_endpoints == set(range(len(row["current"]))),
                 f"{prefix}: gold graph must cover every current claim exactly once")

    if require_split_disjointness:
        for field, groups in split_groups.items():
            overlaps = sorted(group for group, partitions in groups.items() if len(partitions) > 1)
            _require(not overlaps,
                     f"split leakage: {field} appears in multiple partitions: {', '.join(overlaps)}")
        overlapping_claims = sorted(
            claim for claim, partitions in split_claims.items() if len(partitions) > 1
        )
        _require(
            not overlapping_claims,
            "split leakage: normalized claim text appears in multiple partitions",
        )

    return {
        "episodes": len(rows),
        "split_counts": dict(sorted(split_counts.items())),
        "relation_edge_counts": dict(sorted(relation_counts.items())),
        "provenance_counts": dict(sorted(provenance_counts.items())),
        "annotation_status_counts": dict(sorted(annotation_counts.items())),
        "source_group_counts_by_split": {
            split: len(source_groups_by_split[split]) for split in sorted(SPLITS)
        },
        "source_url_counts_by_split": {
            split: len(source_urls_by_split[split]) for split in sorted(SPLITS)
        },
        "unique_claim_counts_by_split": {
            split: len(claims_by_split[split]) for split in sorted(SPLITS)
        },
        "unique_source_groups": len({group for groups in source_groups_by_split.values() for group in groups}),
        "unique_source_urls": len({url for urls in source_urls_by_split.values() for url in urls}),
        "split_disjointness_checked": require_split_disjointness,
        "semantic_correctness_verified": False,
        "independent_annotation_verified": False,
    }


def load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    """Load JSONL and report malformed lines with their physical line number."""
    source = Path(path)
    rows: list[dict[str, Any]] = []
    for line_number, raw in enumerate(source.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise V4DatasetValidationError(
                f"line {line_number}: invalid JSON: {exc.msg}"
            ) from exc
        _require(isinstance(value, dict), f"line {line_number}: JSON value must be an object")
        rows.append(value)
    return rows


def build_manifest(path: str | Path, *, require_split_disjointness: bool = True) -> dict[str, Any]:
    """Validate a JSONL dataset and return a content-addressed structural manifest."""
    source = Path(path)
    payload = source.read_bytes()
    rows = load_jsonl(source)
    summary = validate_examples(rows, require_split_disjointness=require_split_disjointness)
    return {
        "manifest_version": "1.0",
        "dataset_file": source.name,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "bytes": len(payload),
        **summary,
    }
