from copy import deepcopy

import pytest

from axiom.v4_annotation import (
    build_annotation_packet,
    compare_annotation_submissions,
    validate_annotation_submission,
)
from axiom.v4_dataset import V4DatasetValidationError


def _episode(episode_id="ep-1"):
    return {
        "id": episode_id,
        "split": "development",
        "provenance": "researcher_authored",
        "source_group": f"source-{episode_id}",
        "scenario_family": f"family-{episode_id}",
        "annotation_status": "researcher_labelled",
        "previous": ["The service supports 20 users."],
        "current": ["The service supports 30 users."],
        "gold": [{
            "source_indices": [0],
            "target_indices": [0],
            "relation": "FACTUAL_MODIFICATION",
            "rationale": "The numeric value changes.",
        }],
    }


def _submission(packet, annotator, relation="FACTUAL_MODIFICATION"):
    rows = deepcopy(packet)
    for row in rows:
        row["annotator_id"] = annotator
        row["gold"] = [{
            "source_indices": [0],
            "target_indices": [0],
            "relation": relation,
            "rationale": "The submitted label is supported by the claim text.",
        }]
    return rows


def test_blind_packet_is_deterministic_and_excludes_gold():
    rows = [_episode("b"), _episode("a")]
    first = build_annotation_packet(rows, annotator_id="annotator-A")
    second = build_annotation_packet(rows, annotator_id="annotator-A")

    assert first == second
    assert [row["episode_id"] for row in first] == ["a", "b"]
    assert all(row["gold"] is None for row in first)
    assert all("rationale" not in row for row in first)
    assert all(len(row["episode_sha256"]) == 64 for row in first)


def test_submission_validation_accepts_valid_single_annotator_packet():
    packet = build_annotation_packet([_episode()], annotator_id="annotator-A")
    submission = _submission(packet, "annotator-A")

    result = validate_annotation_submission(packet, submission)

    assert result["episodes"] == 1
    assert result["annotator_id"] == "annotator-A"
    assert result["semantic_correctness_verified"] is False


def test_submission_rejects_packet_tampering_and_missing_episodes():
    packet = build_annotation_packet([_episode(), _episode("ep-2")], annotator_id="annotator-A")
    submission = _submission(packet, "annotator-A")
    submission[0]["episode_sha256"] = "0" * 64

    with pytest.raises(V4DatasetValidationError, match="packet hash mismatch"):
        validate_annotation_submission(packet, submission)

    with pytest.raises(V4DatasetValidationError, match="coverage mismatch"):
        validate_annotation_submission(packet, submission[:1])


def test_submission_requires_exact_span_for_observed_qualifier():
    packet = build_annotation_packet([_episode()], annotator_id="annotator-A")
    submission = _submission(packet, "annotator-A")
    submission[0]["qualifier_assessments"] = [{
        "side": "current",
        "claim_index": 0,
        "family": "numeric",
        "status": "OBSERVED",
    }]

    with pytest.raises(V4DatasetValidationError, match="requires an exact span"):
        validate_annotation_submission(packet, submission)


def test_submission_validates_qualifier_index_and_status():
    packet = build_annotation_packet([_episode()], annotator_id="annotator-A")
    submission = _submission(packet, "annotator-A")
    submission[0]["qualifier_assessments"] = [{
        "side": "current",
        "claim_index": 0,
        "family": "numeric",
        "status": "OBSERVED",
        "span": "30 users",
        "value": "30",
    }]

    assert validate_annotation_submission(packet, submission)["qualifier_assessments"] == 1


def test_agreement_reports_perfect_agreement_and_kappa():
    packet = build_annotation_packet([_episode("ep-1"), _episode("ep-2")], annotator_id="A")
    first = _submission(packet, "A")
    second = _submission(packet, "B")

    result = compare_annotation_submissions(first, second)

    assert result["exact_graph_agreement"] == 1.0
    # Identical single-category marginals make expected agreement 1.0,
    # so Cohen's kappa is mathematically undefined (0/0).
    assert result["cohens_kappa_nominal_episode_graph"] is None
    assert result["kappa_status"] == "undefined_perfect_marginal_agreement"


def test_agreement_detects_disagreement_and_requires_distinct_annotators():
    packet = build_annotation_packet([_episode("ep-1"), _episode("ep-2")], annotator_id="A")
    first = _submission(packet, "A")
    second = _submission(packet, "B", relation="QUALIFICATION")

    result = compare_annotation_submissions(first, second)
    assert result["exact_graph_agreement"] == 0.0
    assert result["cohens_kappa_nominal_episode_graph"] == 0.0

    with pytest.raises(V4DatasetValidationError, match="two distinct"):
        compare_annotation_submissions(first, first)


def test_annotation_export_cli_writes_blind_packet(tmp_path, monkeypatch, capsys):
    import json
    import sys
    from pathlib import Path
    from axiom import cli

    source = Path(__file__).parents[1] / "data" / "v4_researcher_pilot.jsonl"
    output = tmp_path / "blind-packet.json"
    monkeypatch.setattr(cli, "AXIOM", lambda _db: object())
    monkeypatch.setattr(cli, "AXIOMV2", lambda _db: object())
    monkeypatch.setattr(sys, "argv", [
        "axiom", "v4-annotation-export", "--input", str(source),
        "--annotator-id", "reviewer-1", "--output", str(output),
    ])

    cli.main()

    summary = json.loads(capsys.readouterr().out)
    packet = json.loads(output.read_text(encoding="utf-8"))
    assert summary["episodes"] == 20
    assert summary["gold_labels_included"] is False
    assert all(row["gold"] is None for row in packet)


def test_annotation_validate_cli_checks_submission(tmp_path, monkeypatch, capsys):
    import json
    import sys
    from axiom import cli

    packet = build_annotation_packet([_episode()], annotator_id="reviewer-1")
    submission = _submission(packet, "reviewer-1")
    packet_path = tmp_path / "packet.json"
    submission_path = tmp_path / "submission.json"
    packet_path.write_text(json.dumps(packet), encoding="utf-8")
    submission_path.write_text(json.dumps(submission), encoding="utf-8")
    monkeypatch.setattr(cli, "AXIOM", lambda _db: object())
    monkeypatch.setattr(cli, "AXIOMV2", lambda _db: object())
    monkeypatch.setattr(sys, "argv", [
        "axiom", "v4-annotation-validate", "--packet", str(packet_path),
        "--submission", str(submission_path),
    ])

    cli.main()

    result = json.loads(capsys.readouterr().out)
    assert result["structural_validation_passed"] is True
    assert result["episodes"] == 1


def test_submission_rejects_wrong_annotator_and_modified_claim_context():
    packet = build_annotation_packet([_episode()], annotator_id="reviewer-1")
    wrong_annotator = _submission(packet, "reviewer-2")
    with pytest.raises(V4DatasetValidationError, match="does not match packet"):
        validate_annotation_submission(packet, wrong_annotator)

    modified_context = _submission(packet, "reviewer-1")
    modified_context[0]["previous"] = ["A different prior claim."]
    with pytest.raises(V4DatasetValidationError, match="field previous was modified"):
        validate_annotation_submission(packet, modified_context)


def test_submission_cannot_modify_retirement_context():
    episode = _episode()
    episode["retirement_context"] = {
        "provenance": "researcher_authored_episode_context",
        "source_indices": [0],
        "evidence": "The current specification removes the feature.",
    }
    packet = build_annotation_packet([episode], annotator_id="reviewer-1")
    submission = _submission(packet, "reviewer-1")
    submission[0]["retirement_context"]["evidence"] = "changed"
    with pytest.raises(V4DatasetValidationError, match="field retirement_context was modified"):
        validate_annotation_submission(packet, submission)


def test_submission_rejects_non_object_rows_without_type_error():
    packet = build_annotation_packet([_episode()], annotator_id="reviewer-1")

    with pytest.raises(V4DatasetValidationError, match="submission rows must be objects"):
        validate_annotation_submission(packet, [None])


def test_packet_rejects_prepopulated_gold_and_mixed_annotators():
    packet = build_annotation_packet([_episode(), _episode("ep-2")], annotator_id="reviewer-1")
    packet[0]["gold"] = []

    with pytest.raises(V4DatasetValidationError, match="must not contain gold"):
        validate_annotation_submission(packet, _submission(packet, "reviewer-1"))

    packet = build_annotation_packet([_episode(), _episode("ep-2")], annotator_id="reviewer-1")
    packet[1]["annotator_id"] = "reviewer-2"
    with pytest.raises(V4DatasetValidationError, match="exactly one annotator_id"):
        validate_annotation_submission(packet, _submission(packet, "reviewer-1"))


def test_agreement_rejects_different_episode_hashes_and_malformed_rows():
    packet = build_annotation_packet([_episode()], annotator_id="reviewer-1")
    first = _submission(packet, "reviewer-1")
    second = _submission(packet, "reviewer-2")
    second[0]["episode_sha256"] = "f" * 64

    with pytest.raises(V4DatasetValidationError, match="same episode"):
        compare_annotation_submissions(first, second)

    with pytest.raises(V4DatasetValidationError, match="rows must be objects"):
        compare_annotation_submissions([None], second)



def test_ai_annotation_validation_preserves_provisional_status_and_requires_method():
    packet = build_annotation_packet([_episode()], annotator_id="ai-pass-a")
    submission = _submission(packet, "ai-pass-a")

    with pytest.raises(V4DatasetValidationError, match="require annotation_method"):
        validate_annotation_submission(
            packet, submission, annotation_status="ai_assisted_provisional"
        )

    result = validate_annotation_submission(
        packet,
        submission,
        annotation_status="ai_assisted_provisional",
        annotation_method="same_model_blind_second_pass_prompt_v2",
    )
    assert result["annotation_status"] == "ai_assisted_provisional"
    assert result["annotation_method"] == "same_model_blind_second_pass_prompt_v2"
    assert result["independence_verified"] is False


def test_agreement_rejects_duplicate_episode_ids():
    packet = build_annotation_packet([_episode()], annotator_id="reviewer-1")
    first = _submission(packet, "reviewer-1")
    second = _submission(packet, "reviewer-2")

    with pytest.raises(V4DatasetValidationError, match="duplicate episode IDs"):
        compare_annotation_submissions(first + first, second)
