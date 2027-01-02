from axiom.v4_benchmark import evaluate_examples, generate_synthetic_examples


def test_synthetic_benchmark_has_reproducible_splits_and_gold_edges():
    examples = generate_synthetic_examples()
    assert len(examples) == 85
    assert sum(row["split"] == "development" for row in examples) == 51
    assert sum(row["split"] == "calibration" for row in examples) == 17
    assert sum(row["split"] == "test" for row in examples) == 17
    assert all(row["provenance"] == "synthetic_controlled_transformation" for row in examples)


def test_benchmark_evaluator_reports_fair_baseline_metrics():
    result = evaluate_examples(generate_synthetic_examples())
    assert result["examples"] == 85
    assert "not a leakage-resistant held-out test" in result["split_design"]
    assert result["benchmark_status"] == "development_fixture_not_natural_language_generalization_evidence"
    assert {"exact_normalized", "fuzzy_greedy", "existing_v2_lineage", "hybrid_exact_v2", "axiom_v4"} <= set(result["methods"])
    assert "nli_semantic" in result["optional_baseline_status"]
    assert "embedding_similarity" in result["optional_baseline_status"]
    assert result["optional_baseline_status"]["llm_as_judge"].startswith("disabled:")
    assert result["pooled_metrics_scope"] == "diagnostic_only_not_a_held_out_test_result"
    assert result["split_metrics"]["test"]["examples"] == 17
    maintenance = result["answer_maintenance_proxy"]
    assert maintenance["status"] == "synthetic_source_evolution_proxy_not_full_rag_generation"
    assert set(maintenance["methods"]) == {
        "full_regeneration_proxy", "claim_level_selective_fuzzy", "axiom_v4_selective"
    }
    assert maintenance["methods"]["full_regeneration_proxy"]["exact_answer_match"] == 1.0
    assert maintenance["methods"]["axiom_v4_selective"]["unaffected_content_preservation"] == 1.0
    from axiom.text import normalize
    mismatches = [
        {
            key: row[key] for key in (
                "id", "previous_answer", "current_source_claims", "transitions",
                "axiom_v4_answer", "gold_answer",
            )
        }
        for row in maintenance["debug_examples"]
        if [normalize(item) for item in row["axiom_v4_answer"]]
        != [normalize(item) for item in row["gold_answer"]]
    ]
    assert maintenance["methods"]["axiom_v4_selective"]["exact_answer_match"] == 1.0, mismatches
    assert maintenance["methods"]["axiom_v4_selective"]["changed_claim_repair_accuracy"] == 1.0
    assert maintenance["methods"]["axiom_v4_selective"]["unsupported_introduction_rate"] == 0.0
    assert maintenance["methods"]["axiom_v4_selective"]["claims_processed_proxy"] == 10
    assert {"exact_normalized", "fuzzy_greedy", "existing_v2_lineage", "hybrid_exact_v2", "axiom_v4"} <= set(result["split_metrics"]["test"]["methods"])
    assert len(result["example_diagnostics"]) == 85
    assert all("predictions" in row and "gold" in row for row in result["example_diagnostics"])
    for metrics in result["methods"].values():
        assert 0.0 <= metrics["micro_f1"] <= 1.0
        assert "per_relation" in metrics


def test_researcher_pilot_withdrawal_context_reaches_reconciler():
    from pathlib import Path
    from axiom.v4_dataset import load_jsonl

    path = Path(__file__).parents[1] / "data" / "v4_researcher_pilot.jsonl"
    episode = next(row for row in load_jsonl(path) if row["id"] == "p14")
    report = evaluate_examples([episode])
    assert report["methods"]["axiom_v4"]["per_relation"]["WITHDRAWAL"]["f1"] == 1.0


def test_llm_judge_baseline_is_explicitly_opt_in_and_reported(monkeypatch):
    from axiom import v4_benchmark

    monkeypatch.setenv("AXIOM_LLM_BASE_URL", "https://judge.example.test/v1")
    monkeypatch.setenv("AXIOM_LLM_MODEL", "test-judge")
    monkeypatch.setattr(
        v4_benchmark,
        "judge_claim_transition",
        lambda previous, current: {
            "relation": "PARAPHRASE",
            "confidence": 0.99,
            "rationale": "test stub",
        },
    )

    result = v4_benchmark.evaluate_examples(
        generate_synthetic_examples(), include_llm_judge=True
    )
    assert result["optional_baseline_status"]["llm_as_judge"] == "evaluated"
    assert "llm_as_judge" in result["methods"]


def test_macro_f1_penalizes_predicted_only_relation_labels():
    from axiom.v4_benchmark import _scores

    examples = [{
        "id": "macro-unsupported-label",
        "previous": ["A claim."],
        "current": ["A claim."],
        "gold": [{
            "source_indices": [0],
            "target_indices": [0],
            "relation": "UNCHANGED",
        }],
    }]
    predictions = [[
        {
            "source_indices": [0],
            "target_indices": [0],
            "relation": "UNCHANGED",
        },
        {
            "source_indices": [0],
            "target_indices": [0],
            "relation": "CONTRADICTION",
        },
    ]]

    metrics = _scores(examples, predictions)
    assert metrics["micro_f1"] < 1.0
    assert metrics["macro_f1"] == 0.5
    assert metrics["per_relation"]["CONTRADICTION"]["f1"] == 0.0


def test_openssl_source_disjoint_seed_is_reported_as_provisional_test_evaluation():
    from pathlib import Path
    from axiom.v4_dataset import load_jsonl

    path = Path(__file__).parents[1] / "data" / "v4_openssl_source_disjoint_test.jsonl"
    result = evaluate_examples(load_jsonl(path))

    assert result["benchmark"] == "AXIOM V4 natural-language source-disjoint test seed"
    assert result["benchmark_status"] == (
        "source_disjoint_test_seed_provisional_labels_not_independent_gold"
    )
    assert result["examples"] == 6
    assert result["split_counts"] == {
        "development": 0, "calibration": 0, "test": 6
    }
    assert result["pooled_metrics_scope"] == (
        "test_seed_metrics_diagnostic_only_provisional_labels"
    )
    assert result["annotation_status_counts"] == {"ai_assisted_provisional": 6}
    assert result["split_metrics"]["test"]["examples"] == 6
    assert "axiom_v4" in result["methods"]
    assert len(result["example_diagnostics"]) == 6


def test_ietf_http_caching_source_disjoint_seed_has_provisional_test_reporting():
    from pathlib import Path
    from axiom.v4_dataset import load_jsonl

    path = (
        Path(__file__).parents[1]
        / "data"
        / "v4_ietf_http_caching_source_disjoint_test.jsonl"
    )
    result = evaluate_examples(load_jsonl(path))

    assert result["benchmark"] == "AXIOM V4 natural-language source-disjoint test seed"
    assert result["benchmark_status"] == (
        "source_disjoint_test_seed_provisional_labels_not_independent_gold"
    )
    assert result["examples"] == 5
    assert result["split_counts"] == {
        "development": 0, "calibration": 0, "test": 5
    }
    assert result["annotation_status_counts"] == {"ai_assisted_provisional": 5}
    assert result["split_metrics"]["test"]["examples"] == 5
    assert len(result["example_diagnostics"]) == 5


def test_combined_source_disjoint_test_seeds_are_evaluated_together():
    from pathlib import Path
    from axiom.v4_dataset import load_jsonl, validate_examples

    root = Path(__file__).parents[1] / "data"
    rows = (
        load_jsonl(root / "v4_openssl_source_disjoint_test.jsonl")
        + load_jsonl(root / "v4_ietf_http_caching_source_disjoint_test.jsonl")
    )
    validation = validate_examples(rows)
    result = evaluate_examples(rows)

    assert validation["episodes"] == 11
    assert validation["split_counts"] == {"test": 11}
    assert validation["source_group_counts_by_split"] == {
        "calibration": 0, "development": 0, "test": 2
    }
    assert validation["source_url_counts_by_split"] == {
        "calibration": 0, "development": 0, "test": 2
    }
    assert result["benchmark"] == "AXIOM V4 natural-language source-disjoint test seed"
    assert result["benchmark_status"] == (
        "source_disjoint_test_seed_provisional_labels_not_independent_gold"
    )
    assert result["split_counts"] == {
        "development": 0, "calibration": 0, "test": 11
    }
    assert result["annotation_status_counts"] == {"ai_assisted_provisional": 11}
    assert result["split_metrics"]["test"]["examples"] == 11
    assert len(result["example_diagnostics"]) == 11

def test_natural_language_seed_is_not_reported_as_controlled_synthetic():
    from pathlib import Path
    from axiom.v4_dataset import load_jsonl

    path = Path(__file__).parents[1] / "data" / "v4_terraform_provider_seed.jsonl"
    result = evaluate_examples(load_jsonl(path))
    assert result["benchmark"] == "AXIOM V4 natural-language development corpus"
    assert result["benchmark_status"] == "natural_language_development_only_not_sealed_test_or_independent_gold"
    assert result["dataset_provenance"] == ["public_source_derived"]
    assert result["examples"] == 8
    assert "no calibration or sealed test partition" in result["split_design"]
    assert result["pooled_metrics_scope"] == "development_diagnostic_only_not_held_out_test_result"
