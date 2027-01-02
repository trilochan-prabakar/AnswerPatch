"""Blind annotation packet and inter-annotator agreement utilities for AXIOM V4.

These utilities prepare human annotation work; they do not create independent
labels, verify annotator independence, or establish semantic correctness.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from typing import Any, Iterable

from .v4_dataset import CANONICAL_RELATIONS, V4DatasetValidationError, validate_examples

PACKET_VERSION = "1.0"
QUALIFIER_FAMILIES = {
    "numeric", "temporal", "geographic", "scope", "condition",
    "polarity", "modality", "entity_relation",
}
QUALIFIER_STATUSES = {"OBSERVED", "EXPLICITLY_ABSENT", "UNASSESSED"}


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _episode_hash(row: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_json(row).encode("utf-8")).hexdigest()


def build_annotation_packet(
    examples: Iterable[dict[str, Any]],
    *,
    annotator_id: str,
) -> list[dict[str, Any]]:
    """Create a blind, deterministic packet without exposing gold transitions."""
    if not isinstance(annotator_id, str) or not annotator_id.strip():
        raise V4DatasetValidationError("annotator_id must be a non-empty string")
    rows = list(examples)
    validate_examples(rows)
    packet = []
    for row in sorted(rows, key=lambda item: item["id"]):
        packet.append({
            "packet_version": PACKET_VERSION,
            "episode_id": row["id"],
            "episode_sha256": _episode_hash(row),
            "annotator_id": annotator_id,
            "split": row["split"],
            "provenance": row["provenance"],
            "source_group": row["source_group"],
            "scenario_family": row["scenario_family"],
            "source": row.get("source"),
            "retirement_context": row.get("retirement_context"),
            "previous": row["previous"],
            "current": row["current"],
            "qualifier_assessments": [],
            "gold": None,
        })
    return packet


def validate_annotation_submission(
    packet: Iterable[dict[str, Any]],
    submission: Iterable[dict[str, Any]],
    *,
    annotation_status: str = "independently_annotated",
    annotation_method: str | None = None,
) -> dict[str, Any]:
    """Validate a submission and preserve its declared annotation provenance.

    AI workflows must explicitly pass ``ai_assisted_provisional`` and a method
    description. Structural validation never proves semantic correctness or
    annotator/model independence.
    """
    allowed_statuses = {"researcher_labelled", "independently_annotated", "adjudicated", "ai_assisted_provisional"}
    if annotation_status not in allowed_statuses:
        raise V4DatasetValidationError("unsupported annotation_status")
    if annotation_status == "ai_assisted_provisional" and (
        not isinstance(annotation_method, str) or not annotation_method.strip()
    ):
        raise V4DatasetValidationError("AI-assisted provisional submissions require annotation_method")
    if annotation_method is not None and (
        not isinstance(annotation_method, str) or not annotation_method.strip()
    ):
        raise V4DatasetValidationError("annotation_method must be non-empty text")

    packet_rows = list(packet)
    submitted_rows = list(submission)
    if not packet_rows:
        raise V4DatasetValidationError("packet must contain at least one episode")
    if any(not isinstance(row, dict) for row in packet_rows):
        raise V4DatasetValidationError("packet rows must be objects")
    expected: dict[str, dict[str, Any]] = {}
    packet_annotators: set[str] = set()
    for row in packet_rows:
        episode_id = row.get("episode_id")
        if not isinstance(episode_id, str) or not episode_id.strip():
            raise V4DatasetValidationError("packet episode_id must be a non-empty string")
        if episode_id in expected:
            raise V4DatasetValidationError("packet contains duplicate episode IDs")
        if row.get("packet_version") != PACKET_VERSION:
            raise V4DatasetValidationError(f"{episode_id}: unsupported packet_version")
        digest = row.get("episode_sha256")
        if not isinstance(digest, str) or len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            raise V4DatasetValidationError(f"{episode_id}: invalid episode_sha256")
        annotator = row.get("annotator_id")
        if not isinstance(annotator, str) or not annotator.strip():
            raise V4DatasetValidationError(f"{episode_id}: packet annotator_id is required")
        packet_annotators.add(annotator)
        if row.get("gold") is not None:
            raise V4DatasetValidationError(f"{episode_id}: original packet must not contain gold labels")
        if not isinstance(row.get("previous"), list) or not isinstance(row.get("current"), list):
            raise V4DatasetValidationError(f"{episode_id}: packet claims must be lists")
        expected[episode_id] = row
    if len(packet_annotators) != 1:
        raise V4DatasetValidationError("packet must target exactly one annotator_id")

    if any(not isinstance(row, dict) for row in submitted_rows):
        raise V4DatasetValidationError("submission rows must be objects")
    submitted_ids = [row.get("episode_id") for row in submitted_rows]
    if any(not isinstance(episode_id, str) or not episode_id.strip() for episode_id in submitted_ids):
        raise V4DatasetValidationError("submission episode_id must be a non-empty string")
    if len(submitted_ids) != len(set(submitted_ids)):
        raise V4DatasetValidationError("submission contains duplicate episode IDs")
    if set(submitted_ids) != set(expected):
        missing = sorted(set(expected) - set(submitted_ids))
        extra = sorted(set(submitted_ids) - set(expected))
        raise V4DatasetValidationError(
            f"submission episode coverage mismatch; missing={missing}, extra={extra}"
        )

    annotators: set[str] = set()
    adapted = []
    for row in submitted_rows:
        episode_id = row["episode_id"]
        source = expected[episode_id]
        if row.get("packet_version") != PACKET_VERSION:
            raise V4DatasetValidationError(f"{episode_id}: unsupported packet_version")
        if row.get("episode_sha256") != source["episode_sha256"]:
            raise V4DatasetValidationError(f"{episode_id}: packet hash mismatch")
        annotator = row.get("annotator_id")
        if not isinstance(annotator, str) or not annotator.strip():
            raise V4DatasetValidationError(f"{episode_id}: annotator_id is required")
        if annotator != source["annotator_id"]:
            raise V4DatasetValidationError(f"{episode_id}: annotator_id does not match packet")
        annotators.add(annotator)
        for field in ("source_group", "scenario_family", "split", "provenance", "previous", "current", "source", "retirement_context"):
            if row.get(field) != source.get(field):
                raise V4DatasetValidationError(f"{episode_id}: packet field {field} was modified")
        qualifiers = row.get("qualifier_assessments", [])
        if not isinstance(qualifiers, list):
            raise V4DatasetValidationError(f"{episode_id}: qualifier_assessments must be a list")
        for item in qualifiers:
            if not isinstance(item, dict):
                raise V4DatasetValidationError(f"{episode_id}: qualifier assessment must be an object")
            if item.get("side") not in {"previous", "current"}:
                raise V4DatasetValidationError(f"{episode_id}: invalid qualifier side")
            index = item.get("claim_index")
            if type(index) is not int or not 0 <= index < len(source[item["side"]]):
                raise V4DatasetValidationError(f"{episode_id}: qualifier claim_index out of range")
            if item.get("family") not in QUALIFIER_FAMILIES:
                raise V4DatasetValidationError(f"{episode_id}: unsupported qualifier family")
            if item.get("status") not in QUALIFIER_STATUSES:
                raise V4DatasetValidationError(f"{episode_id}: unsupported qualifier status")
            span = item.get("span")
            if item["status"] == "OBSERVED" and (not isinstance(span, str) or not span.strip()):
                raise V4DatasetValidationError(f"{episode_id}: OBSERVED qualifier requires an exact span")
            if span is not None and (not isinstance(span, str) or not span.strip()):
                raise V4DatasetValidationError(f"{episode_id}: qualifier span must be non-empty text")
        edges = row.get("gold")
        if not isinstance(edges, list) or not edges:
            raise V4DatasetValidationError(f"{episode_id}: gold transition edges are required")
        adapted.append({
            "id": episode_id,
            "split": source["split"],
            "provenance": source["provenance"],
            "source_group": source["source_group"],
            "scenario_family": source["scenario_family"],
            "retirement_context": source.get("retirement_context"),
            "annotation_status": annotation_status,
            "annotation_method": annotation_method,
            "previous": source["previous"],
            "current": source["current"],
            "gold": edges,
        })
    validate_examples(adapted)
    return {
        "episodes": len(adapted),
        "annotator_id": next(iter(annotators)),
        "annotation_status": annotation_status,
        "annotation_method": annotation_method,
        "qualifier_assessments": sum(len(row.get("qualifier_assessments", [])) for row in submitted_rows),
        "structural_validation_passed": True,
        "semantic_correctness_verified": False,
        "independence_verified": False,
    }


def _graph_label(row: dict[str, Any]) -> str:
    edges = sorted(
        (
            tuple(edge["source_indices"]),
            tuple(edge["target_indices"]),
            edge["relation"],
        )
        for edge in row["gold"]
    )
    return _canonical_json(edges)


def compare_annotation_submissions(
    first: Iterable[dict[str, Any]],
    second: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """Compute exact graph agreement and nominal Cohen's kappa by episode."""
    first_rows = list(first)
    second_rows = list(second)
    if not first_rows or not second_rows:
        raise V4DatasetValidationError("annotator submissions must cover the same non-empty episode set")
    if any(not isinstance(row, dict) for row in first_rows + second_rows):
        raise V4DatasetValidationError("annotator submission rows must be objects")

    def index_submission(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        ids = [row.get("episode_id") for row in rows]
        if any(not isinstance(value, str) or not value.strip() for value in ids):
            raise V4DatasetValidationError("submission episode_id must be a non-empty string")
        if len(ids) != len(set(ids)):
            raise V4DatasetValidationError("submission contains duplicate episode IDs")
        for row in rows:
            if row.get("packet_version") != PACKET_VERSION:
                raise V4DatasetValidationError("submission contains unsupported packet_version")
            if not isinstance(row.get("episode_sha256"), str):
                raise V4DatasetValidationError("submission contains missing episode hash")
            if not isinstance(row.get("annotator_id"), str) or not row["annotator_id"].strip():
                raise V4DatasetValidationError("submission contains missing annotator ID")
            if not isinstance(row.get("gold"), list) or not row["gold"]:
                raise V4DatasetValidationError(f"{row['episode_id']}: gold transition edges are required")
            _graph_label(row)
        return {row["episode_id"]: row for row in rows}

    left = index_submission(first_rows)
    right = index_submission(second_rows)
    if set(left) != set(right):
        raise V4DatasetValidationError("annotator submissions must cover the same non-empty episode set")
    left_ids = {row["annotator_id"] for row in left.values()}
    right_ids = {row["annotator_id"] for row in right.values()}
    if len(left_ids) != 1 or len(right_ids) != 1 or left_ids == right_ids:
        raise V4DatasetValidationError("agreement requires two distinct annotator IDs")
    for episode_id in left:
        if left[episode_id]["episode_sha256"] != right[episode_id]["episode_sha256"]:
            raise V4DatasetValidationError(f"{episode_id}: annotators did not receive the same episode")

    labels_a = [_graph_label(left[key]) for key in sorted(left)]
    labels_b = [_graph_label(right[key]) for key in sorted(left)]
    n = len(labels_a)
    observed = sum(a == b for a, b in zip(labels_a, labels_b)) / n
    categories = set(labels_a) | set(labels_b)
    count_a, count_b = Counter(labels_a), Counter(labels_b)
    expected = sum((count_a[label] / n) * (count_b[label] / n) for label in categories)
    kappa = (observed - expected) / (1 - expected) if expected < 1 else None
    return {
        "episodes": n,
        "annotators": [next(iter(left_ids)), next(iter(right_ids))],
        "exact_graph_agreement": round(observed, 6),
        "cohens_kappa_nominal_episode_graph": round(kappa, 6) if kappa is not None else None,
        "kappa_status": "defined" if kappa is not None else "undefined_perfect_marginal_agreement",
        "interpretation_note": "Agreement statistic only; does not establish annotator expertise, independence, or gold-label correctness.",
    }

