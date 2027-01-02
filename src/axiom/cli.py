"""Command-line interface for AXIOM V2."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from .engine import AXIOM
from .ingestion import read_document
from .evaluation import write_report
from .v2 import AXIOMV2
from .v2_evaluation import write_v2_report
from .nli import fit_calibration_file
from .v4 import reconcile_claims
from .v4_benchmark import evaluate_file, write_synthetic_benchmark
from .v4_dataset import build_manifest, load_jsonl
from .v4_annotation import build_annotation_packet, validate_annotation_submission, compare_annotation_submissions

def main() -> None:
    parser = argparse.ArgumentParser(prog="axiom", description="Maintain source-grounded answers across source revisions")
    parser.add_argument("--db", default="axiom.db", help="SQLite database path")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    p = sub.add_parser("add-source"); p.add_argument("--name", required=True); p.add_argument("--file", required=True)
    p = sub.add_parser("revise-source"); p.add_argument("--name", required=True); p.add_argument("--file", required=True)
    p = sub.add_parser("create-answer"); p.add_argument("--question", required=True); p.add_argument("--text", required=True); p.add_argument("--source", required=True)
    p = sub.add_parser("ask"); p.add_argument("--question", required=True); p.add_argument("--source", required=True); p.add_argument("--limit", type=int, default=3)
    p = sub.add_parser("search"); p.add_argument("--question", required=True); p.add_argument("--source"); p.add_argument("--limit", type=int, default=5)
    p = sub.add_parser("maintain"); p.add_argument("--answer-id", type=int, required=True)
    p = sub.add_parser("show-answer"); p.add_argument("--answer-id", type=int, required=True)
    p = sub.add_parser("answer-history"); p.add_argument("--answer-id", type=int, required=True)
    p = sub.add_parser("repair"); p.add_argument("--answer-id", type=int, required=True); p.add_argument("--claim-ordinal", type=int, required=True); p.add_argument("--replacement", required=True); p.add_argument("--source", required=True)
    sub.add_parser("sources")
    p = sub.add_parser("evaluate"); p.add_argument("--output", default="axiom-evaluation.json")
    p = sub.add_parser("events"); p.add_argument("--answer-id", type=int, required=True)
    p = sub.add_parser("v2-register-claims"); p.add_argument("--answer-id", type=int, required=True)
    p = sub.add_parser("v2-add-evidence-group"); p.add_argument("--answer-id", type=int, required=True); p.add_argument("--claim-ordinal", type=int, required=True); p.add_argument("--group-type", choices=["ALTERNATIVE","JOINT"], required=True); p.add_argument("--members-json", required=True)
    p = sub.add_parser("v2-validate-claim"); p.add_argument("--answer-id", type=int, required=True); p.add_argument("--claim-ordinal", type=int, required=True); p.add_argument("--lexical-only", action="store_true")
    p = sub.add_parser("v2-revalidate"); p.add_argument("--answer-id", type=int, required=True)
    p = sub.add_parser("v2-repair-proposals"); p.add_argument("--answer-id", type=int, required=True); p.add_argument("--claim-ordinal", type=int, required=True); p.add_argument("--limit", type=int, default=5); p.add_argument("--lexical-only", action="store_true")
    p = sub.add_parser("v2-commit-repair"); p.add_argument("--answer-id", type=int, required=True); p.add_argument("--claim-ordinal", type=int, required=True); p.add_argument("--evidence-chunk-id", type=int, required=True)
    sub.add_parser("v2-audit-verify")
    p = sub.add_parser("v2-evaluate"); p.add_argument("--output", default="axiom-v2-evaluation.json")
    p = sub.add_parser("v2-fit-calibration"); p.add_argument("--input", required=True); p.add_argument("--output", default="axiom-nli-calibration.json")
    p = sub.add_parser("v4-reconcile"); p.add_argument("--input", required=True, help="JSON object with previous and current claim arrays"); p.add_argument("--threshold", type=float, default=0.48); p.add_argument("--ambiguity-margin", type=float, default=0.04)
    p = sub.add_parser("v4-benchmark-generate"); p.add_argument("--output", default="benchmarks/v4/synthetic_v1.jsonl")
    p = sub.add_parser("v4-benchmark-evaluate"); p.add_argument("--input", required=True); p.add_argument("--output", default="axiom-v4-evaluation.json"); p.add_argument("--threshold", type=float, default=0.48); p.add_argument("--llm-judge", action="store_true", help="explicitly enable the configured LLM-as-judge baseline")
    p = sub.add_parser("v4-dataset-validate"); p.add_argument("--input", required=True, help="JSONL dataset to validate"); p.add_argument("--manifest-output", help="optional path for the machine-readable manifest")
    p = sub.add_parser("v4-annotation-export"); p.add_argument("--input", required=True); p.add_argument("--annotator-id", required=True); p.add_argument("--output", required=True)
    p = sub.add_parser("v4-annotation-validate"); p.add_argument("--packet", required=True); p.add_argument("--submission", required=True); p.add_argument("--annotation-status", choices=["researcher_labelled", "independently_annotated", "adjudicated", "ai_assisted_provisional"], default="independently_annotated"); p.add_argument("--annotation-method")
    p = sub.add_parser("v4-annotation-agreement"); p.add_argument("--first", required=True); p.add_argument("--second", required=True)
    args = parser.parse_args()
    app = AXIOM(args.db)
    v2 = AXIOMV2(args.db)
    if args.command == "init": result = {"initialized": True, "database": args.db}
    elif args.command == "add-source": result = {"version_id": app.add_source(args.name, read_document(args.file))}
    elif args.command == "revise-source": result = app.revise_source(args.name, read_document(args.file))
    elif args.command == "create-answer": result = {"answer_id": app.create_answer(args.question, args.text, args.source)}
    elif args.command == "ask": result = app.answer_question(args.question, args.source, args.limit)
    elif args.command == "search": result = app.retrieve(args.question, args.source, args.limit)
    elif args.command == "maintain": result = app.maintain(args.answer_id)
    elif args.command == "show-answer": result = app.show_answer(args.answer_id)
    elif args.command == "answer-history": result = app.answer_versions(args.answer_id)
    elif args.command == "repair": result = app.approve_repair(args.answer_id, args.claim_ordinal, args.replacement, args.source)
    elif args.command == "sources": result = app.list_sources()
    elif args.command == "evaluate": result = write_report(args.output)
    elif args.command == "v2-register-claims": result = v2.register_answer_claims(args.answer_id)
    elif args.command == "v2-add-evidence-group": result = {"group_id": v2.add_evidence_group(args.answer_id, args.claim_ordinal, args.group_type, json.loads(args.members_json))}
    elif args.command == "v2-validate-claim": result = v2.validate_claim(args.answer_id, args.claim_ordinal, use_nli=not args.lexical_only)
    elif args.command == "v2-revalidate": result = v2.revalidate_answer(args.answer_id)
    elif args.command == "v2-repair-proposals": result = v2.propose_repairs(args.answer_id, args.claim_ordinal, args.limit, use_nli=not args.lexical_only)
    elif args.command == "v2-commit-repair": result = v2.commit_repair(args.answer_id, args.claim_ordinal, args.evidence_chunk_id)
    elif args.command == "v2-audit-verify": result = v2.verify_audit()
    elif args.command == "v2-evaluate": result = write_v2_report(args.output)
    elif args.command == "v2-fit-calibration": result = fit_calibration_file(args.input, args.output)
    elif args.command == "v4-reconcile":
        payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("previous"), list) or not isinstance(payload.get("current"), list):
            raise ValueError("V4 input must be a JSON object with previous and current arrays")
        result = reconcile_claims(
            payload["previous"], payload["current"],
            threshold=args.threshold, ambiguity_margin=args.ambiguity_margin,
            retirement_evidence=payload.get("retirement_evidence"),
        )
    elif args.command == "v4-benchmark-generate":
        result = write_synthetic_benchmark(args.output)
    elif args.command == "v4-benchmark-evaluate":
        result = evaluate_file(args.input, threshold=args.threshold, include_llm_judge=args.llm_judge)
        Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
        result["output"] = args.output
    elif args.command == "v4-dataset-validate":
        result = build_manifest(args.input)
        if args.manifest_output:
            Path(args.manifest_output).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            result["manifest_output"] = args.manifest_output
    elif args.command == "v4-annotation-export":
        packet = build_annotation_packet(load_jsonl(args.input), annotator_id=args.annotator_id)
        Path(args.output).write_text(json.dumps(packet, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        result = {"output": args.output, "annotator_id": args.annotator_id, "episodes": len(packet), "gold_labels_included": False}
    elif args.command == "v4-annotation-validate":
        packet = json.loads(Path(args.packet).read_text(encoding="utf-8"))
        submission = json.loads(Path(args.submission).read_text(encoding="utf-8"))
        result = validate_annotation_submission(
            packet, submission,
            annotation_status=args.annotation_status,
            annotation_method=args.annotation_method,
        )
    elif args.command == "v4-annotation-agreement":
        first = json.loads(Path(args.first).read_text(encoding="utf-8"))
        second = json.loads(Path(args.second).read_text(encoding="utf-8"))
        result = compare_annotation_submissions(first, second)
    else: result = app.events(args.answer_id)
    print(json.dumps(result, indent=2))

if __name__ == "__main__":
    main()
