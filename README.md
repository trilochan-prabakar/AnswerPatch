# AXIOM

**Current release: V2.0.0**

**Atomic-Claim-Level Selective Revalidation and Repair of Previously Generated RAG Answers Under Source Evolution**

AXIOM maintains previously generated, source-grounded answers as their source documents evolve. It stores immutable source and answer versions, records claim-to-evidence provenance, detects source changes, and selectively revalidates claims whose evidence may have changed.

V1 is a local-first application with a Streamlit interface, FastAPI service, CLI, SQLite persistence, document ingestion, retrieval, grounded answer generation, source versioning and maintenance audit history.

## V1 capabilities

- Ingest TXT, Markdown, PDF and DOCX files (25 MiB per-file limit).
- Create immutable, SHA-256-addressed source versions.
- Extract text from PDF and DOCX; empty or unsupported documents are rejected.
- Split documents into sentence-level evidence chunks.
- Retrieve evidence using a transparent lexical ranking baseline.
- Generate extractive answers offline, or use an optional OpenAI-compatible chat-completions endpoint.
- Store answer versions, sentence-level claim occurrences and evidence snapshots.
- Detect added and removed evidence chunks after source revision.
- Revalidate claims against the latest source version.
- Preserve original answers and flag ambiguous claims rather than silently rewriting them.
- Inspect sources, answers, answer history and maintenance events.
- Use the Streamlit UI, FastAPI API or CLI.
- Run locally or with Docker Compose.

See [V2.0.0 release notes](docs/V2_RELEASE_NOTES.md).

## V2 capabilities

V2 adds an advanced claim/evidence reasoning layer while retaining the complete V1 application:

- Deterministic atomic-clause extraction and claim lineage candidates across immutable answer versions.
- Explicit ALTERNATIVE (OR) and JOINT (AND) evidence groups, with SUPPORTS, CONTRADICTS and CONTEXTUALIZES relationships.
- Optional Hugging Face NLI validation with entailment, contradiction and neutral scores. Install with `python -m pip install -e ".[nli]"` and set `AXIOM_NLI_MODEL` to a supported NLI model. No model is downloaded implicitly.
- Optional provider-backed semantic claim decomposition. Set `AXIOM_CLAIM_EXTRACTION_MODE=semantic` to use the configured OpenAI-compatible LLM endpoint; the default is transparent deterministic decomposition.
- Human-approved V2 repair commits that recheck current source version and evidence validation before creating a new immutable answer version.
- Temperature scaling and expected calibration error utilities. Fit temperature on a held-out calibration set; the default temperature is not calibrated.
- Current-version alternative evidence retrieval when a linked evidence chunk has disappeared. Unchanged chunk hashes are preserved without revalidation.
- Selective revalidation, evidence-backed repair proposals and human approval before any repair is committed.
- A SHA-256 hash-chained V2 audit stream with verification endpoint.
- A controlled selective-maintenance versus full-regeneration benchmark.

Without an NLI model, validation explicitly uses the lexical baseline and does not claim semantic entailment. Read [V2 architecture](docs/V2_ARCHITECTURE.md) and [V2 evaluation protocol](docs/V2_EVALUATION.md) before interpreting results.

### V2 CLI

```bash
axiom --db axiom.db v2-register-claims --answer-id 1
axiom --db axiom.db v2-add-evidence-group --answer-id 1 --claim-ordinal 0 --group-type ALTERNATIVE --members-json '[{"evidence_chunk_id":1,"relationship":"SUPPORTS"}]'
axiom --db axiom.db v2-validate-claim --answer-id 1 --claim-ordinal 0
axiom --db axiom.db v2-revalidate --answer-id 1
axiom --db axiom.db v2-repair-proposals --answer-id 1 --claim-ordinal 0
axiom --db axiom.db v2-commit-repair --answer-id 1 --claim-ordinal 0 --evidence-chunk-id 12
axiom --db axiom.db v2-audit-verify
axiom --db axiom.db v2-evaluate --output v2-evaluation.json
axiom --db axiom.db v2-fit-calibration --input calibration-data.json --output nli-calibration.json
```

### V2 API

- POST /v2/answers/{id}/claims
- POST /v2/answers/{id}/evidence-groups
- POST /v2/answers/{id}/claims/{ordinal}/validate
- POST /v2/answers/{id}/revalidate
- POST /v2/answers/{id}/claims/{ordinal}/repair-proposals
- POST /v2/answers/{id}/repair
- GET /v2/audit/verify
- GET /v2/audit/events

## V3 platform

V3 adds the authenticated multi-workspace platform, PostgreSQL persistence, durable ingestion and revalidation jobs, source-version history, evidence inspection, workspace roles, audit events, and a separate authenticated Streamlit interface. V3 is integrated on the V4 development branch while the stable V2.0.0 release remains available on `main`. Deployment boundaries and known operational limitations are documented in [V3 deployment](docs/V3_DEPLOYMENT.md), [V3 acceptance](docs/V3_ACCEPTANCE.md), [V3 release notes](docs/V3_RELEASE_NOTES.md), and [V3 evaluation](docs/V3_EVALUATION.md).

## V4 research prototype

**Research title:** *Qualifier-Sensitive Claim-Lineage Reconciliation for Persistent RAG Answers under Source Evolution.*

V4 is an additive research layer on the existing AXIOM platform. Its current implementation includes:

- Typed heuristic proposition representations with numeric, temporal, geographic, scope and conditional qualifier cues.
- Separate persistent claim-lineage, proposition-version and answer-occurrence records.
- Deterministic candidate scoring, global one-to-one assignment, transition classification and explicit inconclusive outcomes.
- Conservative withdrawal semantics: a missing current claim is INCONCLUSIVE unless explicit per-claim retirement evidence is supplied; unresolved clause-scoped polarity or modality changes also abstain.
- Heuristic split/merge transitions with multi-endpoint persistence.
- Append-only reconciliation, source-evidence transition and repair ledgers.
- Version-specific evidence correspondence and stale-support marking.
- Explicit ALTERNATIVE (OR) and JOINT (AND) evidence-support groups.
- Optional NLI-gated repair proposals and editor-triggered repair commits, with current-source checks and audit records.

### V4 commands

Reconcile two claim arrays from a JSON input. For an explicit withdrawal, include a per-previous-claim evidence map; omission alone is not enough:

```json
{
  "previous": ["The dashboard exposes CSV export."],
  "current": [],
  "retirement_evidence": {
    "0": "The current product specification explicitly removes CSV export."
  }
}
```

```bash
axiom --db axiom.db v4-reconcile --input claim-versions.json
```

Generate and evaluate the deterministic controlled development fixture:

```bash
axiom --db axiom.db v4-benchmark-generate --output /tmp/axiom-v4-benchmark.jsonl
axiom --db axiom.db v4-benchmark-evaluate --input /tmp/axiom-v4-benchmark.jsonl --output /tmp/axiom-v4-evaluation.json
```

Optional baseline adapters can be enabled with `python -m pip install -e ".[nli,embeddings]"`, `AXIOM_NLI_MODEL` and `AXIOM_EMBEDDING_MODEL`. Model identifiers, calibration state and runtime versions must be recorded when reporting those results. The default CI run does not download models implicitly.

Validate the natural-language pilot dataset and write a content-addressed manifest:

```bash
axiom --db axiom.db v4-dataset-validate --input data/v4_researcher_pilot.jsonl --manifest-output /tmp/axiom-v4-pilot-manifest.json
```

The 20-episode pilot is researcher-authored and researcher-labelled, and is for schema/regression development only. Three additional development-only source seeds provide traceable public-source examples: four episodes from NIST's CSF 1.1-to-2.0 transition FAQ (`data/v4_public_source_seed.jsonl`), six episodes from the Kubernetes Deprecated API Migration Guide (`data/v4_kubernetes_source_seed.jsonl`), and eight episodes from the HashiCorp Kubernetes Terraform provider v4.0.0-beta1 release notes (`data/v4_terraform_provider_seed.jsonl`). The NIST and Kubernetes source-derived labels are researcher-labelled; the 11 Python and eight Terraform source-derived labels are AI-assisted provisional. All are development-only, not held-out evaluation data. See the [V4 benchmark protocol](docs/AXIOM_V4_BENCHMARK_PROTOCOL.md), [annotation operations](docs/AXIOM_V4_ANNOTATION_OPERATIONS.md) and [related-work audit](docs/AXIOM_V4_RELATED_WORK_AUDIT.md) and [implementation status](docs/AXIOM_V4_IMPLEMENTATION_STATUS.md).

### V4 API

The authenticated V3 API exposes V4 reconciliation and evidence operations under:

- `POST /v3/workspaces/{workspace_id}/answers/{answer_id}/v4/reconcile`
- `GET /v3/workspaces/{workspace_id}/answers/{answer_id}/v4/runs/{run_id}`
- `POST /v3/workspaces/{workspace_id}/answers/{answer_id}/v4/runs/{run_id}/reconcile-evidence`
- `POST /v3/workspaces/{workspace_id}/answers/{answer_id}/v4/occurrences/{occurrence_id}/evidence-groups`
- `POST /v3/workspaces/{workspace_id}/answers/{answer_id}/v4/evidence-groups/{group_id}/validations`
- `GET /v3/workspaces/{workspace_id}/answers/{answer_id}/v4/evidence-groups/{group_id}/support`
- `POST /v3/workspaces/{workspace_id}/answers/{answer_id}/v4/occurrences/{occurrence_id}/repair-proposals` (JSON body: `run_id`, optional `limit`)
- `POST /v3/workspaces/{workspace_id}/answers/{answer_id}/v4/repair-proposals/{proposal_id}/commit`

Repair proposal generation and commit require the editor role. A configured and calibrated NLI model is required for the current repair path; uncalibrated or inconclusive validation must abstain, and lexical overlap is only candidate ranking—not semantic entailment.

### V4 research status and limitations

The current benchmark is a deterministic, template-generated development fixture. It is useful for regression testing controlled transformations, but it is **not** a natural-language generalization benchmark or independent research validation. The default evaluator includes exact-normalized, fuzzy-greedy, existing V2 lineage and hybrid exact-plus-V2 baselines. NLI and embedding adapters are optional and require explicit model configuration; the LLM-as-judge baseline requires both provider configuration and the explicit `--llm-judge` flag. A provider-backed answer-maintenance experiment harness is available at `scripts/run_v4_answer_maintenance_experiment.py`; it has regression tests but no real-provider run is recorded yet because provider credentials are not configured in CI. Metrics are reported by predefined split, while pooled metrics are explicitly diagnostic only. A source-disjoint natural-language test set with AI adjudication after method freeze, threshold calibration, ablations and external independent reproduction remain necessary for final research validation. The heuristic qualifier extractor does not resolve every implicit scope, entity, temporal or modality construction. Do not interpret development-fixture scores as proof of superiority or as final paper results.

The authoritative research scope, formal model, transition taxonomy, related-work ledger, experimental requirements and success criteria are in [AXIOM V4 Research Specification](docs/AXIOM_V4_RESEARCH_SPECIFICATION.md). The research direction is fixed, but the contribution remains subject to fair evaluation and verification against the full overlapping prior art.

## Quick start

Python 3.12+ is required.

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# Linux/macOS: source .venv/bin/activate
python -m pip install -e ".[dev]"
axiom --db axiom.db init
axiom --db axiom.db add-source --name handbook --file examples/handbook_v1.txt
axiom --db axiom.db ask --source handbook --question "When is support available?"
axiom --db axiom.db sources
```

Launch the interface:

```bash
streamlit run src/axiom/ui.py
```

Launch the API separately:

```bash
uvicorn axiom.api:app --reload
```

API documentation is available at `/docs`.

## Optional LLM generation

Without provider configuration, AXIOM uses clearly labelled extractive generation. To enable an OpenAI-compatible endpoint, set:

```bash
AXIOM_LLM_BASE_URL=https://your-provider.example/v1
AXIOM_LLM_API_KEY=your-key
AXIOM_LLM_MODEL=your-model
```

The adapter sends only retrieved evidence and asks the model to cite evidence IDs. Provider output is persisted with its retrieval evidence. Never commit API keys to Git.

## Source evolution workflow

1. Ingest a source.
2. Ask a question and inspect the retrieved evidence.
3. Revise the source by uploading changed content under the same source name.
4. Run maintenance for the answer ID.
5. Inspect the per-claim decision and audit event.
6. For an approved replacement, use the repair workflow with a sentence that exactly matches the latest source. The engine validates the evidence and commits a new answer version while preserving other claims.
7. Retrieve the original answer and its history.

A source change is an impact signal, not proof that a claim is false. V1's validator uses deterministic lexical/structural checks, not semantic entailment. Unsupported or ambiguous claims are marked unresolved; V1 does not invent repairs.

## CLI

```bash
axiom --db axiom.db add-source --name handbook --file examples/handbook_v1.txt
axiom --db axiom.db ask --source handbook --question "When is support available?"
axiom --db axiom.db revise-source --name handbook --file examples/handbook_v2.txt
axiom --db axiom.db maintain --answer-id 1
axiom --db axiom.db show-answer --answer-id 1
axiom --db axiom.db answer-history --answer-id 1
axiom --db axiom.db repair --answer-id 1 --claim-ordinal 0 --replacement "Support is available Monday to Saturday." --source handbook
axiom --db axiom.db events --answer-id 1
axiom --db axiom.db evaluate --output evaluation.json
```

## Docker

The Compose deployment runs the authenticated V3 application surface with PostgreSQL, a durable worker and the separate V3 Streamlit UI. Configure the deployment secrets first:

```bash
cp .env.example .env
# Set strong AXIOM_POSTGRES_PASSWORD and AXIOM_BOOTSTRAP_TOKEN values in .env.
docker compose up --build -d
docker compose ps
```

- V3 Streamlit UI: http://127.0.0.1:8501
- V3 API health: http://127.0.0.1:8000/v3/health
- The V3-only Compose profile disables legacy routes and the interactive API schema; use the V3 API reference in [V3 deployment](docs/V3_DEPLOYMENT.md).
- Complete the one-time owner/workspace setup in the UI's **First-time setup** tab, then remove `AXIOM_BOOTSTRAP_TOKEN` from the runtime environment and restart the API.

PostgreSQL data is stored in the persistent `axiom-postgres` volume. The legacy V1/V2 Streamlit interface remains available separately with `streamlit run src/axiom/ui.py` when running the local SQLite application.

## Tests

```bash
python -m pytest
ruff check .
```

## Security

Read [docs/SECURITY.md](docs/SECURITY.md) before deployment. V1 is local-first and has no authentication; do not expose its ports to untrusted networks.

## V1 limitations

- Retrieval is lexical; semantic embeddings and reranking are later-version work.
- Claim extraction is sentence-level, not full semantic atomic decomposition.
- Evidence validation is a conservative deterministic baseline, not NLI.
- Alternative and joint evidence groups are not implemented in V1.
- Repairs require explicit user approval and an exact match to a sentence in the latest source; V1 does not generate speculative replacements.
- SQLite is the V1 persistence backend.
- OCR for scanned PDFs is not included.
- Authentication and multi-user isolation are not included in this local-first release.

## Engineering invariants

1. Historical source versions are never overwritten.
2. Historical answer versions are never overwritten.
3. Evidence snapshots retain the text and hash used at answer creation.
4. A changed source does not automatically invalidate a claim.
5. Ambiguous revalidation results remain unresolved.
6. Maintenance does not silently alter the stored answer.
7. Identical source content is idempotent.

## Repository structure

- `src/axiom/` — domain engine, storage, ingestion, retrieval, API, UI and CLI.
- `tests/` — unit, integration and workflow tests.
- `examples/` — versioned demonstration sources.
- `docs/` — architecture and evaluation protocol.

## License

No open-source license has been selected. Until one is added, standard copyright applies.


## AXIOM V4 research documents

- [Authoritative research specification](docs/AXIOM_V4_RESEARCH_SPECIFICATION.md)
- [Dataset provenance and source-license review](docs/AXIOM_V4_DATA_PROVENANCE_AND_LICENSES.md)
- [Implementation status and reproducibility](docs/AXIOM_V4_IMPLEMENTATION_STATUS.md)
- [NLI calibration procedure](docs/NLI_CALIBRATION.md)
- [Natural-language benchmark protocol](docs/AXIOM_V4_BENCHMARK_PROTOCOL.md)
- [AI-assisted review agreement and limitations](research/v4_ai_annotation_agreement.json)
- [Provisional AI adjudication](research/v4_ai_annotation_adjudication.json)

The V4 development benchmark is synthetic and diagnostic; consult the implementation-status document before interpreting any metric.


## AXIOM V4 — current engineering status

The current V4 development branch implements `axiom-v4-qualifier-sensitive-heuristic-0.4`. The reconciliation layer tracks answer occurrences separately from proposition versions and persistent claim lineages; it supports qualifier-aware transitions, ambiguity abstention, split/merge edges, explicit withdrawal evidence, evidence-support groups and selective revalidation.

### Current development evaluation

| Dataset | Episodes | Micro-F1 | Macro-F1 | Exact transition-graph match |
|---|---:|---:|---:|---:|
| Controlled synthetic fixture | 85 | 1.0000 | 1.0000 | 1.0000 |
| Researcher-authored pilot | 20 | 1.0000 | 1.0000 | 1.0000 |
| NIST CSF source-derived cases | 4 | 1.0000 | 1.0000 | 1.0000 |
| Kubernetes source-derived cases | 6 | 1.0000 | 1.0000 | 1.0000 |
| Python release-history source-derived seed | 11 | 1.0000 | 1.0000 | 1.0000 |
| Terraform Kubernetes provider source-derived seed | 8 | 1.0000 | 1.0000 | 1.0000 |
| Combined natural-language development corpus | 49 | 1.0000 | 1.0000 | 1.0000 |

All 49 natural-language episodes are development-only. The original 30 episodes are researcher-labelled; the 11 Python and eight Terraform episodes are AI-assisted provisional. Two same-model, retrospective, non-blind AI review passes cover all 49 episodes, with separate provisional synthesis records for the Python and Terraform additions. This is same-model consistency, not independent annotation or ground truth. CI checks the complete annotation-record bundle. The Python API-removal cases initially exposed a low-overlap matching weakness; the implementation was corrected and regression-tested, and the revised development evaluation matches all 11 provisional Python graphs. These figures are development diagnostics, not held-out generalization results.

The separate five-episode synthetic answer-maintenance proxy reports 100% exact answer match, 100% unaffected-content preservation, 100% changed-claim repair accuracy and zero unsupported introductions. It processes 10 proxy claims compared with 20 for the full-regeneration baseline. The simple claim-level fuzzy selective baseline also reaches 100% on all correctness metrics and processes the same 10 claims, so AXIOM shows no advantage over that baseline on this proxy.

### Engineering validation

The latest completed full PR workflow passed with **260 tests passed and one upstream warning**. It validated the 49-episode annotation evidence bundle, all five natural-language datasets, the Terraform transition regression, and the V3/V4 evaluation and packaging checks.

- [Push workflow #999](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53285389371)
- [PR workflow #1000](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53285394922)

### Research limitations

The current scores establish regression consistency only on the available development corpora. The 600-episode collection target remains 49/600 (551 additional source-grounded episodes required). The source-disjoint sealed natural-language test set, real-provider answer-maintenance experiment run, independent model-family review and external independent reproduction remain outstanding. A provider-backed experiment harness is implemented and regression-tested but still requires a configured endpoint/model. Human annotation is not required; AI outputs must retain model/prompt provenance and must not be represented as human ground truth. Heuristic scores are not calibrated probabilities.

PR [#3](https://github.com/trilochan-prabakar/AXIOM/pull/3) remains open and draft. V1–V3 are preserved; V4 has not been merged or released.
