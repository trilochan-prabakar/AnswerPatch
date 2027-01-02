# AXIOM V4 — Blind source-disjoint AI review packet

## Purpose

The 16-episode OpenSSL, IETF HTTP caching and PostgreSQL source-disjoint corpus has provisional labels. The source audit checked whether the paraphrased claims are supported by the cited primary sources; it did not independently adjudicate the transition taxonomy. This packet creates a clean review input for a distinct model family.

## Export

Run:

```bash
python scripts/export_v4_blind_source_disjoint_review.py
```

The default output is `artifacts/v4_source_disjoint_blind_review_packet.json`. The exporter sorts episodes by ID and includes only previous/current claims and source references. It excludes the provisional `gold` graph, gold rationales, AXIOM predictions and all prior annotation records. CI tests check those exclusions and deterministic export.

## Review protocol

1. Use a model family/provider distinct from the one that produced the provisional labels. Record provider, exact model identifier, model version/date, prompt version, decoding settings, timestamp and packet SHA-256.
2. Give the reviewer only the exported packet and the annotation guideline. Do not provide AXIOM outputs, provisional gold labels, prior review passes or this repository's error analysis.
3. Ask the reviewer to inspect the cited primary source passages and independently label every previous-to-current transition, including endpoint indices, canonical relation, concise rationale and source locator. It must be allowed to abstain as INCONCLUSIVE.
4. Save the raw response unchanged. Validate schema and endpoint indices; do not silently repair the model's labels.
5. Lock the review output and packet hash before comparing it with provisional labels or AXIOM predictions.
6. Report exact graph agreement, per-relation confusion/disagreements and adjudication outcomes. Do not call this human ground truth or statistical independence. A distinct model family provides cross-model review, not a guarantee of correctness.
7. Adjudicate disagreements in a separately prompted pass that sees the source evidence and both locked annotation submissions, but still does not see AXIOM predictions until adjudication is locked.

## Current limitation

This repository contains the deterministic blinded packet exporter and tests, not a completed distinct-provider annotation. No independent model-family result is claimed until a genuinely separate provider/model executes the review and its raw output is retained. Do not tune V4 against this 16-episode provisional set.
