from __future__ import annotations

import json

from scripts import run_v4_answer_maintenance_experiment as experiment


def test_selective_claims_preserves_unchanged_and_updates_changed():
    previous = ["The gateway supports 10 users.", "The gateway uses TLS 1.2."]
    current = ["The gateway supports 20 users.", "The gateway uses TLS 1.2."]

    output, transitions = experiment.selective_claims(previous, current, threshold=0.48)

    assert output == current
    assert {item["relation"] for item in transitions} >= {"FACTUAL_MODIFICATION", "UNCHANGED"}


def test_run_records_provider_outputs_and_generation_call_comparison(monkeypatch):
    monkeypatch.setattr(experiment, "configured", lambda: True)
    monkeypatch.setattr(experiment.os, "environ", {
        "AXIOM_LLM_BASE_URL": "https://provider.example/v1",
        "AXIOM_LLM_MODEL": "test-model",
    })
    generated = []

    def fake_generate(question, evidence):
        generated.append(evidence)
        return {
            1: "prior generated answer",
            2: "selectively maintained answer",
            3: "regenerated current answer",
        }[len(generated)]

    def fake_extract(question, answer):
        if answer == "prior generated answer":
            return ["The gateway supports 10 users."]
        return ["The gateway supports 20 users.", "The gateway uses TLS 1.2."]

    monkeypatch.setattr(experiment, "generate_grounded_answer", fake_generate)
    monkeypatch.setattr(experiment, "extract_atomic_claims", fake_extract)

    report = experiment.run([{
        "id": "episode-1",
        "split": "development",
        "provenance": "researcher_authored",
        "annotation_status": "researcher_labelled",
        "previous": ["The gateway supports 10 users."],
        "current": ["The gateway supports 20 users.", "The gateway uses TLS 1.2."],
        "_dataset_file": "test.jsonl",
    }], threshold=0.48, limit=None)

    assert report["episodes_evaluated"] == 1
    assert report["aggregate_metrics"]["full_regeneration_answer_generation_calls"] == 1
    assert report["aggregate_metrics"]["v4_selective_answer_generation_calls"] == 1
    assert report["aggregate_metrics"]["generation_calls_saved_by_selective_path"] == 0
    assert len(generated) == 3
    assert report["episodes"][0]["v4_selective_answer"] == "selectively maintained answer"
    assert report["episodes"][0]["v4_selective_answer_claims"] == [
        "The gateway supports 20 users.", "The gateway uses TLS 1.2."
    ]
    assert report["model"] == "test-model"


def test_run_skips_empty_transition_sides(monkeypatch):
    monkeypatch.setattr(experiment, "configured", lambda: True)
    monkeypatch.setattr(experiment.os, "environ", {
        "AXIOM_LLM_BASE_URL": "https://provider.example/v1",
        "AXIOM_LLM_MODEL": "test-model",
    })
    report = experiment.run([{
        "id": "withdrawal-only",
        "split": "development",
        "provenance": "researcher_authored",
        "annotation_status": "researcher_labelled",
        "previous": ["The export feature exists."],
        "current": [],
        "_dataset_file": "test.jsonl",
    }], threshold=0.48, limit=None)

    assert report["episodes_evaluated"] == 0
    assert report["episodes_skipped"] == [{
        "episode_id": "withdrawal-only",
        "reason": "requires non-empty previous and current claim sets",
    }]
