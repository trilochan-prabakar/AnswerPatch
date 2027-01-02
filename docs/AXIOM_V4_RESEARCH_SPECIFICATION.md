# AXIOM V4 — Authoritative Research Specification

**Official title:** Qualifier-Sensitive Claim-Lineage Reconciliation for Persistent RAG Answers under Source Evolution  
**Project:** AXIOM V4  
**Status:** Research direction locked; algorithm 0.4 is implemented and engineering CI passes. Research validity remains provisional because current natural-language labels are development-only.

## 1. Abstract

Retrieval-Augmented Generation (RAG) systems produce answers from source documents that may subsequently evolve. Persistent answers therefore require more than textual change detection or full regeneration. A maintenance system must determine whether a new claim is the same proposition expressed differently, a qualified refinement, a factual modification, a contradiction, a superseding statement, or a structural transformation involving multiple claims. It must distinguish a persistent claim lineage from a proposition version, an answer occurrence, and the evidence that supported that proposition at a particular source version.

AXIOM investigates qualifier-sensitive claim-lineage reconciliation for persistent RAG answers under source evolution. The system represents claims with typed qualifier information, reconciles successive claim sets, records multi-endpoint lineage transitions, tracks evidence across source versions, and selectively revalidates and repairs affected answer content. The method is intended to distinguish wording changes from changes to factual values, units, time, geography, scope, conditions, polarity and modality, while supporting split, merge, contradiction, supersession, withdrawal and abstention. Its effectiveness must be demonstrated against meaningful baselines using controlled and independently adjudicated experiments. The contribution is not established merely by implementing the architecture.

## 2. Problem statement

Given successive versions of a persistent RAG answer and the evolving source evidence associated with those answers, reconcile claim lineages while distinguishing surface-form variation from proposition-level change, preserving evidence provenance and supporting selective revalidation and repair.

Text similarity alone is insufficient: numeric values can change while wording remains almost identical; paraphrases can have low lexical overlap; and highly similar sentences can differ in a critical qualifier. One-to-one matching cannot faithfully represent claim splitting or merging.

## 3. Motivation

- Persistent answers can become stale after their sources change.
- Full regeneration can be costly and may unnecessarily rewrite correct content.
- Exact identity misses paraphrases and refinements.
- Fuzzy and embedding similarity can equate propositions that differ in value, scope or polarity.
- NLI and LLM judges require calibration, cost controls and uncertainty handling.
- Evidence provenance must remain tied to the exact source version.
- Structural transformations require multi-endpoint lineage records.

## 4. Research gap and positioning

Prior work already covers claim extraction, provenance graphs, source versioning, semantic comparison, dependency tracking, source revocation, selective repair and persistent answer history. AXIOM does not claim these components as individually novel.

The research gap under investigation is narrower: whether a structured, qualifier-sensitive reconciliation method improves claim identity and transition decisions across persistent RAG answer versions, particularly under factual and qualifier changes, polarity changes, contradiction, supersession, splitting, merging and evidence evolution. This is a testable hypothesis, not a claim that no related work exists. Reassess the gap if primary-source verification identifies a direct equivalent.

## 5. Research question and hypotheses

**Primary question:** Can a qualifier-sensitive claim-lineage reconciliation method distinguish wording changes from factual changes and structural claim transformations across successive RAG answer versions, while preserving evidence provenance and enabling reliable selective revalidation?

Subquestions:
1. Does qualifier-aware representation reduce false paraphrase decisions relative to exact, fuzzy and embedding matching?
2. Does it improve detection of numeric, unit, temporal, geographic, scope, conditional, polarity and modality changes?
3. Can it identify split and merge transitions without forcing one-to-one identity?
4. Does explicit abstention reduce incorrect lineage assignments on ambiguous cases?
5. Does evidence-lineage reconciliation identify stale support after source passages change or disappear?
6. Can selective maintenance preserve unaffected answer content while reducing work relative to full regeneration?
7. What accuracy, calibration, latency and token costs are introduced?

Hypotheses:
- H1: qualifier-sensitive reconciliation reduces false paraphrase rate on qualifier-changing examples compared with similarity-only baselines.
- H2: typed transition handling improves macro-F1 on factual, polarity, contradiction, split and merge categories.
- H3: calibrated abstention improves precision on ambiguous cases, potentially at the cost of recall.
- H4: evidence-version transitions improve stale-evidence detection.
- H5: selective repair preserves unaffected content and requires fewer claim operations than full regeneration.

All hypotheses remain unproven until experiments are completed.

## 6. Scope and non-goals

**In scope:** persistent RAG answer versions; atomic factual claims; typed proposition and qualifier representation; lineage identity distinct from wording and proposition version; successive-version reconciliation; one-to-one and multi-endpoint transitions; source-version and evidence-passage lineage; AND/OR support; selective revalidation; evidence-grounded repair; persistent audit history.

**Non-goals:** replacing the underlying RAG stack; perfect parsing of all natural language; autonomous repair without approval; treating an LLM judge as ground truth; claiming novelty for provenance, extraction, versioning or selective repair in isolation; global first-ever claims; multilingual generalization unless separately benchmarked; adding learned components merely for appearance.

## 7. Formal definitions

Let a persistent answer consist of a sequence of answer versions (A_1,ldots,A_t), each containing zero or more claim occurrences.

- **Claim lineage ID (L):** persistent identifier for hypothesized proposition continuity. A lineage may contain multiple proposition versions; it is not a surface-text hash.
- **Claim version ID (V):** identifier for one proposition representation at a particular point in a lineage. Material factual or qualifier changes create a new version.
- **Claim occurrence ID (O):** identifier for one occurrence in one answer version, preserving exact wording and offsets. Multiple occurrences may reference one proposition version.
- **Proposition representation (P):** subject, predicate, object/asserted value, entity references, polarity, modality, typed qualifiers, conditions, original text, extraction method and uncertainty. Unknown fields remain unknown; they are not fabricated.
- **Qualifier set (Q):** typed constraints such as numeric value, unit, temporal scope, geographic scope, quantifier/scope, condition and domain-specific constraints, with source span and extraction method.
- **Qualifier assessment:** OBSERVED, EXPLICITLY_ABSENT or UNASSESSED. UNASSESSED is never silently treated as EXPLICITLY_ABSENT.
- **Evidence passage ID (E):** persistent passage identifier with source ID, source-version ID, offsets, content hash and text.
- **Source version ID (S):** immutable identifier for one version of a source document.
- **Answer version ID (A):** immutable identifier for one answer text version, with parent-version relationship where applicable.
- **Claim transition (T):** typed relation between one or more prior and current claim versions; it may be one-to-one, one-to-many, many-to-one or have an absent endpoint.
- **Claim support state:** SUPPORTED, UNSUPPORTED, INCONCLUSIVE, STALE or CONTRADICTED, evaluated from versioned evidence relationships.
- **Reconciliation confidence:** method-specific candidate score, not automatically a calibrated probability.
- **Reconciliation abstention:** explicit refusal to assign lineage when evidence is insufficient or competing candidates are too close.

## 8. Claim transition taxonomy

Canonical labels:
1. UNCHANGED — proposition and relevant qualifiers remain stable.
2. PARAPHRASE — wording changes while proposition meaning remains stable.
3. REFINEMENT — proposition becomes more specific without contradicting its prior meaning.
4. QUALIFICATION — a material qualifier is added, removed or changed.
5. FACTUAL_MODIFICATION — asserted value, entity, relation or factual attribute changes.
6. POLARITY_OR_MODALITY_CHANGE — negation, polarity or modality changes.
7. CONTRADICTION — propositions cannot both be true under the same scope and conditions.
8. SUPERSESSION — a later proposition replaces an earlier proposition in context.
9. SPLIT — one prior proposition maps to multiple current propositions.
10. MERGE — multiple prior propositions map to one current proposition.
11. WITHDRAWAL — explicit retirement evidence establishes that the prior proposition has been removed from the current state; absence from the current claim set alone is INCONCLUSIVE.
12. NEW — current proposition has no prior lineage.
13. INCONCLUSIVE — available information does not justify a safe assignment.

Internal subtypes may exist, but the mapping to this canonical taxonomy must be frozen before held-out evaluation.

## 9. Proposed reconciliation algorithm requirements

1. Extract conservative claim spans and typed qualifier cues; preserve original text and offsets.
2. Generate candidates using normalized identity, content-token overlap, sequence similarity, qualifier compatibility, polarity/modality and entity/scope cues.
3. Treat similarity as candidate evidence, never authoritative identity.
4. Classify qualifier changes before accepting a similarity-based paraphrase. A high lexical score must not override a material qualifier difference.
5. Use global matching for one-to-one assignments. Detect split and merge separately using multi-endpoint evidence; do not force them into one-to-one links.
6. Abstain when the best candidate is below a calibrated threshold, alternatives are within the ambiguity margin, qualifier extraction or operator scope is unresolved, or evidence conflicts. Treat omission from a later answer as INCONCLUSIVE unless explicit retirement evidence is supplied for the prior claim.
7. Preserve lineage identity only when proposition continuity is supported. Create new proposition versions for material changes and new lineages for genuinely new or structurally transformed targets where identity cannot safely be inherited.
8. Preserve every transition and rationale.

The current method is a deterministic heuristic prototype. It does not fully parse subject, predicate, object, implicit scope, all temporal/geographic expressions or domain-specific conditions. These limits must be measured.

## 10. Evidence model

The graph connects source documents, source versions, evidence passages, claim lineages, claim versions, occurrences, answer versions, evidence groups, validations and source-passage transitions.

- **AND support:** every required member must be currently supported. A stale, contradicted or unvalidated required member prevents full support.
- **OR support:** at least one independently sufficient member can support the claim. A stale alternative does not invalidate another current alternative.

When a passage changes or is withdrawn: record its source-version transition; mark old validation stale where appropriate; preserve old evidence and validation history; never assume a replacement supports the same claim; require fresh validation before replacement evidence is used. Evidence replacement is not evidence continuity.

## 11. System architecture

1. Source Version Manager — ingests documents, assigns source/version IDs and identifies changed passages.
2. Atomic Claim Extraction — extracts claims and preserves qualifiers and source references.
3. Claim Representation — builds structured propositions with uncertainty.
4. Qualifier-Sensitive Claim-Lineage Reconciliation — primary research module.
5. Versioned Claim-Evidence Graph — stores provenance and AND/OR support.
6. Selective Revalidation Engine — identifies affected claims and recalculates support.
7. Evidence-Grounded Answer Repair — proposes and commits supported repairs while preserving unaffected content.
8. Persistent History and Audit — records source changes, decisions, abstentions, validations and repairs.

## 12. Intended research contributions

- C1 — Claim-lineage representation separating lineage, proposition version and answer occurrence.
- C2 — Qualifier-sensitive reconciliation distinguishing paraphrase, factual/qualifier change, contradiction and structural transformations.
- C3 — Evidence-lineage reconciliation across source versions with explicit support-state updates.
- C4 — Controlled and independently adjudicated claim-lineage benchmark.
- C5 — Persistent RAG answer-maintenance prototype with selective revalidation and repair.

These are intended contributions, not automatically validated contributions.

## 13. Benchmark methodology

Cover exact and syntactic paraphrases; semantic paraphrases; numeric/unit changes; temporal/geographic changes; scope expansion/restriction; conditional changes; polarity/modality; contradiction/supersession; split/merge/replacement/withdrawal/new claims; evidence modification/replacement/withdrawal; AND/OR support; sequential source and answer versions; ambiguous and adversarial negatives.

Each item must include prior/current claims, source-version context, typed ground truth, evidence links, annotation rationale and ambiguity status. WITHDRAWAL items must carry explicit retirement context and its provenance; claim-set absence alone cannot support a withdrawal label. Define annotation guidelines and adjudicate ambiguous cases independently where practical. Keep training/calibration/test separate by source and template family where feasible; never tune thresholds on held-out test.

The current 85-item template fixture is a regression/development dataset only. Its service-entity splits reuse template families, so its split metrics are diagnostic, not leakage-resistant held-out generalization evidence.

## 14. Baselines

Required comparisons:
1. Exact normalized matching.
2. Fuzzy text matching.
3. Embedding similarity.
4. NLI-based semantic matching.
5. LLM-as-judge reconciliation.
6. Hybrid established matcher.
7. Full-answer regeneration.
8. Claim-level selective repair without proposed lineage.

Use identical inputs and conditions. Record model identifiers, versions, thresholds, calibration, prompts, costs and deviations. Do not weaken baselines.

## 15. Evaluation metrics

- **Lineage:** precision, recall, F1, macro-F1, transition accuracy.
- **Qualifier sensitivity:** numeric/unit/temporal/geographic/scope/conditional/polarity detection; false-paraphrase and false-factual-change rates.
- **Structural:** split/merge precision, recall and F1; contradiction and supersession detection.
- **Evidence:** link correctness, support precision/recall, stale-evidence detection, unsupported-claim detection.
- **Maintenance:** repair correctness, false invalidation, unaffected-content preservation, unsupported-content introduction, answer consistency.
- **Efficiency:** runtime, token consumption, reconciliation/revalidation/repair cost and comparison with full regeneration.

Report confidence intervals, statistical tests where appropriate, per-category results, calibration and failure cases.

## 16. Experimental questions

1. Does qualifier-sensitive reconciliation outperform exact and fuzzy matching?
2. Does it distinguish paraphrase from factual modification?
3. How does it perform on numeric, unit, temporal, geographic and conditional changes?
4. Can it recognize split and merge?
5. Does abstention reduce false lineage assignments?
6. Does it reduce false invalidation?
7. Does it preserve unaffected answer content?
8. Does it maintain evidence integrity across successive source versions?
9. Does it reduce unnecessary regeneration?
10. What are its operational costs?

## 17. Related-work positioning

The broad problem of maintaining knowledge as sources evolve is established prior art. AXIOM must not claim novelty for source versioning, provenance graphs, stale-memory detection, selective repair or version-aware retrieval in isolation.

The current closest-work map includes:

- **ERASE** — Language Modeling with Editable External Knowledge, Findings of NAACL 2025, https://aclanthology.org/2025.findings-naacl.168/. It edits related stored facts when new documents arrive and evaluates evolving QA with CLARK.
- **VersionRAG** — Version-Aware Retrieval-Augmented Generation for Evolving Documents, Findings of EACL 2027 (to appear), https://arxiv.org/abs/2510.08109; released code at https://github.com/danielhuwiler/versionrag. It models document/version/content/change nodes and performs version-aware RAG.
- **EvoLog** — Tracking Knowledge Evolution with Logs for Retrieval-Augmented Generation, arXiv:2612.30707, https://arxiv.org/abs/2612.30707. It records Add/Replace/Delete/Restore operations, tracks source-version state and constrains retrieval by source applicability.
- **When Does a Memory Descendant Need Repair?** — arXiv:2611.35443, https://arxiv.org/abs/2611.35443. It distinguishes structural lineage from material-support provenance and studies stale-state repair in persistent agent memory.
- **From Faulty Memories to Corrected Actions** — arXiv:2608.10502, https://arxiv.org/abs/2608.10502. It builds memory-to-action dependency graphs, checks independent support and selectively replays affected execution.
- **MHG-Mem** — Remembering Through Change: Provenance-Preserving Hypergraph Memory for Multimodal Agents, arXiv:2610.29995, https://arxiv.org/abs/2610.29995. It models entity-state evolution and provenance to original visual evidence.
- **Respecting Temporal-Causal Consistency — Entity-Event RAG**, EACL 2026, https://aclanthology.org/2026.eacl-long.90/, relevant to temporal and causal consistency in narrative RAG.
- **Structural Alignment as the Basis to Improve Significant Change Detection in Versioned Sentences**, https://aclanthology.org/U15-1.pdf, relevant to semantic change detection in versioned text.
- **Lewis et al., Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks**, NeurIPS 2020, https://proceedings.neurips.cc/paper_files/paper/2020/file/6b493230205f780e1bc26945df7481e5-Paper.pdf, foundational RAG work that already identifies provenance and knowledge updating as open challenges.

The defensible AXIOM V4 scope is qualifier-sensitive reconciliation of successive persistent RAG answer claims, with claim lineage separated from proposition version and answer occurrence, a transition taxonomy including split/merge, and version-specific evidence-support correspondence. This is a scoped contribution hypothesis, not proof that neighboring systems lack equivalent features. The full source-verified map and comparison matrix are maintained in `docs/AXIOM_V4_RELATED_WORK_AUDIT.md`.

Do not claim a global first. Direct code-level comparison against VersionRAG, EvoLog, *When Does a Memory Descendant Need Repair?* and *From Faulty Memories to Corrected Actions* remains required before final publication claims. Verify peer-reviewed papers, preprints, repositories and projects as distinct evidence classes.


## 18. Implementation roadmap

1. Research specification.
2. Architecture and formal model.
3. Benchmark and ground truth.
4. Baseline implementations.
5. Proposed reconciliation method.
6. Evidence and lineage integration.
7. Selective revalidation.
8. Answer repair.
9. Integration and regression.
10. Experimental evaluation.
11. Independent reproduction.
12. Research closeout.

Add substages only when technically necessary.

## 19. Success criteria and limitations

Success requires better held-out lineage/transition metrics than meaningful baselines on target categories; acceptably low false-paraphrase and false-invalidation rates; correct split/merge and evidence-withdrawal behavior on independently adjudicated examples; useful calibrated abstention; evidence-grounded repair that preserves unaffected content; measured efficiency against fair baselines; and clean reproducibility.

Do not invent numeric targets before calibration. Preregister targets and statistical tests before held-out evaluation. Limitations include imperfect extraction, implicit qualifier interpretation, domain shift, source ambiguity, NLI calibration, LLM-judge variability, synthetic-data bias, annotation disagreement and incomplete source evidence.

## 20. Research integrity and change control

- Do not manufacture novelty, citations or results.
- Do not describe planned functionality as implemented or implemented functionality as validated.
- Reassess related work if a direct equivalent is found.
- Keep V1–V3 stable; do not introduce V5.
- Do not merge pull requests, force-push or make irreversible Git changes without explicit authorization.
- Freeze method/configuration before held-out experiments.
- Report negative results and failure cases.

**Authoritative research direction:** Qualifier-Sensitive Claim-Lineage Reconciliation for Persistent RAG Answers under Source Evolution. The topic is locked; the method and its effectiveness remain subject to reproducible validation.


## 21. Current implementation and evaluation status (2027-01-02)

The current implementation is `axiom-v4-qualifier-sensitive-heuristic-0.4`. Engineering implementation and regression closeout pass. The latest full CI run recorded 250 passing tests and one upstream Starlette TestClient deprecation warning; Docker Compose validation and image build also passed.

Current development evaluations report 100% transition-edge micro/macro F1 and exact episode-graph match on the 85-example controlled synthetic fixture, 20 researcher-authored pilot episodes, four NIST source-derived episodes and six Kubernetes source-derived episodes. The separate five-episode synthetic answer-maintenance proxy reports 100% exact answer match, unaffected-content preservation and changed-claim repair accuracy, with zero unsupported introductions. These results are recorded in `docs/AXIOM_V4_IMPLEMENTATION_STATUS.md` and the CI evaluation artifact.

The 49 natural-language episodes remain development-only: 30 researcher-labelled pilot/source cases, 11 Python source-derived AI-assisted provisional cases and eight Terraform provider release-note AI-assisted provisional cases. Two same-model, retrospective non-blind AI review passes cover all 49 episode graphs; these are internal consistency records, not independent model-family agreement or ground truth. Human annotators are not a project prerequisite. The 85-example fixture's test partition is diagnostic synthetic data, not a sealed natural-language test. A provider-backed answer-maintenance harness is implemented and regression-tested, but no real-provider run has been recorded. The 600-episode collection target (49/600), source-disjoint AI-adjudicated natural-language test, completed provider-backed answer-maintenance evaluation and external reproduction remain outstanding. The simple claim-level fuzzy selective baseline ties AXIOM on all five maintenance-proxy cases and processes the same number of claims; no advantage over that baseline is demonstrated. Accordingly, the architecture is implemented and regression-validated, but the research hypotheses in this specification remain provisional.
