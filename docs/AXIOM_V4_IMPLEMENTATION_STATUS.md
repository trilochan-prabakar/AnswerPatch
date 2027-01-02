# AXIOM V4 — Implementation Status and Reproducibility Record

**Research title:** Qualifier-Sensitive Claim-Lineage Reconciliation for Persistent RAG Answers under Source Evolution.  
**Implementation algorithm:** `axiom-v4-qualifier-sensitive-heuristic-0.4`  
**Status date:** 2027-01-02  
**Target branch:** `v4-development`  
**Pull request:** [PR #3](https://github.com/trilochan-prabakar/AXIOM/pull/3) — must remain open, draft and unmerged.

## Executive status

The V4 engineering implementation, regression hardening and current CI closeout have passed. The code is versioned as algorithm 0.4. The latest completed full push workflow (#1007) passed with **260 tests passed and one upstream Starlette deprecation warning**. The 85-example controlled synthetic fixture, 20-episode researcher pilot, four NIST source-derived episodes and six Kubernetes source-derived episodes report perfect transition-graph metrics on their current datasets. The 11-episode Python source-derived seed reports **1.0000 micro-F1, 1.0000 macro-F1 and 1.0000 exact episode-graph match** after the low-overlap API-removal correction. The eight-episode Terraform Kubernetes provider seed has been evaluated successfully in the latest CI run. All natural-language corpora are development-only; AI-assisted provisional labels are not independent gold truth.

This is an engineering and development-evaluation result, not a publication-ready research validation. The 49 natural-language episodes are all development-only: 30 researcher-labelled pilot/source cases, 11 AI-assisted provisional Python release-history cases and eight AI-assisted provisional Terraform provider release-note cases. Two same-model AI review passes agree on all 30 graphs, but they are not independent annotators. The 85-example synthetic fixture has development/calibration/test partitions for controlled regression, but its report explicitly marks the result as diagnostic rather than a held-out generalization result. The provider-backed experiment harness is implemented and regression-tested, but the latest CI run skipped its optional execution because no provider endpoint/model variables were configured. No real-provider generated-RAG answer-maintenance experiment has been completed.

## Implemented system

| Component | Status | Notes |
|---|---|---|
| Typed proposition representation | Complete | Numeric, clock-time, temporal, geographic, scope, condition, polarity and modality cues; extraction remains heuristic. |
| Qualifier-state model | Complete | OBSERVED, EXPLICITLY_ABSENT and UNASSESSED are distinct; unresolved assessment changes abstain. |
| Claim lineage | Complete | Persistent lineage, proposition version and answer occurrence are separate records. |
| Reconciliation | Complete | Deterministic scoring, global one-to-one assignment, ambiguity handling and explicit INCONCLUSIVE outcomes. |
| Split/merge transitions | Complete | Multi-endpoint edges, conservative structural candidate checks and regression coverage. |
| Withdrawal semantics | Complete | WITHDRAWAL requires explicit per-claim retirement evidence; claim-set absence alone is insufficient. |
| Evidence correspondence | Complete | Version-specific evidence links, support groups, stale-support marking and workspace isolation between source documents and reconciliation runs. |
| Selective revalidation/repair | Complete | Proposal path with evidence checks, current-source checks and audit records. |
| Durable audit records | Complete | Append-only reconciliation, evidence-transition and repair ledgers. |
| CLI/API integration | Complete | V4 reconciliation, evidence and repair endpoints are integrated with the V3 platform. |
| Dataset validation | Complete | Endpoint range, complete one-edge-per-claim coverage, no endpoint reuse across edges, exact retirement-context coverage, provenance and split integrity checks across declared source groups, scenario families, canonical source URLs and normalized claim text. |
| AI-first annotation and adjudication | Development-corpus review evidence recorded; independent validation pending | Two same-model, non-blind review passes cover all 49 episodes; the original 30 have a provisional consensus file, the 11 Python episodes and eight Terraform episodes have separate AI synthesis records. CI validates coverage and provenance. |

## Algorithm 0.4 hardening

The 0.4 revision includes:

- Corrected tokenization that preserves uppercase acronyms and sentence-initial tokens; this fixed a root cause of low similarity scores and false abstentions.
- Identifier-aware numeric extraction: embedded identifiers such as `PR.DS-3`, `batch/v1beta1` and `AES-256` are distinguished from meaningful version values such as `CSF 1.1` and `TLS 1.2`.
- Clock-time extraction so changes such as `01:00 UTC` to `02:00 UTC` are treated as factual value changes.
- More precise geographic qualifier exclusions for technical phrases such as “in the namespace” and “in the Govern function”.
- Explicit source-change cue handling for supersession and decomposition/split cases.
- Exact shared named-identifier candidate anchors for low-overlap API removal/replacement statements; removal alone is classified as FACTUAL_MODIFICATION, while an explicit replacement cue is classified as SUPERSESSION.
- Conservative no-items/all-items contradiction handling, including explicit versioned contrasts such as the Kubernetes policy/v1beta1 versus policy/v1 empty-selector behavior.
- Vague-duration abstention and qualifier-state precedence.
- Strict finite numeric validation for reconciliation thresholds and ambiguity margins.
- Complete transition-graph validation: every prior/current claim endpoint is covered exactly once, endpoints cannot be reused across separate edges, and retirement context must exactly match withdrawn source indices.
- Source-evidence reconciliation rejects a source document whose workspace differs from the associated reconciliation run.

Heuristic scores remain ranking scores, not calibrated probabilities. The extractor does not resolve every implicit qualifier, entity relation, clause scope or semantic split/merge.

## Evaluation evidence

The latest CI artifact is `axiom-v4-development-evaluations.zip`. Results:

| Dataset | Episodes | AXIOM V4 micro-F1 | AXIOM V4 macro-F1 | Exact episode graph match |
|---|---:|---:|---:|---:|
| Controlled synthetic fixture | 85 | 1.000 | 1.000 | 1.000 |
| Researcher-authored pilot | 20 | 1.000 | 1.000 | 1.000 |
| NIST CSF 1.1-to-2.0 source-derived seed | 4 | 1.000 | 1.000 | 1.000 |
| Kubernetes deprecation source-derived seed | 6 | 1.000 | 1.000 | 1.000 |
| Python 3.12/3.13 source-derived seed | 11 | 1.0000 | 1.0000 | 1.0000 |
| Terraform Kubernetes provider v4.0.0-beta1 seed | 8 | 1.0000 | 1.0000 | 1.0000 |\n| Combined natural-language development corpus | 49 | 1.0000 | 1.0000 | 1.0000 |

The 85-example controlled fixture has 51 development, 17 calibration and 17 test examples, but the evaluator explicitly marks it as a **diagnostic synthetic fixture, not a held-out test result**. The 20 researcher-authored pilot episodes, 10 NIST/Kubernetes source-derived episodes, 11 Python release-history episodes and eight Terraform provider release-note episodes are development-only. The Python and Terraform episodes are AI-assisted provisional labels; they are not independent annotations. Their development scores must not be described as independent generalization performance.

### Controlled-fixture baseline comparison

| Method | Micro-F1 | Macro-F1 | False-paraphrase rate | Qualifier-sensitive recall |
|---|---:|---:|---:|---:|
| Exact normalized | 0.1961 | 0.1313 | 0.000 | 0.000 |
| Fuzzy greedy | 0.2000 | 0.1039 | 1.000 | 0.000 |
| Existing V2 lineage | 0.3684 | 0.3939 | 1.000 | 0.000 |
| Hybrid exact + V2 | 0.3684 | 0.3939 | 1.000 | 0.000 |
| AXIOM V4 | 1.0000 | 1.0000 | 0.000 | 1.000 |

These are results on the same controlled synthetic fixture and must not be interpreted as real-world superiority or generalization.


### Real-provider answer-maintenance experiment harness

A runnable end-to-end experiment harness is now available at `scripts/run_v4_answer_maintenance_experiment.py`. It uses the configured OpenAI-compatible provider to generate a prior answer from prior-version evidence, extracts the prior answer's atomic claims, reconciles those claims against the current source-derived claims with V4, and compares the selective claim set with a separately generated full-regeneration answer. It preserves per-episode raw answers, extracted claims, transition graphs, model identifier, provider host, prompt version and SHA-256 hashes of the input datasets.

Run it with a configured provider:

```bash
export AXIOM_LLM_BASE_URL="https://your-openai-compatible-provider/v1"
export AXIOM_LLM_MODEL="your-model-id"
export AXIOM_LLM_API_KEY="your-key-if-required"
python scripts/run_v4_answer_maintenance_experiment.py --output artifacts/v4-answer-maintenance.json
```

The harness now generates both a V4-selected-evidence answer and a full-regeneration answer through the configured provider, then extracts claims from each for comparison. Both paths make one answer-generation call per evaluated episode; the harness makes no generation-call-savings claim. Exact normalized source-claim coverage remains a surface metric, not semantic entailment, and the V4-selected evidence still uses current source-claim text for changed targets. A real-provider run has **not** yet been completed because provider configuration is absent. Do not report this as a completed end-to-end RAG quality, latency or cost evaluation until provider runs, independent answer-quality assessment and repeatability checks are recorded.

### Answer-maintenance proxy

The separate five-episode source-evolution proxy reports:

| Metric | AXIOM V4 selective |
|---|---:|
| Exact answer match | 1.000 |
| Unaffected-content preservation | 1.000 |
| Changed-claim repair accuracy | 1.000 |
| Unsupported-introduction rate | 0.000 |
| Claims processed (proxy) | 10 |
| Full-regeneration proxy claims processed | 20 |

This is explicitly a synthetic source-evolution proxy, not full LLM-generated RAG regeneration or production end-to-end repair. The simple claim-level fuzzy selective baseline also reaches 100% on all four correctness metrics and processes the same 10 proxy claims. AXIOM therefore shows fewer proxy operations than full regeneration, but no correctness or efficiency advantage over the simple fuzzy selective baseline on this fixture.

### AI-first annotation and adjudication

- Corpus: 49 development episodes (20 researcher-authored, four NIST source-derived, six Kubernetes source-derived, 11 Python and eight Terraform AI-assisted provisional).
- Review passes: `research/v4_ai_annotation_pass_a.jsonl` and `research/v4_ai_annotation_pass_b.jsonl`.
- Agreement: 30/30 exact episode-graph agreement; nominal Cohen's kappa 1.0.
- Adjudication record: `research/v4_ai_annotation_adjudication.json`.

Both passes were produced by the same assistant model in a shared workflow after the model had inspected the repository labels. They are not independent human annotators, statistically independent model samples or blinded evaluation. The original researcher labels remain the dataset labels. Episode p14 carries explicit researcher-supplied retirement context; this does not independently verify the removal event. The 11 Python episodes and eight Terraform provider episodes now also have two recorded pass rows and separate provisional AI adjudication records in `research/v4_ai_annotation_python_adjudication.json` and `research/v4_ai_annotation_terraform_adjudication.json`. `scripts/validate_v4_ai_annotation_records.py` checks complete 49/49 pass coverage, graph agreement, partitioned adjudication coverage and provenance disclosure in CI.

## Public-source provenance and license review

The 29 public-source-derived episodes now carry explicit reuse-review metadata. The source-specific terms and attribution handling are recorded in [AXIOM V4 Dataset Provenance and Source-License Review](AXIOM_V4_DATA_PROVENANCE_AND_LICENSES.md). The NIST general public-information policy, Kubernetes CC BY 4.0, Python PSF License Version 2 and HashiCorp provider MPL-2.0 have been identified. This is not legal advice; page-level third-party markings and final redistribution checks remain required.

## Terraform Kubernetes provider source-derived seed (added 2027-01-02)

`data/v4_terraform_provider_seed.jsonl` adds eight development-only episodes from the HashiCorp Kubernetes Terraform provider v4.0.0-beta1 release notes. They cover provider state rollback, HPA default semantics, removal of the beta2 resource, null metadata values, PriorityClass range validation, Role name/generate_name validation, IngressClass state consolidation and block-to-object schema changes. All eight labels are `ai_assisted_provisional`; the same-model, retrospective, non-blind review passes and separate provisional synthesis record are retained. This is internal consistency evidence only. The source-specific license/reuse review is documented in `docs/AXIOM_V4_DATA_PROVENANCE_AND_LICENSES.md`; final redistribution checks remain outstanding. CI validates and evaluates this seed separately; scores must be treated as development-label diagnostics.

## CI and reproducibility

The latest full CI workflows for head commit `5c67679ea554d0c19a10b6a54ed070494c448ebd` passed:

- [Push workflow #1007](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53286560249) — **passed; 260 tests passed, 1 warning**.
- [PR workflow #1008](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53286564361) — **passed; full workflow, including Docker image build and combined 49-episode evaluation**.

The optional provider-backed answer-maintenance steps were skipped in both workflows because the provider configuration is absent.
- [Earlier push workflow #853](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53275928402) — **passed; 251 tests passed, 1 warning**.
- [Earlier push workflow #843](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53275237271) — **passed; 251 tests passed, 1 warning**.
- [Earlier PR workflow #72753434](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53272753434)
- [Earlier push workflow #72747412](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53272747412)

Recorded checks include Python compile, 260-test suite, demo workflow, reference evaluation, V2 benchmark, V4 benchmark generation/evaluation, researcher/NIST/Kubernetes/Python/Terraform dataset validation and evaluation, combined 49-episode natural-language evaluation (1.0000 micro-F1, macro-F1 and exact graph match on development labels), V3 performance smoke and source-evolution evaluations, PostgreSQL backup/restore, Docker Compose configuration and Docker image build.

The single pytest warning is from the installed Starlette TestClient integration: use of `httpx` with `starlette.testclient` is deprecated and the upstream message recommends `httpx2`. It is not a V4 test failure.


## Python release-history source-derived seed (added 2027-01-02)

A new 11-episode dataset, `data/v4_python_source_seed.jsonl`, covers official Python 3.12 and 3.13 release-history transitions: `distutils`, `asynchat`, `asyncore`, `imp`, `configparser` API removals, PEP 594 module removals, `2to3`/`lib2to3`, `tkinter.tix`, `locale.resetlocale`, and legacy `typing` namespaces. The sources are the official Python documentation pages for [Python 3.12](https://docs.python.org/3.12/whatsnew/3.12.html) and [Python 3.13](https://docs.python.org/3.13/whatsnew/3.13.html).

These 11 labels remain explicitly marked `ai_assisted_provisional`. They now have two recorded same-model review passes and a separate AI adjudication synthesis record. This review was retrospective and non-blind: the assistant had already seen the source rows and existing labels. It is not independent human annotation, cross-model agreement or ground truth. The initial CI evaluation exposed low-overlap API-removal matching errors. The algorithm was corrected to use exact shared named-identifier anchors only when an explicit removal/replacement cue exists, preserve explicit replacement evidence when clause-scope warnings are present, and avoid generic-word anchors. Removal-only changes map to FACTUAL_MODIFICATION; explicit replacement cues map to SUPERSESSION. The revised CI evaluation reports **1.0000 micro-F1, 1.0000 macro-F1 and 1.0000 exact episode-graph match across all 11 Python episodes**. These remain provisional development-label scores, not independent gold truth or held-out generalization evidence.

## Research-validity limitations and remaining work

1. **No sealed natural-language test set.** All 49 labelled episodes remain development-only; the 600-episode collection target in the benchmark protocol has not been reached.
2. **No independent model-family annotation.** Same-model retrospective AI agreement is an internal consistency check only. Human annotators are not a project prerequisite; AI-assisted labels remain provisional.
3. **No full end-to-end RAG regeneration experiment.** The answer-maintenance result is a synthetic proxy.
4. **No calibrated probability scores.** Thresholds are deterministic heuristic configuration; the output score is not a probability.
5. **Heuristic semantic extraction.** Implicit scope, condition, entity relation, clause-scoped polarity/modality and structural split/merge still need broader testing.
6. **Prior-art comparison remains bounded, not exhaustive.** VersionRAG, EvoLog and recent persistent-memory repair work are close adjacent systems; direct code-level comparison is required before publication claims.
7. **Independent reproduction remains desirable.** CI runs in a clean hosted environment, but that is not an external independent research reproduction.

## Closeout decision

**Engineering implementation and regression closeout: complete for algorithm 0.4.**  
**Research validation: provisional, not publication-ready.**

Do not reopen or modify V1–V3 as part of V4 closeout. Do not merge or close PR #3, remove its draft status, force-push, or create a release tag without explicit authorization. Keep the current V4 implementation additive and preserve all source, answer, evidence and audit history.


## Dataset audit manifest expansion (2027-01-02)

The V4 dataset validator and content-addressed manifest now report source-group counts, canonical source-URL counts and unique normalized claim counts separately for development, calibration and test partitions, plus corpus-wide unique source-group and source-URL totals. These are structural audit counts: they make the composition and declared split separation visible in generated manifests, but do not prove semantic independence, source correctness, annotation quality or held-out generalization. Empty partitions are reported explicitly as zero rather than omitted.


## Source-disjoint OpenSSL evaluation seed (2027-01-02)

`data/v4_openssl_source_disjoint_test.jsonl` adds six provisional test-partition episodes derived from the official OpenSSL 3.0 Migration Guide. The seed covers low-level API deprecation, legacy-provider availability, FIPS-provider default state, engine-to-provider migration guidance, version-number format and license transition. All six are marked `ai_assisted_provisional`; they are not independently adjudicated gold labels. The test source group and source URL are distinct from the existing 49-episode development corpus. A regression test now validates the combined 55-episode corpus with split-disjointness enforcement, including source-group, source-URL and normalized-claim overlap checks. This establishes structural source separation for the declared source group and URL, not semantic independence or independent label correctness. The OpenSSL episodes still require manual source-by-source factual review and a separate model-family review before being treated as a sealed research test set.


## Combined source-disjoint test evaluation (2027-01-02)

The six-episode OpenSSL seed and five-episode IETF HTTP caching seed are now evaluated together as an 11-episode test-only corpus. CI validates the combined corpus independently and validates it again when concatenated with the 49-episode development corpus, so declared source-group, source-URL, scenario-family and normalized-claim overlap checks are exercised across the full 60-episode set. The combined evaluation emits per-example predictions and per-method metrics for the 11 test episodes. These metrics remain diagnostic because the labels are AI-assisted provisional and not independently adjudicated. Passing structural validation and CI is not evidence of semantic source independence or label correctness.


## Source-disjoint evaluation error analysis

The 11-episode OpenSSL/RFC 9111 source-disjoint seed has been evaluated as a diagnostic. Its current V4 exact graph match is 1/11, micro-F1 0.0769 and macro-F1 0.0476 against AI-assisted provisional labels. The evaluation exposed RFC document identifiers being extracted as numeric claim qualifiers, low candidate recall for several paraphrased technical claims, unresolved clause-scope cases and relation-taxonomy disagreements. These findings are documented in [AXIOM V4 source-disjoint error analysis](AXIOM_V4_SOURCE_DISJOINT_ERROR_ANALYSIS.md). The result is not a held-out generalization claim; the labels are not independent gold truth. Do not tune the system or relabel examples solely to improve this score.

The post-fix CI artifact for the 11-episode source-disjoint test seed was inspected after the RFC identifier correction. It reports 1/11 exact graph matches, micro-F1 0.0769, macro-F1 0.0625 and false-paraphrase rate 1.0000 against AI-assisted provisional labels. RFC numbers are no longer extracted as numeric claim qualifiers, but the overall diagnostic remains weak and does not establish generalization or superiority. See [the corrected source-disjoint error analysis](AXIOM_V4_SOURCE_DISJOINT_ERROR_ANALYSIS.md). Latest passing CI: [push #1075](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53307175735) and [PR #1076](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53307178943).


## Normative-requirement correction and final CI snapshot (2027-01-02)

The RFC 9111 Location/Content-Location invalidation transition is now explicitly classified as `POLARITY_OR_MODALITY_CHANGE`: the prior requirement to invalidate is removed while invalidation remains permitted. A focused regression test covers the exact source-derived pair.

The corrected CI artifact from push workflow #1082 reports, on the 11-episode provisional source-disjoint test seed: exact graph match 2/11 (18.18%), micro-F1 0.1538, macro-F1 0.1875, false-paraphrase rate 1.0000, qualifier-sensitive recall 0.2000, and split/merge recall 0.0000. This is an improvement over the prior 1/11 exact match and 0.0769 micro-F1, but remains a weak diagnostic; ten episode graphs still disagree with provisional labels. The seed is not independent gold and these metrics are not generalization evidence.

Latest CI for the correction:
- [Push workflow #1082](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53308310252) — passed.
- [PR workflow #1083](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53308315746) — passed.

**V4 engineering closeout:** algorithm 0.4 and the current regression suite are CI-verified. **V4 research closeout:** explicitly provisional, not publication-ready. The 600-episode collection target, independent model-family review, larger source-disjoint AI-adjudicated holdout, real-provider answer-maintenance run, fair broader baselines and external reproduction remain incomplete. These are evidence limitations, not hidden completed tasks. Freeze the current implementation rather than continuing to tune against the provisional 11-case seed. V5 can begin as a separate version after this V4 engineering freeze; preserve V4 and do not represent the research limitations as resolved.


## PostgreSQL source-disjoint test expansion (2027-01-02)

`data/v4_postgresql_source_disjoint_test.jsonl` adds five AI-assisted provisional episodes from PostgreSQL 16-to-17 versioned documentation. The cases cover removal of `old_snapshot_threshold`, changed superuser-status timing for `SET SESSION AUTHORIZATION`, renamed `pg_stat_statements` timing columns, WAL filename boundary semantics and removal of redundant `pg_stat_bgwriter` fields. The prior `old_snapshot_threshold` behavior is directly supported by PostgreSQL 16 resource-configuration documentation; the current removal and compatibility descriptions are grounded in PostgreSQL 17 migration notes. Each episode retains versioned source URLs and section locators.

The PostgreSQL source group is separate from the 49-episode development corpus and the existing OpenSSL/IETF source groups. The combined provisional source-disjoint test corpus therefore increases from 11 to 16 episodes across three source groups. The dataset remains diagnostic: all five new labels are `ai_assisted_provisional`, source facts and relation labels still require independent review, and no score from this seed is evidence of generalization. The new CI steps validate and evaluate the PostgreSQL seed, include it in the combined test-only corpus and check structural disjointness against the 49-episode development corpus. No algorithm threshold or behavior was changed to fit these provisional labels.

Source provenance and reuse notes are recorded in [AXIOM V4 Dataset Provenance and Source-License Review](AXIOM_V4_DATA_PROVENANCE_AND_LICENSES.md).


## PostgreSQL and expanded 16-episode source-disjoint evaluation (2027-01-02)

The latest full CI artifact from head `a75ed5a5200aba28e39acf8db091a0edd674e374` was inspected. It contains separate PostgreSQL and combined source-disjoint evaluation reports.

The five-episode PostgreSQL 16-to-17 seed reports the following AXIOM V4 diagnostic metrics against its AI-assisted provisional labels:

| Metric | Result |
|---|---:|
| Exact episode graph match | 3/5 (0.6000) |
| Micro precision | 0.6000 |
| Micro recall | 0.6000 |
| Micro-F1 | 0.6000 |
| Macro-F1 | 0.2500 |
| Qualifier-sensitive recall | 0.6000 |
| False-paraphrase rate | 1.0000 |
| Split recall | 0.0000 |
| Merge recall | 0.0000 |

The two mismatches are diagnostically distinct: removal of `old_snapshot_threshold` was classified INCONCLUSIVE rather than FACTUAL_MODIFICATION; the `pg_stat_statements` timing-column rename was classified PARAPHRASE rather than FACTUAL_MODIFICATION. Three other episode graphs matched. The false-paraphrase rate remains 1.0 under the evaluator's definition, so the 0.60 micro-F1 must not be read as broad reliability.

Across all 16 source-disjoint episodes (six OpenSSL, five IETF and five PostgreSQL), AXIOM V4 reports **5/16 exact episode-graph matches (0.3125), micro-precision 0.2500, micro-recall 0.3125, micro-F1 0.2778, macro-F1 0.1667, qualifier-sensitive recall 0.3333, false-paraphrase rate 1.0000, split recall 0.0000 and merge recall 0.0000**. The exact graph matches are the OpenSSL low-level deprecation case, the RFC 9111 invalidation-modality case, and three PostgreSQL cases (session-authorization semantics, WAL filename boundary semantics and pg_stat_bgwriter field removal).

This is not a valid sealed-test or generalization result: all 16 labels are AI-assisted provisional, and the source-disjoint corpus is small. It is nevertheless a material diagnostic warning. The PostgreSQL group alone is substantially easier for the current heuristic than the combined OpenSSL/IETF/PostgreSQL set, while the combined error profile remains weak. The baseline methods scored zero micro-F1 on this particular 16-episode seed; that does not establish meaningful superiority because the sample is tiny and labels are provisional.

**Decision:** do not tune thresholds or rewrite labels to improve these numbers. Preserve this evaluation as an error-analysis snapshot. The next engineering/research task is source-by-source verification of the 16 episode pairs and relation labels, followed by a genuinely independent model-family review with the current predictions hidden from the reviewer. Keep provisional status until that review is completed. Split/merge behavior remains untested by this seed.

Latest full CI for this artifact:
- [Push workflow #1099](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53310257342) — passed.
- [PR workflow #1100](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53310263390) — passed.
- The older runs [#1098 cancelled](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53310249061) and [push #1098 cancelled](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53310243888) were superseded by the newer successful runs.


## First-pass source audit of the 16-episode test corpus (2027-01-02)

A source-by-source review was completed against the cited official OpenSSL 3.0 Migration Guide, RFC 7234, RFC 9111, PostgreSQL 17 Release Notes and the PostgreSQL 16 predecessor documentation cited by the dataset. The audit records source support and wording fidelity for all 16 rows in [AXIOM V4 Source-disjoint Episode Source Audit](AXIOM_V4_SOURCE_DISJOINT_SOURCE_AUDIT.md). The paraphrased transitions are traceable to the cited primary sources; this is not independent label adjudication and all relation labels remain `ai_assisted_provisional`.

Two precision corrections were applied to the data:
- The PostgreSQL 17 `old_snapshot_threshold` episode now states that PostgreSQL 17 removes the server setting that previously enabled the described behavior, rather than asserting a broader removal of every underlying snapshot-age mechanism.
- The RFC no-store episode now explicitly contrasts RFC 7234's existing storage/volatile-removal requirements with RFC 9111's additional prohibition on using the response to satisfy another request.

The audit also records caveats for the FIPS-provider, legacy-engine and public/no-store episodes so that the paraphrases are not interpreted more broadly than their specifications. The source audit does not turn provisional labels into gold truth. A separate model-family review with predictions and existing labels hidden remains outstanding; same-model retrospective review is not independent validation.

The dataset wording changes are in commits `492b611d354f7739e7123db1ebd9018822317b06` and `a787f3e85eeb1575cfa28adaa2fd1fe644e09efa`. The resulting head, `07dd77ea5b2ddd1b58fde904ed7eb0c672fda578`, was subsequently verified by both full workflows: [push #1109](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53313509952) and [PR #1110](https://github.com/trilochan-prabakar/AXIOM/actions/runs/53313516153). Both completed successfully, including the V4 dataset validation/evaluation steps and Docker build. The optional provider-backed answer-maintenance experiment was skipped because provider configuration was absent; it remains outstanding.
