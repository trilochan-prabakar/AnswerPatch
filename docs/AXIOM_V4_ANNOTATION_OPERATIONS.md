# AXIOM V4 — AI Annotation and Adjudication Operations

This document defines the project's AI-first annotation and adjudication workflow. Human annotation is not a prerequisite. AI outputs are recorded as model-generated reference labels with explicit provenance; structural validation does not establish semantic truth.

## 1. Build a blind AI annotation packet

Use the Python API:

```python
from axiom.v4_dataset import load_jsonl
from axiom.v4_annotation import build_annotation_packet
import json

rows = load_jsonl("data/v4_public_source_seed.jsonl")
packet = build_annotation_packet(rows, annotator_id="annotator-A")
with open("annotation-A.json", "w", encoding="utf-8") as output:
    json.dump(packet, output, ensure_ascii=False, indent=2)
```

The packet is sorted by episode ID, includes a SHA-256 digest of the source episode, and excludes gold transition edges and rationales. Create a separate packet for each annotator. Do not share completed annotations or model predictions before initial labels are locked.

## 2. Command-line workflow

Export a blind packet for one AI annotation pass:

```bash
axiom v4-annotation-export --input data/v4_researcher_pilot.jsonl --annotator-id reviewer-1 --output reviewer-1-packet.json
```

After an AI annotation pass completes the packet, validate the submission against the exact original packet and explicitly preserve its AI provenance:

```bash
axiom v4-annotation-validate --packet ai-pass-a-packet.json --submission ai-pass-a-submission.json --annotation-status ai_assisted_provisional --annotation-method "model-family/version;prompt-v1;blind-pass-a"
```

Once two separately generated AI submissions have both passed validation, calculate agreement:

```bash
axiom v4-annotation-agreement --first reviewer-1-submission.json --second reviewer-2-submission.json
```

Keep the original packet for each annotator unchanged. Export separate packets with distinct annotator IDs. The command-line tools do not establish that reviewers were actually independent.

## 3. Complete annotations

For each packet row, fill `gold` with one or more transition edges using the canonical taxonomy and a non-empty rationale. Preserve all endpoint indices. Add `qualifier_assessments` entries where applicable:

- `side`: `previous` or `current`;
- `claim_index`: zero-based claim index;
- `family`: numeric, temporal, geographic, scope, condition, polarity, modality, or entity_relation;
- `status`: OBSERVED, EXPLICITLY_ABSENT, or UNASSESSED;
- `span`: exact supporting text span, required for OBSERVED;
- `value`: optional normalized value.

An unmentioned qualifier is not automatically EXPLICITLY_ABSENT. Use UNASSESSED when the available text does not support a safe decision.

For WITHDRAWAL, claim-set absence is insufficient. The episode must include a retirement_context object with non-empty provenance and evidence fields plus the exact previous-claim source_indices it covers. Packets preserve this context and submissions may not modify it. If explicit retirement evidence is unavailable, label the transition INCONCLUSIVE rather than WITHDRAWAL.

## 4. Validate and compare submissions

`validate_annotation_submission(packet, submission)` checks packet hashes, episode coverage, annotator identity, qualifier field structure, transition taxonomy and endpoint shapes.

`compare_annotation_submissions(first, second)` reports exact transition-graph agreement and nominal Cohen's kappa at the episode-graph level. Kappa may be undefined when expected agreement is 1. This statistic is not a substitute for reporting per-class disagreement, adjudication, annotator qualifications or confidence intervals.

## 5. AI adjudication and evidence retention

Keep both raw AI submissions immutable. A separately prompted adjudicator model/pass resolves disagreements only after both initial submissions are locked. The adjudicator receives the episode text, annotation guideline and both candidate labels, but not AXIOM's prediction. It must cite the exact claim spans and source evidence supporting its decision. Preserve both original labels, the adjudicated graph, disagreement categories and rationale. Never overwrite raw annotations with adjudicated results. When distinct model families are available, use them for the two initial passes; if the same model family is used, report same-model consistency rather than cross-model agreement.

## 6. AI-first evaluation policy

AI annotation and AI adjudication are the project's accepted default; human annotators are not required. Use two separately prompted annotation passes and a third adjudication pass. Prefer distinct model families where available. Record model/provider identifiers, exact prompt versions, run timestamps, decoding settings where available, corpus hashes, model visibility into labels/predictions and all raw outputs. Never describe same-model passes as statistically independent annotators. The resulting reference set is AI-adjudicated, not human ground truth. For stronger validation, preserve a source-disjoint holdout whose labels are generated only after the method and thresholds are frozen. Keep all current 49 episodes in development until a genuinely new source-disjoint holdout is assembled.


## AI-first annotation path and AI adjudication

AI annotation is the accepted project workflow, not merely a fallback. Its outputs can form an **AI-adjudicated reference set** after multi-pass review and adjudication. It must not be presented as human ground truth or human inter-annotator reliability.

### Required procedure

1. Freeze the episode corpus, canonical taxonomy and annotation guideline before each review cycle.
2. Run two separately phrased review passes over the same frozen episode set. Record the model identifier/family, prompt version, run date, decoding settings where available and corpus revision.
3. Each pass must produce the complete transition graph, endpoint indices, canonical relation and a rationale for every edge. Record qualifier assessments where the evidence supports them.
4. Keep raw pass files immutable. Do not replace researcher labels with AI labels.
5. Compare exact episode transition graphs and report nominal Cohen's kappa only as a same-model consistency statistic. Report relation counts and all disagreements.
6. Adjudicate disagreements against the episode text and cited source context; preserve both raw passes and the adjudicated record.
7. State explicitly whether the model saw existing labels, previous pass outputs or implementation code. If it did, the review is not blinded.
8. Mark each episode created solely through this process with `annotation_status: "ai_assisted_provisional"` and an `annotation_method` value describing the same-model review workflow. Do not reuse `researcher_labelled`, `independently_annotated` or `adjudicated` for labels that do not meet those definitions.

### Current AI-assisted pilot

The current pilot contains 30 development episodes: 20 researcher-authored examples, four NIST CSF source-derived examples and six Kubernetes source-derived examples.

- `research/v4_ai_annotation_pass_a.jsonl` — first separately phrased review pass.
- `research/v4_ai_annotation_pass_b.jsonl` — second separately phrased review pass.
- `research/v4_ai_annotation_agreement.json` — agreement record.
- `research/v4_ai_annotation_adjudication.json` — provisional consensus record.

The two passes agree on **30/30 episode graphs (100%; nominal Cohen's kappa 1.0)**. Both were produced by the same assistant model in a shared workflow after the model had inspected the repository's researcher-labelled rows and implementation. This is same-model consistency, not independent human agreement, statistically independent model sampling or a blinded evaluation. The original researcher labels remain separately preserved as a comparison reference; AI review does not overwrite them.

Episode p14 is labelled WITHDRAWAL only because it now contains explicit researcher-supplied `retirement_context` mapped to previous claim index 0. This context is not independently sourced evidence. The reconciler requires explicit retirement evidence before emitting WITHDRAWAL; absence from the current claim array alone yields INCONCLUSIVE.

### Supplemental Terraform Kubernetes provider seed (2027-01-02)

`data/v4_terraform_provider_seed.jsonl` adds eight source-derived development episodes from the HashiCorp Kubernetes Terraform provider v4.0.0-beta1 release notes. The cases cover provider state rollback requirements, HPA omission/default behavior, removal of the v2beta2 resource, null metadata values, PriorityClass numeric bounds, Role name/generate_name validation, IngressClass historical parameters state and block-to-object configuration syntax. All eight remain `ai_assisted_provisional`; two retrospective, non-blind same-model review records and a separate provisional AI synthesis record are stored in the pass files and `research/v4_ai_annotation_terraform_adjudication.json`. These records are internal consistency evidence only, not independent model agreement or ground truth. The full 49-episode evidence bundle is validated in CI.

### Supplemental Python release-history seed (2027-01-02)

`data/v4_python_source_seed.jsonl` adds 11 official Python 3.12/3.13 release-history episodes. All 11 are covered by the checked-in pass-A and pass-B records and by `research/v4_ai_annotation_python_adjudication.json`. Both review passes assign the same transition graph for all 11 episodes; the separate adjudication record retains the matching relation and rationale. The records explicitly disclose that the review was retrospective, non-blind and produced by the same assistant model after the episode rows and existing provisional labels were visible. This is same-model consistency, not independent annotation, cross-model agreement, or ground truth. The labels remain `ai_assisted_provisional` and all episodes remain development-only. The original 30-episode agreement and adjudication files remain unchanged. The full 49-episode evidence bundle is structurally checked by `scripts/validate_v4_ai_annotation_records.py`, which is run in CI. The Python development evaluation remains 1.0000 micro-F1, 1.0000 macro-F1 and 1.0000 exact episode-graph match; these scores are against provisional development labels, not independent gold-standard or held-out performance.

### Reporting rule

Use terms such as **AI annotation agreement**, **cross-model agreement** (only when distinct model families were actually used), **same-model consistency**, and **AI-adjudicated reference labels**. Do not use “human inter-annotator reliability” or “human gold labels”. Do not claim sealed test performance until a source-disjoint holdout is frozen and evaluated exactly once. All 49 current episodes remain development-only.
