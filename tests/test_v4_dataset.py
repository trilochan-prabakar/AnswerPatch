import json

import pytest

from axiom.v4_dataset import (
    V4DatasetValidationError,
    build_manifest,
    load_jsonl,
    validate_examples,
)


def _episode(
    episode_id="e-001",
    *,
    split="development",
    source_group="source-a",
    scenario_family="family-a",
    relation="PARAPHRASE",
    source_indices=None,
    target_indices=None,
):
    if source_indices is None:
        source_indices = [0]
    if target_indices is None:
        target_indices = [0]
    return {
        "id": episode_id,
        "split": split,
        "provenance": "researcher_authored",
        "source_group": source_group,
        "scenario_family": scenario_family,
        "annotation_status": "researcher_labelled",
        "previous": ["The service retains records for 30 days."],
        "current": ["Records are retained by the service for 30 days."],
        "gold": [{
            "source_indices": source_indices,
            "target_indices": target_indices,
            "relation": relation,
            "rationale": "The asserted retention period and scope are unchanged.",
        }],
    }


def test_dataset_validator_accepts_provisional_ai_assisted_annotation_status():
    row = _episode()
    row["annotation_status"] = "ai_assisted_provisional"
    row["annotation_method"] = "same_model_two_pass_consistency_check"

    result = validate_examples([row])

    assert result["annotation_status_counts"] == {"ai_assisted_provisional": 1}
    assert result["independent_annotation_verified"] is False


def test_dataset_validator_accepts_valid_disjoint_episodes():
    development = _episode(
        "dev-1", source_group="source-dev", scenario_family="family-dev"
    )
    calibration = _episode(
        "cal-1",
        split="calibration",
        source_group="source-cal",
        scenario_family="family-cal",
    )
    calibration["previous"] = ["The API accepts requests for 30 seconds."]
    calibration["current"] = ["Requests are accepted by the API for 30 seconds."]
    test = _episode(
        "test-1",
        split="test",
        source_group="source-test",
        scenario_family="family-test",
        relation="FACTUAL_MODIFICATION",
    )
    test["previous"] = ["The cache stores entries for 10 minutes."]
    test["current"] = ["The cache stores entries for 20 minutes."]
    rows = [development, calibration, test]

    result = validate_examples(rows)

    assert result["episodes"] == 3
    assert result["split_counts"] == {"calibration": 1, "development": 1, "test": 1}
    assert result["semantic_correctness_verified"] is False
    assert result["independent_annotation_verified"] is False


@pytest.mark.parametrize(
    ("relation", "source", "target"),
    [
        ("NEW", [], [0]),
        ("WITHDRAWAL", [0], []),
        ("SPLIT", [0], [0, 1]),
        ("MERGE", [0, 1], [0]),
    ],
)
def test_dataset_validator_accepts_structural_endpoint_shapes(relation, source, target):
    row = _episode(relation, relation=relation, source_indices=source, target_indices=target)
    if relation == "NEW":
        row["previous"] = []
    if relation == "WITHDRAWAL":
        row["current"] = []
    if relation == "SPLIT":
        row["current"].append("The service also retains audit records.")
    if relation == "MERGE":
        row["previous"].append("The service retains audit records.")
    if relation == "WITHDRAWAL":
        row["retirement_context"] = {
            "provenance": "researcher_authored_episode_context",
            "source_indices": [0],
            "evidence": "The current specification explicitly removes the prior feature.",
        }

    assert validate_examples([row])["relation_edge_counts"] == {relation: 1}


def test_dataset_validator_rejects_retirement_context_with_invalid_source_indices():
    row = _episode(relation="WITHDRAWAL", source_indices=[0], target_indices=[])
    row["retirement_context"] = {
        "provenance": "researcher_authored_episode_context",
        "source_indices": [1],
        "evidence": "The current specification explicitly removes the prior feature.",
    }
    with pytest.raises(V4DatasetValidationError, match="out-of-range index"):
        validate_examples([row])


def test_dataset_validator_requires_exact_retirement_context_coverage():
    row = _episode(relation="WITHDRAWAL", source_indices=[0], target_indices=[])
    row["retirement_context"] = {
        "provenance": "researcher_authored_episode_context",
        "source_indices": [0, 1],
        "evidence": "The current specification explicitly removes the prior feature.",
    }
    row["previous"].append("The service stores audit logs.")
    row["current"].append("The service stores audit logs.")
    row["gold"].append({
        "source_indices": [1],
        "target_indices": [1],
        "relation": "PARAPHRASE",
        "rationale": "The second claim remains present.",
    })
    with pytest.raises(V4DatasetValidationError, match="source_indices must exactly match WITHDRAWAL sources"):
        validate_examples([row])


def test_dataset_validator_rejects_withdrawal_without_explicit_retirement_context():
    row = _episode(relation="WITHDRAWAL", source_indices=[0], target_indices=[])
    with pytest.raises(V4DatasetValidationError, match="requires explicit retirement_context"):
        validate_examples([row])


def test_dataset_validator_rejects_endpoint_reuse_across_transitions():
    row = _episode()
    row["previous"].append("The service stores audit logs.")
    row["current"].append("The service stores audit logs.")
    row["gold"].append({
        "source_indices": [0],
        "target_indices": [1],
        "relation": "PARAPHRASE",
        "rationale": "A second edge incorrectly reuses the first source endpoint.",
    })
    with pytest.raises(V4DatasetValidationError, match="source endpoint is assigned to more than one transition"):
        validate_examples([row])

    target_reuse = _episode()
    target_reuse["previous"].append("The service stores audit logs.")
    target_reuse["current"].append("The service stores audit logs.")
    target_reuse["gold"].append({
        "source_indices": [1],
        "target_indices": [0],
        "relation": "PARAPHRASE",
        "rationale": "A second edge incorrectly reuses the first target endpoint.",
    })
    with pytest.raises(V4DatasetValidationError, match="target endpoint is assigned to more than one transition"):
        validate_examples([target_reuse])


def test_dataset_validator_rejects_uncovered_claim_endpoints():
    row = _episode()
    row["previous"].append("The service stores audit logs.")
    with pytest.raises(V4DatasetValidationError, match="cover every previous claim exactly once"):
        validate_examples([row])


def test_dataset_validator_rejects_out_of_range_endpoints():
    row = _episode(target_indices=[2])

    with pytest.raises(V4DatasetValidationError, match="target index out of range"):
        validate_examples([row])


def test_dataset_validator_rejects_invalid_split_leakage():
    rows = [
        _episode("dev", source_group="same-source", scenario_family="dev-family"),
        _episode(
            "test",
            split="test",
            source_group="same-source",
            scenario_family="test-family",
        ),
    ]

    with pytest.raises(V4DatasetValidationError, match="source_group appears in multiple"):
        validate_examples(rows)


def test_dataset_validator_rejects_same_source_url_across_distinct_source_groups():
    first = _episode("dev", source_group="doc-v1", scenario_family="dev-family")
    first["provenance"] = "public_source_derived"
    first["source"] = {
        "publisher": "Example Publisher",
        "title": "Version History",
        "url": "https://example.org/history/",
        "locator": "Version 1",
    }
    second = _episode(
        "test", split="test", source_group="doc-v2", scenario_family="test-family"
    )
    second["provenance"] = "public_source_derived"
    second["source"] = {
        "publisher": "Example Publisher",
        "title": "Version History",
        "url": "https://EXAMPLE.org/history",
        "locator": "Version 2",
    }

    with pytest.raises(V4DatasetValidationError, match="source_url appears in multiple"):
        validate_examples([first, second])


def test_dataset_validator_rejects_normalized_claim_text_across_splits():
    first = _episode("dev", source_group="source-dev", scenario_family="dev-family")
    second = _episode(
        "test", split="test", source_group="source-test", scenario_family="test-family"
    )
    second["previous"] = ["  THE SERVICE   RETAINS RECORDS FOR 30 DAYS. "]

    with pytest.raises(V4DatasetValidationError, match="normalized claim text"):
        validate_examples([first, second])


def test_dataset_validator_rejects_unknown_label_and_duplicate_ids():
    invalid = _episode(relation="MADE_UP")
    with pytest.raises(V4DatasetValidationError, match="unsupported relation"):
        validate_examples([invalid])

    duplicate = _episode()
    with pytest.raises(V4DatasetValidationError, match="duplicate episode id"):
        validate_examples([duplicate, duplicate.copy()])


def test_dataset_manifest_is_content_addressed_and_loads_jsonl(tmp_path):
    path = tmp_path / "pilot.jsonl"
    development = _episode(
        "dev", source_group="source-dev", scenario_family="family-dev"
    )
    test = _episode(
        "test",
        split="test",
        source_group="source-test",
        scenario_family="family-test",
    )
    test["previous"] = ["The cache stores entries for 10 minutes."]
    test["current"] = ["The cache stores entries for 10 minutes."]
    rows = [development, test]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    assert len(load_jsonl(path)) == 2
    manifest = build_manifest(path)
    assert manifest["dataset_file"] == "pilot.jsonl"
    assert len(manifest["sha256"]) == 64
    assert manifest["episodes"] == 2
    assert manifest["split_disjointness_checked"] is True



def test_dataset_manifest_reports_source_and_claim_diversity_by_split(tmp_path):
    path = tmp_path / "audit.jsonl"
    development = _episode(
        "dev", source_group="source-dev", scenario_family="family-dev"
    )
    development["provenance"] = "public_source_derived"
    development["source"] = {
        "publisher": "Example Publisher",
        "title": "Development document",
        "url": "https://example.org/dev",
        "locator": "Section 1",
    }
    test = _episode(
        "test",
        split="test",
        source_group="source-test",
        scenario_family="family-test",
    )
    test["previous"] = ["The cache stores entries for 10 minutes."]
    test["current"] = ["The cache stores entries for 10 minutes."]
    test["provenance"] = "public_source_derived"
    test["source"] = {
        "publisher": "Example Publisher",
        "title": "Test document",
        "url": "https://example.org/test",
        "locator": "Section 2",
    }
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in [development, test]),
        encoding="utf-8",
    )

    manifest = build_manifest(path)

    assert manifest["source_group_counts_by_split"] == {
        "calibration": 0, "development": 1, "test": 1
    }
    assert manifest["source_url_counts_by_split"] == {
        "calibration": 0, "development": 1, "test": 1
    }
    assert manifest["unique_source_groups"] == 2
    assert manifest["unique_source_urls"] == 2
    assert manifest["unique_claim_counts_by_split"] == {
        "calibration": 0, "development": 2, "test": 1
    }



def test_openssl_source_disjoint_test_seed_is_separate_from_development_corpus():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    dataset_paths = [
        "data/v4_researcher_pilot.jsonl",
        "data/v4_public_source_seed.jsonl",
        "data/v4_kubernetes_source_seed.jsonl",
        "data/v4_python_source_seed.jsonl",
        "data/v4_terraform_provider_seed.jsonl",
        "data/v4_openssl_source_disjoint_test.jsonl",
    ]
    rows = [row for relative in dataset_paths for row in load_jsonl(root / relative)]
    summary = validate_examples(rows)

    assert summary["split_counts"]["test"] == 6
    openssl_rows = [row for row in rows if row["id"].startswith("openssl30-")]
    assert len(openssl_rows) == 6
    assert all(row["split"] == "test" for row in openssl_rows)
    assert all(row["annotation_status"] == "ai_assisted_provisional" for row in openssl_rows)
    assert {row["source_group"] for row in openssl_rows} == {
        "openssl-3.0-migration-documentation"
    }
    assert summary["split_disjointness_checked"] is True


def test_ietf_http_caching_source_disjoint_seed_is_separate_from_development_and_openssl():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    dataset_paths = [
        "data/v4_researcher_pilot.jsonl",
        "data/v4_public_source_seed.jsonl",
        "data/v4_kubernetes_source_seed.jsonl",
        "data/v4_python_source_seed.jsonl",
        "data/v4_terraform_provider_seed.jsonl",
        "data/v4_openssl_source_disjoint_test.jsonl",
        "data/v4_ietf_http_caching_source_disjoint_test.jsonl",
    ]
    rows = [row for relative in dataset_paths for row in load_jsonl(root / relative)]
    summary = validate_examples(rows)

    ietf_rows = [row for row in rows if row["id"].startswith("rfc9111-")]
    assert len(ietf_rows) == 5
    assert all(row["split"] == "test" for row in ietf_rows)
    assert all(row["annotation_status"] == "ai_assisted_provisional" for row in ietf_rows)
    assert {row["source_group"] for row in ietf_rows} == {
        "ietf-http-caching-rfc7234-to-rfc9111"
    }
    assert summary["split_counts"]["development"] == 49
    assert summary["split_counts"]["test"] == 11
    assert summary["split_disjointness_checked"] is True

def test_dataset_loader_reports_malformed_json_line(tmp_path):
    path = tmp_path / "broken.jsonl"
    path.write_text('{"id":"ok"}\n{broken}\n', encoding="utf-8")

    with pytest.raises(V4DatasetValidationError, match="line 2: invalid JSON"):
        load_jsonl(path)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("split", []),
        ("provenance", {}),
        ("annotation_status", []),
    ],
)
def test_dataset_validator_rejects_non_string_enum_values(field, value):
    row = _episode()
    row[field] = value

    with pytest.raises(V4DatasetValidationError, match="unsupported"):
        validate_examples([row])


def test_dataset_validator_rejects_non_string_relation_without_type_error():
    row = _episode()
    row["gold"][0]["relation"] = []

    with pytest.raises(V4DatasetValidationError, match="unsupported relation"):
        validate_examples([row])



def test_public_source_derived_episode_requires_traceable_source_metadata():
    row = _episode()
    row["provenance"] = "public_source_derived"

    with pytest.raises(V4DatasetValidationError, match="require source metadata"):
        validate_examples([row])


def test_public_source_metadata_requires_all_traceability_fields():
    row = _episode()
    row["provenance"] = "public_source_derived"
    row["source"] = {
        "publisher": "Example Publisher",
        "title": "Example Version History",
        "url": "https://example.org/history",
    }

    with pytest.raises(V4DatasetValidationError, match="source.locator"):
        validate_examples([row])


def test_public_source_metadata_rejects_non_https_or_malformed_urls():
    row = _episode()
    row["provenance"] = "public_source_derived"
    row["source"] = {
        "publisher": "Example Publisher",
        "title": "Example Version History",
        "url": "http://example.org/history",
        "locator": "Version 2 migration section",
    }

    with pytest.raises(V4DatasetValidationError, match="absolute HTTPS URL"):
        validate_examples([row])


def test_public_source_metadata_accepts_traceable_https_reference():
    row = _episode()
    row["provenance"] = "public_source_derived"
    row["source"] = {
        "publisher": "Example Publisher",
        "title": "Example Version History",
        "url": "https://example.org/history",
        "locator": "Version 2 migration section",
    }

    assert validate_examples([row])["provenance_counts"] == {"public_source_derived": 1}
