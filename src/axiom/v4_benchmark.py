"""Deterministic synthetic benchmark and evaluation for AXIOM V4.

This controlled fixture is a development benchmark, not a natural-language
generalization claim. Gold labels are generated from explicit transformations.
"""
from __future__ import annotations

import json
import os
from difflib import SequenceMatcher
from pathlib import Path
from typing import Iterable

from .text import normalize, tokens
from .claims import infer_lineage
from .nli import NLIValidator
from .v4 import _maximum_weight_matching
from .llm import GenerationError, configured as llm_configured, judge_claim_transition
from .v4 import reconcile_claims


def generate_synthetic_examples() -> list[dict]:
    services = ["portal", "registry", "dashboard", "gateway", "catalog"]
    city_pairs = [
        ("Chennai", "Bengaluru"),
        ("Pune", "Mumbai"),
        ("Delhi", "Jaipur"),
        ("Kochi", "Coimbatore"),
        ("Hyderabad", "Mysuru"),
    ]
    examples: list[dict] = []
    for index, service in enumerate(services):
        first_city, second_city = city_pairs[index]
        first_value = 8 + index * 4
        second_value = first_value + 7
        variant_split = "development" if index < 3 else ("calibration" if index == 3 else "test")

        def add(name: str, previous: list[str], current: list[str], gold: list[dict]) -> None:
            examples.append({
                "id": f"v4-{name}-{index + 1:02d}",
                "family": name,
                "split": variant_split,
                "previous": previous,
                "current": current,
                "gold": gold,
                "provenance": "synthetic_controlled_transformation",
            })

        add("unchanged", [f"The {service} supports {first_value} users."],
            [f"The {service} supports {first_value} users!"],
            [{"source_indices": [0], "target_indices": [0], "relation": "UNCHANGED"}])
        add("paraphrase", [f"The {service} supports {first_value} users."],
            [f"{first_value} users are supported by the {service}."],
            [{"source_indices": [0], "target_indices": [0], "relation": "PARAPHRASE"}])
        add("numeric_change", [f"The {service} supports {first_value} users."],
            [f"The {service} supports {second_value} users."],
            [{"source_indices": [0], "target_indices": [0], "relation": "FACTUAL_MODIFICATION"}])
        add("unit_change", [f"The {service} retains data for {first_value} days."],
            [f"The {service} retains data for {first_value} weeks."],
            [{"source_indices": [0], "target_indices": [0], "relation": "FACTUAL_MODIFICATION"}])
        add("comparator_change", [f"The {service} supports at least {first_value} users."],
            [f"The {service} supports at most {first_value} users."],
            [{"source_indices": [0], "target_indices": [0], "relation": "FACTUAL_MODIFICATION"}])
        add("temporal_change", [f"The {service} remains active until June 2027."],
            [f"The {service} remains active until July 2027."],
            [{"source_indices": [0], "target_indices": [0], "relation": "QUALIFICATION"}])
        add("geographic_change", [f"The {service} is available in {first_city}."],
            [f"The {service} is available in {second_city}."],
            [{"source_indices": [0], "target_indices": [0], "relation": "QUALIFICATION"}])
        add("scope_change", [f"Users can access the {service}."],
            [f"Only users can access the {service}."],
            [{"source_indices": [0], "target_indices": [0], "relation": "QUALIFICATION"}])
        add("condition_change", [f"Users can access the {service}."],
            [f"Users can access the {service} only if authenticated."],
            [{"source_indices": [0], "target_indices": [0], "relation": "QUALIFICATION"}])
        add("contradiction", [f"The {service} is available."],
            [f"The {service} is not available."],
            [{"source_indices": [0], "target_indices": [0], "relation": "CONTRADICTION"}])
        add("modality_change", [f"The {service} can accept applications."],
            [f"The {service} must accept applications."],
            [{"source_indices": [0], "target_indices": [0], "relation": "POLARITY_OR_MODALITY_CHANGE"}])
        add("split", [f"The {service} is available in {first_city} and {second_city}."],
            [f"The {service} is available in {first_city}.",
             f"The {service} is available in {second_city}."],
            [{"source_indices": [0], "target_indices": [0, 1], "relation": "SPLIT"}])
        add("merge", [f"The {service} is available in {first_city}.",
                     f"The {service} is available in {second_city}."],
            [f"The {service} is available in {first_city} and {second_city}."],
            [{"source_indices": [0, 1], "target_indices": [0], "relation": "MERGE"}])
        add("supersession", [f"The {service} supports {first_value} users."],
            [f"The {service} replaces the previous limit and supports {second_value} users."],
            [{"source_indices": [0], "target_indices": [0], "relation": "SUPERSESSION"}])
        add("withdrawal_new", [f"The {service} is available in {first_city}."],
            [f"The policy applies to external contractors."],
            [{"source_indices": [0], "target_indices": [], "relation": "WITHDRAWAL"},
             {"source_indices": [], "target_indices": [0], "relation": "NEW"}])
        examples[-1]["retirement_evidence"] = {"0": "The controlled synthetic scenario explicitly states that the prior availability feature was retired."}
        add("new", [], [f"The {service} is available in {first_city}."],
            [{"source_indices": [], "target_indices": [0], "relation": "NEW"}])
        add("withdrawal", [f"The {service} is available in {first_city}."], [],
            [{"source_indices": [0], "target_indices": [], "relation": "WITHDRAWAL"}])
        examples[-1]["retirement_evidence"] = {"0": "The controlled synthetic scenario explicitly states that the prior availability feature was retired."}
    return examples


def write_synthetic_benchmark(path: str | Path) -> dict:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    examples = generate_synthetic_examples()
    destination.write_text(
        "".join(json.dumps(item, sort_keys=True) + "\n" for item in examples),
        encoding="utf-8",
    )
    return {"path": str(destination), "examples": len(examples), "format": "jsonl"}


def _edge(item: dict) -> tuple[tuple[int, ...], tuple[int, ...], str]:
    return (
        tuple(item.get("source_indices", ())),
        tuple(item.get("target_indices", ())),
        item["relation"],
    )


def _exact_baseline(previous: list[str], current: list[str]) -> list[dict]:
    remaining = list(range(len(current)))
    result = []
    for old_index, old in enumerate(previous):
        match = next((j for j in remaining if normalize(old) == normalize(current[j])), None)
        if match is None:
            result.append({"source_indices": [old_index], "target_indices": [], "relation": "WITHDRAWAL"})
        else:
            remaining.remove(match)
            result.append({"source_indices": [old_index], "target_indices": [match], "relation": "UNCHANGED"})
    result.extend({"source_indices": [], "target_indices": [j], "relation": "NEW"} for j in remaining)
    return result


def _fuzzy_baseline(previous: list[str], current: list[str], threshold: float = 0.52) -> list[dict]:
    pairs = []
    for i, old in enumerate(previous):
        for j, new in enumerate(current):
            lexical = len(tokens(old) & tokens(new)) / max(1, len(tokens(old) | tokens(new)))
            sequence = SequenceMatcher(None, normalize(old), normalize(new)).ratio()
            pairs.append((0.65 * lexical + 0.35 * sequence, i, j))
    pairs.sort(key=lambda item: (-item[0], item[1], item[2]))
    used_old, used_new, result = set(), set(), []
    for score, i, j in pairs:
        if score < threshold or i in used_old or j in used_new:
            continue
        result.append({"source_indices": [i], "target_indices": [j], "relation": "PARAPHRASE"})
        used_old.add(i)
        used_new.add(j)
    result.extend({"source_indices": [i], "target_indices": [], "relation": "WITHDRAWAL"}
                  for i in range(len(previous)) if i not in used_old)
    result.extend({"source_indices": [], "target_indices": [j], "relation": "NEW"}
                  for j in range(len(current)) if j not in used_new)
    return result


def _v2_lineage_baseline(previous: list[str], current: list[str], threshold: float = 0.55) -> list[dict]:
    """Adapt the existing V2 conservative lineage matcher without hiding its limits."""
    raw = infer_lineage(previous, current, threshold=threshold)
    result: list[dict] = []
    split_targets: dict[int, list[int]] = {}
    merge_sources: dict[int, list[int]] = {}
    consumed_sources: set[int] = set()
    consumed_targets: set[int] = set()

    for item in raw:
        source = item["source_index"]
        target = item["target_index"]
        relation = item["relation"]
        if relation == "SPLIT_FROM" and target is not None:
            split_targets.setdefault(source, []).append(target)
        elif relation == "MERGED_FROM" and target is not None:
            merge_sources.setdefault(target, []).append(source)

    for source, targets in sorted(split_targets.items()):
        unique_targets = sorted(set(targets))
        result.append({"source_indices": [source], "target_indices": unique_targets, "relation": "SPLIT"})
        consumed_sources.add(source)
        consumed_targets.update(unique_targets)
    for target, sources in sorted(merge_sources.items()):
        unique_sources = sorted(set(sources))
        if target not in consumed_targets and not any(source in consumed_sources for source in unique_sources):
            result.append({"source_indices": unique_sources, "target_indices": [target], "relation": "MERGE"})
            consumed_sources.update(unique_sources)
            consumed_targets.add(target)

    for item in raw:
        source, target, relation = item["source_index"], item["target_index"], item["relation"]
        if source in consumed_sources or (target is not None and target in consumed_targets):
            continue
        if relation == "SAME_CLAIM":
            result.append({"source_indices": [source], "target_indices": [target], "relation": "UNCHANGED"})
            consumed_sources.add(source)
            consumed_targets.add(target)
        elif relation == "SAME_FACT_REPHRASED":
            result.append({"source_indices": [source], "target_indices": [target], "relation": "PARAPHRASE"})
            consumed_sources.add(source)
            consumed_targets.add(target)
        elif relation == "REPLACES_OR_RETIRED":
            result.append({"source_indices": [source], "target_indices": [], "relation": "WITHDRAWAL"})
            consumed_sources.add(source)

    result.extend(
        {"source_indices": [index], "target_indices": [], "relation": "WITHDRAWAL"}
        for index in range(len(previous)) if index not in consumed_sources
    )
    result.extend(
        {"source_indices": [], "target_indices": [index], "relation": "NEW"}
        for index in range(len(current)) if index not in consumed_targets
    )
    return result


def _nli_baseline(
    previous: list[str], current: list[str], validator: NLIValidator,
    threshold: float = 0.75,
) -> list[dict]:
    scores_matrix: list[list[float]] = []
    relation_matrix: list[list[str]] = []
    for old in previous:
        scores, relations = [], []
        for new in current:
            forward = validator.validate(old, new)
            reverse = validator.validate(new, old)
            contradiction = max(forward.contradiction, reverse.contradiction)
            entailment = max(forward.entailment, reverse.entailment)
            scores.append(max(contradiction, entailment))
            if contradiction >= threshold and contradiction >= entailment:
                relations.append("CONTRADICTION")
            elif forward.entailment >= threshold and reverse.entailment >= threshold:
                relations.append("PARAPHRASE")
            elif entailment >= threshold:
                relations.append("QUALIFICATION")
            else:
                relations.append("INCONCLUSIVE")
        scores_matrix.append(scores)
        relation_matrix.append(relations)
    assignments = _maximum_weight_matching(scores_matrix, threshold)
    used_old, used_new, result = set(), set(), []
    for old_index, new_index in assignments:
        result.append({
            "source_indices": [old_index],
            "target_indices": [new_index],
            "relation": relation_matrix[old_index][new_index],
        })
        used_old.add(old_index)
        used_new.add(new_index)
    result.extend(
        {"source_indices": [index], "target_indices": [], "relation": "WITHDRAWAL"}
        for index in range(len(previous)) if index not in used_old
    )
    result.extend(
        {"source_indices": [], "target_indices": [index], "relation": "NEW"}
        for index in range(len(current)) if index not in used_new
    )
    return result


def _embedding_baseline(previous: list[str], current: list[str], vectors: dict[str, object]) -> list[dict]:
    import numpy as np

    scores = []
    for old in previous:
        row = []
        for new in current:
            left, right = vectors[old], vectors[new]
            row.append(float(np.dot(left, right)))
        scores.append(row)
    assignments = _maximum_weight_matching(scores, 0.78)
    used_old, used_new, result = set(), set(), []
    for old_index, new_index in assignments:
        result.append({
            "source_indices": [old_index],
            "target_indices": [new_index],
            "relation": "PARAPHRASE",
        })
        used_old.add(old_index)
        used_new.add(new_index)
    result.extend(
        {"source_indices": [index], "target_indices": [], "relation": "WITHDRAWAL"}
        for index in range(len(previous)) if index not in used_old
    )
    result.extend(
        {"source_indices": [], "target_indices": [index], "relation": "NEW"}
        for index in range(len(current)) if index not in used_new
    )
    return result


def _hybrid_baseline(previous: list[str], current: list[str]) -> list[dict]:
    """Exact identity first, then the established V2 conservative matcher."""
    remaining_old = list(range(len(previous)))
    remaining_new = list(range(len(current)))
    result = []
    for old_index in list(remaining_old):
        match = next(
            (new_index for new_index in remaining_new
             if normalize(previous[old_index]) == normalize(current[new_index])),
            None,
        )
        if match is not None:
            result.append({
                "source_indices": [old_index],
                "target_indices": [match],
                "relation": "UNCHANGED",
            })
            remaining_old.remove(old_index)
            remaining_new.remove(match)
    reduced = _v2_lineage_baseline(
        [previous[index] for index in remaining_old],
        [current[index] for index in remaining_new],
    )
    for item in reduced:
        result.append({
            "source_indices": [remaining_old[index] for index in item["source_indices"]],
            "target_indices": [remaining_new[index] for index in item["target_indices"]],
            "relation": item["relation"],
        })
    return result


def _llm_judge_baseline(previous: list[str], current: list[str], threshold: float = 0.50) -> list[dict]:
    scores_matrix: list[list[float]] = []
    relation_matrix: list[list[str]] = []
    for old in previous:
        scores, relations = [], []
        for new in current:
            judged = judge_claim_transition(old, new)
            scores.append(judged["confidence"])
            relations.append(judged["relation"])
        scores_matrix.append(scores)
        relation_matrix.append(relations)
    assignments = _maximum_weight_matching(scores_matrix, threshold)
    used_old, used_new, result = set(), set(), []
    for old_index, new_index in assignments:
        result.append({
            "source_indices": [old_index],
            "target_indices": [new_index],
            "relation": relation_matrix[old_index][new_index],
        })
        used_old.add(old_index)
        used_new.add(new_index)
    result.extend(
        {"source_indices": [index], "target_indices": [], "relation": "WITHDRAWAL"}
        for index in range(len(previous)) if index not in used_old
    )
    result.extend(
        {"source_indices": [], "target_indices": [index], "relation": "NEW"}
        for index in range(len(current)) if index not in used_new
    )
    return result


def _scores(examples: list[dict], predictions: list[list[dict]]) -> dict:
    labels = sorted({edge["relation"] for example in examples for edge in example["gold"]} |
                    {edge["relation"] for items in predictions for edge in items})
    counts = {label: {"tp": 0, "fp": 0, "fn": 0} for label in labels}
    exact_examples = 0
    for example, predicted in zip(examples, predictions):
        gold_set = {_edge(item) for item in example["gold"]}
        predicted_set = {_edge(item) for item in predicted}
        if gold_set == predicted_set:
            exact_examples += 1
        for label in labels:
            gold_label = {edge for edge in gold_set if edge[2] == label}
            pred_label = {edge for edge in predicted_set if edge[2] == label}
            counts[label]["tp"] += len(gold_label & pred_label)
            counts[label]["fp"] += len(pred_label - gold_label)
            counts[label]["fn"] += len(gold_label - pred_label)
    f1s = []
    for label, values in counts.items():
        tp, fp, fn = values["tp"], values["fp"], values["fn"]
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        values.update({"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4)})
        # Include predicted-only relation labels in macro-F1. Excluding them
        # would let a method emit unsupported relation types without penalty.
        if tp + fn or tp + fp:
            f1s.append(f1)
    total_tp = sum(value["tp"] for value in counts.values())
    total_fp = sum(value["fp"] for value in counts.values())
    total_fn = sum(value["fn"] for value in counts.values())
    precision = total_tp / (total_tp + total_fp) if total_tp + total_fp else 0.0
    recall = total_tp / (total_tp + total_fn) if total_tp + total_fn else 0.0
    gold_paraphrases = {
        (example["id"], edge[0][0], edge[1][0])
        for example in examples for edge in map(_edge, example["gold"])
        if edge[2] == "PARAPHRASE" and len(edge[0]) == 1 and len(edge[1]) == 1
    }
    predicted_paraphrases = {
        (example["id"], edge[0][0], edge[1][0])
        for example, items in zip(examples, predictions) for edge in map(_edge, items)
        if edge[2] == "PARAPHRASE" and len(edge[0]) == 1 and len(edge[1]) == 1
    }
    false_paraphrase_rate = (
        len(predicted_paraphrases - gold_paraphrases) / len(predicted_paraphrases)
        if predicted_paraphrases else 0.0
    )
    qualifier_relations = {
        "FACTUAL_MODIFICATION", "QUALIFICATION",
        "POLARITY_OR_MODALITY_CHANGE", "CONTRADICTION", "SUPERSESSION",
    }
    qualifier_gold = sum(
        1 for example in examples for edge in map(_edge, example["gold"])
        if edge[2] in qualifier_relations
    )
    qualifier_correct = sum(
        1 for example, items in zip(examples, predictions)
        for edge in map(_edge, items)
        if edge[2] in qualifier_relations and edge in {_edge(gold) for gold in example["gold"]}
    )
    split_gold = sum(1 for example in examples for edge in example["gold"] if edge["relation"] == "SPLIT")
    split_correct = sum(1 for example, items in zip(examples, predictions)
                        for edge in items if edge["relation"] == "SPLIT"
                        and _edge(edge) in {_edge(gold) for gold in example["gold"]})
    merge_gold = sum(1 for example in examples for edge in example["gold"] if edge["relation"] == "MERGE")
    merge_correct = sum(1 for example, items in zip(examples, predictions)
                        for edge in items if edge["relation"] == "MERGE"
                        and _edge(edge) in {_edge(gold) for gold in example["gold"]})
    return {
        "example_exact_match": round(exact_examples / len(examples), 4) if examples else 0.0,
        "micro_precision": round(precision, 4),
        "micro_recall": round(recall, 4),
        "micro_f1": round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0,
        "macro_f1": round(sum(f1s) / len(f1s), 4) if f1s else 0.0,
        "false_paraphrase_rate": round(false_paraphrase_rate, 4),
        "qualifier_sensitive_recall": round(qualifier_correct / qualifier_gold, 4) if qualifier_gold else 0.0,
        "split_recall": round(split_correct / split_gold, 4) if split_gold else 0.0,
        "merge_recall": round(merge_correct / merge_gold, 4) if merge_gold else 0.0,
        "per_relation": counts,
    }


def generate_maintenance_examples() -> list[dict]:
    """Small controlled answer-maintenance fixture; not a natural-language test set."""
    services = ["portal", "registry", "dashboard", "gateway", "catalog"]
    cities = ["Chennai", "Pune", "Delhi", "Kochi", "Hyderabad"]
    rows = []
    for index, service in enumerate(services):
        old_limit = 10 + index * 5
        new_limit = old_limit + 8
        old = [
            f"The {service} supports {old_limit} users.",
            f"The {service} is available in {cities[index]}.",
            f"Support for the {service} operates 24 hours a day.",
            f"The {service} uses TLS 1.2.",
        ]
        current = [
            f"The {service} supports {new_limit} users.",
            old[1],
            old[2],
            f"The {service} uses TLS 1.3.",
        ]
        rows.append({
            "id": f"maintenance-{index + 1:02d}",
            "previous_answer": old,
            "current_source_claims": current,
            "gold_answer": current,
            "unaffected_indices": [1, 2],
            "changed_targets": [current[0], current[3]],
            "provenance": "synthetic_controlled_source_evolution",
        })
    return rows


def _selective_fuzzy_maintenance(previous: list[str], current: list[str]) -> tuple[list[str], int]:
    remaining = set(range(len(current)))
    output = []
    processed = 0
    for old in previous:
        exact = next((index for index in sorted(remaining)
                      if normalize(old) == normalize(current[index])), None)
        if exact is not None:
            output.append(old)
            remaining.remove(exact)
            continue
        candidates = []
        for index in remaining:
            lexical = len(tokens(old) & tokens(current[index])) / max(
                1, len(tokens(old) | tokens(current[index]))
            )
            sequence = SequenceMatcher(None, normalize(old), normalize(current[index])).ratio()
            candidates.append((0.65 * lexical + 0.35 * sequence, index))
        if candidates:
            score, best = max(candidates, key=lambda item: (item[0], -item[1]))
            if score >= 0.45:
                output.append(current[best])
                remaining.remove(best)
                processed += 1
                continue
        processed += 1
    output.extend(current[index] for index in sorted(remaining))
    processed += len(remaining)
    return output, processed


def _axiom_selective_maintenance(previous: list[str], current: list[str]) -> tuple[list[str], int]:
    transitions = reconcile_claims(previous, current)["transitions"]
    by_target: dict[int, str] = {}
    processed = 0
    for item in transitions:
        sources = item["source_indices"]
        targets = item["target_indices"]
        relation = item["relation"]
        if relation in {"UNCHANGED", "PARAPHRASE"} and len(sources) == 1 and len(targets) == 1:
            by_target[targets[0]] = previous[sources[0]]
        elif relation == "INCONCLUSIVE" and sources and targets:
            by_target[targets[0]] = previous[sources[0]]
            processed += 1
            for target in targets[1:]:
                by_target[target] = current[target]
        else:
            for target in targets:
                by_target[target] = current[target]
            if relation not in {"WITHDRAWAL"}:
                processed += max(1, len(targets))
            else:
                processed += 1
    output = [by_target.get(index, current[index]) for index in range(len(current))]
    return output, processed


def _maintenance_metrics(rows: list[dict]) -> dict:
    methods = {
        "full_regeneration_proxy": [],
        "claim_level_selective_fuzzy": [],
        "axiom_v4_selective": [],
    }
    for row in rows:
        previous = row["previous_answer"]
        current = row["current_source_claims"]
        methods["full_regeneration_proxy"].append((list(current), len(current)))
        methods["claim_level_selective_fuzzy"].append(
            _selective_fuzzy_maintenance(previous, current)
        )
        methods["axiom_v4_selective"].append(
            _axiom_selective_maintenance(previous, current)
        )

    results = {}
    for name, predictions in methods.items():
        exact = unaffected = changed = unsupported = predicted_total = processed = 0
        unaffected_total = changed_total = 0
        for row, (answer, work) in zip(rows, predictions):
            normalize_list = lambda values: [normalize(value) for value in values]
            predicted_norm = normalize_list(answer)
            gold_norm = normalize_list(row["gold_answer"])
            if predicted_norm == gold_norm:
                exact += 1
            for index in row["unaffected_indices"]:
                unaffected_total += 1
                if normalize(row["previous_answer"][index]) in predicted_norm:
                    unaffected += 1
            for target in row["changed_targets"]:
                changed_total += 1
                if normalize(target) in predicted_norm:
                    changed += 1
            unsupported += sum(1 for value in predicted_norm if value not in set(gold_norm))
            predicted_total += len(predicted_norm)
            processed += work
        results[name] = {
            "exact_answer_match": round(exact / len(rows), 4) if rows else 0.0,
            "unaffected_content_preservation": round(unaffected / unaffected_total, 4) if unaffected_total else 0.0,
            "changed_claim_repair_accuracy": round(changed / changed_total, 4) if changed_total else 0.0,
            "unsupported_introduction_rate": round(unsupported / predicted_total, 4) if predicted_total else 0.0,
            "claims_processed_proxy": processed,
        }
    debug_examples = []
    for row in rows:
        predicted, _ = _axiom_selective_maintenance(
            row["previous_answer"], row["current_source_claims"]
        )
        transitions = reconcile_claims(
            row["previous_answer"], row["current_source_claims"]
        )["transitions"]
        debug_examples.append({
            "id": row["id"],
            "previous_answer": row["previous_answer"],
            "current_source_claims": row["current_source_claims"],
            "transitions": transitions,
            "axiom_v4_answer": predicted,
            "gold_answer": row["gold_answer"],
        })
    return {
        "status": "synthetic_source_evolution_proxy_not_full_rag_generation",
        "examples": len(rows),
        "methods": results,
        "debug_examples": debug_examples,
        "interpretation": (
            "Full regeneration is represented by a source-only oracle proxy. "
            "The selective baseline is greedy lexical matching without persistent lineage. "
            "These results are development diagnostics, not a substitute for a live RAG benchmark."
        ),
    }


def _retirement_evidence_for_row(row: dict) -> dict[str, str] | None:
    """Return explicit per-claim retirement evidence without consulting gold labels."""
    supplied = row.get("retirement_evidence")
    if supplied is not None:
        return supplied
    context = row.get("retirement_context")
    if context is None:
        return None
    if not isinstance(context, dict):
        raise ValueError("retirement_context must be an object")
    indices = context.get("source_indices")
    evidence = context.get("evidence")
    if not isinstance(indices, list) or not indices or not isinstance(evidence, str) or not evidence.strip():
        raise ValueError("retirement_context requires source_indices and non-empty evidence")
    return {str(index): evidence for index in indices}


def evaluate_examples(
    examples: Iterable[dict], *, threshold: float = 0.48, include_llm_judge: bool = False
) -> dict:
    rows = list(examples)
    if not rows:
        raise ValueError("benchmark contains no examples")

    predictions: dict[str, list[list[dict]]] = {
        "exact_normalized": [_exact_baseline(row["previous"], row["current"]) for row in rows],
        "fuzzy_greedy": [_fuzzy_baseline(row["previous"], row["current"]) for row in rows],
        "existing_v2_lineage": [_v2_lineage_baseline(row["previous"], row["current"]) for row in rows],
        "hybrid_exact_v2": [_hybrid_baseline(row["previous"], row["current"]) for row in rows],
        "axiom_v4": [
            reconcile_claims(
                row["previous"], row["current"], threshold=threshold,
                retirement_evidence=_retirement_evidence_for_row(row),
            )["transitions"]
            for row in rows
        ],
    }
    optional_baseline_status: dict[str, str] = {}
    optional_baseline_details: dict[str, dict] = {}

    nli_validator = NLIValidator()
    if nli_validator.available:
        try:
            predictions["nli_semantic"] = [
                _nli_baseline(row["previous"], row["current"], nli_validator)
                for row in rows
            ]
            optional_baseline_status["nli_semantic"] = (
                "evaluated_calibrated" if nli_validator.is_calibrated else "evaluated_uncalibrated"
            )
            optional_baseline_details["nli_semantic"] = {
                "model": nli_validator.model_name,
                "calibrated": bool(nli_validator.is_calibrated),
            }
        except (ImportError, RuntimeError, OSError) as exc:
            optional_baseline_status["nli_semantic"] = f"unavailable: {exc}"
    else:
        optional_baseline_status["nli_semantic"] = "not_configured: set AXIOM_NLI_MODEL"

    if include_llm_judge:
        if llm_configured():
            try:
                predictions["llm_as_judge"] = [
                    _llm_judge_baseline(row["previous"], row["current"]) for row in rows
                ]
                optional_baseline_status["llm_as_judge"] = "evaluated"
            except GenerationError as exc:
                optional_baseline_status["llm_as_judge"] = f"unavailable: {exc}"
        else:
            optional_baseline_status["llm_as_judge"] = "not_configured: set AXIOM_LLM_BASE_URL and AXIOM_LLM_MODEL"
    else:
        optional_baseline_status["llm_as_judge"] = "disabled: pass include_llm_judge=True to opt in"

    embedding_model_name = os.getenv("AXIOM_EMBEDDING_MODEL")
    if embedding_model_name:
        try:
            from sentence_transformers import SentenceTransformer

            unique_texts = sorted({
                text for row in rows for text in row["previous"] + row["current"]
            })
            model = SentenceTransformer(embedding_model_name)
            encoded = model.encode(
                unique_texts, convert_to_numpy=True, normalize_embeddings=True,
                show_progress_bar=False,
            )
            vectors = {text: encoded[index] for index, text in enumerate(unique_texts)}
            predictions["embedding_similarity"] = [
                _embedding_baseline(row["previous"], row["current"], vectors)
                for row in rows
            ]
            optional_baseline_status["embedding_similarity"] = "evaluated"
            optional_baseline_details["embedding_similarity"] = {
                "model": embedding_model_name,
                "normalized_embeddings": True,
                "cosine_threshold": 0.78,
            }
        except (ImportError, RuntimeError, OSError) as exc:
            optional_baseline_status["embedding_similarity"] = f"unavailable: {exc}"
    else:
        optional_baseline_status["embedding_similarity"] = "not_configured: set AXIOM_EMBEDDING_MODEL"

    methods = {name: _scores(rows, values) for name, values in predictions.items()}
    provenance_values = {row.get("provenance") for row in rows}
    natural_language_provenance = {"researcher_authored", "public_source_derived"}
    is_natural_language = bool(provenance_values) and provenance_values.issubset(natural_language_provenance)
    split_names = {row.get("split") for row in rows}
    if is_natural_language:
        if split_names == {"development"}:
            benchmark_name = "AXIOM V4 natural-language development corpus"
            benchmark_status = "natural_language_development_only_not_sealed_test_or_independent_gold"
            split_design = (
                "researcher-authored and public-source-derived natural-language episodes; "
                "development-only with no calibration or sealed test partition"
            )
            pooled_metrics_scope = "development_diagnostic_only_not_held_out_test_result"
        elif split_names == {"test"}:
            benchmark_name = "AXIOM V4 natural-language source-disjoint test seed"
            benchmark_status = "source_disjoint_test_seed_provisional_labels_not_independent_gold"
            split_design = (
                "public-source-derived natural-language episodes assigned to a source-disjoint "
                "test partition; labels remain provisional and require independent review"
            )
            pooled_metrics_scope = "test_seed_metrics_diagnostic_only_provisional_labels"
        else:
            benchmark_name = "AXIOM V4 natural-language multi-split evaluation corpus"
            benchmark_status = "mixed_split_natural_language_evaluation_requires_partition_specific_interpretation"
            split_design = (
                "researcher-authored and public-source-derived natural-language episodes; "
                "metrics are reported by declared split and require source-group leakage review"
            )
            pooled_metrics_scope = "pooled_metrics_diagnostic_only"
    else:
        benchmark_name = "AXIOM V4 controlled synthetic benchmark"
        benchmark_status = "development_fixture_not_natural_language_generalization_evidence"
        split_design = (
            "service-entity-stratified; template families are shared across splits, "
            "so split metrics are diagnostic and are not a leakage-resistant held-out test"
        )
        pooled_metrics_scope = "diagnostic_only_not_a_held_out_test_result"
    split_metrics = {}
    for split_name in ("development", "calibration", "test"):
        selected = [
            (row, index) for index, row in enumerate(rows)
            if row.get("split") == split_name
        ]
        split_rows = [row for row, _ in selected]
        if not split_rows:
            split_metrics[split_name] = {"examples": 0, "methods": {}}
            continue
        split_metrics[split_name] = {
            "examples": len(split_rows),
            "methods": {
                name: _scores(split_rows, [values[index] for _, index in selected])
                for name, values in predictions.items()
            },
        }
    return {
        "benchmark": benchmark_name,
        "benchmark_status": benchmark_status,
        "dataset_provenance": sorted(str(value) for value in provenance_values),
        "annotation_status_counts": {
            status: sum(1 for row in rows if row.get("annotation_status") == status)
            for status in sorted({row.get("annotation_status", "unspecified") for row in rows})
        },
        "source_group_counts": {
            group: sum(1 for row in rows if row.get("source_group") == group)
            for group in sorted({row.get("source_group", "unspecified") for row in rows})
        },
        "split_design": split_design,
        "examples": len(rows),
        "split_counts": {
            name: sum(1 for row in rows if row.get("split") == name)
            for name in ("development", "calibration", "test")
        },
        "pooled_metrics_scope": pooled_metrics_scope,
        "methods": methods,
        "split_metrics": split_metrics,
        "example_diagnostics": [
            {
                "id": row.get("id", f"example-{index}"),
                "split": row.get("split"),
                "previous": row["previous"],
                "current": row["current"],
                "gold": row["gold"],
                "predictions": {
                    name: values[index] for name, values in predictions.items()
                },
                "axiom_v4_exact_graph_match": {
                    _edge(item) for item in predictions["axiom_v4"][index]
                } == {_edge(item) for item in row["gold"]},
            }
            for index, row in enumerate(rows)
        ],
        "optional_baseline_status": optional_baseline_status,
        "optional_baseline_details": optional_baseline_details,
        "answer_maintenance_proxy": _maintenance_metrics(generate_maintenance_examples()),
        "not_evaluated_on_claim_pair_fixture": {
            "full_answer_regeneration": "source-only oracle proxy is included separately; actual LLM regeneration is not evaluated",
            "claim_level_selective_repair": "synthetic selective baseline is included separately; production repair workflow requires independent end-to-end evaluation",
        },
    }

def evaluate_file(
    path: str | Path, *, threshold: float = 0.48, include_llm_judge: bool = False
) -> dict:
    source = Path(path)
    rows = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines() if line.strip()]
    return evaluate_examples(rows, threshold=threshold, include_llm_judge=include_llm_judge)
