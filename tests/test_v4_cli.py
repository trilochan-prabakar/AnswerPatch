import json
import sys

from axiom.cli import main


def test_v4_reconcile_cli_reads_json_and_emits_decision(tmp_path, monkeypatch, capsys):
    payload = {
        "previous": ["The service supports 12 users."],
        "current": ["The service supports 20 users."],
    }
    input_path = tmp_path / "claims.json"
    input_path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", [
        "axiom", "--db", str(tmp_path / "cli.db"),
        "v4-reconcile", "--input", str(input_path),
    ])

    main()

    output = json.loads(capsys.readouterr().out)
    assert output["algorithm"] == "axiom-v4-qualifier-sensitive-heuristic-0.4"
    assert output["transitions"][0]["relation"] == "FACTUAL_MODIFICATION"


def test_v4_reconcile_cli_requires_explicit_retirement_evidence(tmp_path, monkeypatch, capsys):
    input_path = tmp_path / "withdrawal.json"
    input_path.write_text(json.dumps({
        "previous": ["The dashboard exposes CSV export."],
        "current": [],
    }), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", [
        "axiom", "--db", str(tmp_path / "cli.db"),
        "v4-reconcile", "--input", str(input_path),
    ])
    main()
    output = json.loads(capsys.readouterr().out)
    assert output["transitions"][0]["relation"] == "INCONCLUSIVE"

    input_path.write_text(json.dumps({
        "previous": ["The dashboard exposes CSV export."],
        "current": [],
        "retirement_evidence": {"0": "The current product specification removes CSV export."},
    }), encoding="utf-8")
    main()
    output = json.loads(capsys.readouterr().out)
    assert output["transitions"][0]["relation"] == "WITHDRAWAL"


def test_v4_reconcile_cli_rejects_invalid_input_shape(tmp_path, monkeypatch):
    import pytest

    input_path = tmp_path / "invalid.json"
    input_path.write_text(json.dumps({"claims": []}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", [
        "axiom", "--db", str(tmp_path / "cli.db"),
        "v4-reconcile", "--input", str(input_path),
    ])

    with pytest.raises(ValueError, match="previous and current arrays"):
        main()


def test_v4_benchmark_cli_generates_and_evaluates_fixture(tmp_path, monkeypatch, capsys):
    benchmark_path = tmp_path / "synthetic.jsonl"
    report_path = tmp_path / "report.json"
    database_path = tmp_path / "cli.db"

    monkeypatch.setattr(sys, "argv", [
        "axiom", "--db", str(database_path),
        "v4-benchmark-generate", "--output", str(benchmark_path),
    ])
    main()
    generated = json.loads(capsys.readouterr().out)
    assert generated["examples"] == 85

    monkeypatch.setattr(sys, "argv", [
        "axiom", "--db", str(database_path),
        "v4-benchmark-evaluate", "--input", str(benchmark_path),
        "--output", str(report_path),
    ])
    main()
    output = json.loads(capsys.readouterr().out)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert output["examples"] == 85
    assert report["benchmark_status"] == "development_fixture_not_natural_language_generalization_evidence"


def test_v4_benchmark_cli_requires_explicit_llm_judge_configuration(tmp_path, monkeypatch, capsys):
    benchmark_path = tmp_path / "synthetic.jsonl"
    report_path = tmp_path / "report.json"
    monkeypatch.delenv("AXIOM_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("AXIOM_LLM_MODEL", raising=False)
    monkeypatch.setattr(sys, "argv", [
        "axiom", "--db", str(tmp_path / "cli.db"),
        "v4-benchmark-generate", "--output", str(benchmark_path),
    ])
    main()
    capsys.readouterr()

    monkeypatch.setattr(sys, "argv", [
        "axiom", "--db", str(tmp_path / "cli.db"),
        "v4-benchmark-evaluate", "--input", str(benchmark_path),
        "--output", str(report_path), "--llm-judge",
    ])
    main()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["optional_baseline_status"]["llm_as_judge"].startswith("not_configured:")
    assert "llm_as_judge" not in report["methods"]
