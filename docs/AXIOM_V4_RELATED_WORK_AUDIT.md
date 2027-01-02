# AXIOM V4 — Related-Work and Scope Audit

**Audit date:** 2027-01-02  
**Status:** Updated source-verified adjacent-work map; not an exhaustive systematic review.  
**Purpose:** Bound AXIOM V4's contribution against work on evolving documents, persistent memory, provenance and selective repair.

## Executive finding

The broad problem of maintaining answers or persistent knowledge as sources change is established prior art. AXIOM V4 must not claim novelty for source versioning, provenance graphs, stale-memory detection, selective repair, or version-aware retrieval in isolation.

The closest overlaps now include:

- **VersionRAG**, accepted for Findings of EACL 2027, which models document/version/change lineage and performs version-aware RAG.
- **EvoLog**, which records source Add/Replace/Delete/Restore operations and constrains retrieval by source-version applicability.
- **When Does a Memory Descendant Need Repair?**, which studies structural lineage versus material-support provenance and stale-state repair in persistent agent memory.
- **From Faulty Memories to Corrected Actions**, which builds memory-to-action dependency graphs, checks independent support, and selectively replays affected execution.

These works substantially overlap AXIOM's motivation and parts of its architecture. The defensible AXIOM V4 scope is narrower: **qualifier-sensitive reconciliation of successive claims in persistent RAG answers**, with explicit separation of claim lineage, proposition version and answer occurrence; a transition taxonomy including split/merge; and version-specific evidence-support correspondence for selective revalidation. Whether that combination is sufficiently distinct must be established by direct feature-level comparison against the closest released artifacts. This document does not assert a universal “first” claim.

## Primary and closely related work reviewed

### 1. ERASE — Language Modeling with Editable External Knowledge

- Authors: Belinda Z. Li, Emmy Liu, Alexis Ross, Abbas Zeitoun, Graham Neubig and Jacob Andreas.
- Venue: Findings of NAACL 2025.
- Paper: https://aclanthology.org/2025.findings-naacl.168/

ERASE updates external knowledge at document acquisition time by locating related stored facts and deciding whether to keep, edit or delete them. It evaluates evolving factual QA on CLARK-News and CLARK-Conversations. This is direct prior art for fact-level knowledge editing and answer maintenance as external documents change. AXIOM must not present editable knowledge, fact updates or source-grounded QA as novel. The narrower distinction to test is whether AXIOM's persistent answer-claim model and qualifier-sensitive transition graph add a separate reconciliation layer beyond fact-store editing.

### 2. VersionRAG — Version-Aware Retrieval-Augmented Generation for Evolving Documents

- Authors: Linus Stuhlmann, Kajaluxan Mathitharan, Daniel Huwiler, Kurt Stockinger and Jonathan Fürst.
- arXiv: https://arxiv.org/abs/2510.08109
- Status: Findings of EACL 2027, to appear.
- Public implementation: https://github.com/jofulab/versionrag

VersionRAG is a particularly close RAG comparator. Its released design builds a typed graph over Category, Document, Version, Content and Change nodes; consecutive versions are connected by NEXT edges, and Change nodes store diffs. It routes version-specific content, version-listing and change queries to version-aware retrieval paths. Its VersionQA-Software and VersionQA-Legal datasets cover hundreds of document versions and questions.

Direct implementation inspection (2027-01-02): the paper-linked public repository `jofulab/versionrag` was inspected at main-branch commit `d19f2cc37d96dd936a2c18fad63618a55c8f43b2`. Files reviewed included `README.md`, `src/versionrag/indexing/graph_builder.py`, `src/versionrag/indexing/change_extractor.py`, `src/versionrag/models/schemas.py`, `src/versionrag/models/enums.py`, `src/versionrag/retrieval/router.py`, `src/versionrag/retrieval/graph_retriever.py` and `src/versionrag/retrieval/query_parser.py`. The inspected implementation stores Category/Document/Version/Change graph objects; extracts explicit changes from changelogs and implicit changes from file-level DeepDiff plus structured LLM extraction; and routes version listings/change queries to graph retrieval and version-specific content queries to version-filtered vector retrieval. The inspected schemas expose parsed queries, chunks, changes, versions, retrieval results and final answers, but no persisted answer-claim occurrence/proposition-version lineage model was observed in these modules. No qualifier-sensitive transition graph or claim-level split/merge representation was observed in the inspected paths. This is a core-module spot-check, not an exhaustive audit of every dataset, test or future repository revision.

This overlaps AXIOM's source-version lineage, change history, version-specific retrieval and RAG framing. The proposed distinction is the unit of reconciliation: VersionRAG's inspected graph is document/version/change oriented, while AXIOM V4 persists claim lineage, proposition versions and answer occurrences separately, then classifies qualifier-sensitive transitions between answer revisions and associates those claims with evidence-support groups. This is a scope distinction, not proof that VersionRAG could never represent claim-level state.

### 3. EvoLog — Tracking Knowledge Evolution with Logs for Retrieval-Augmented Generation

- Authors: Yuan Ren, Gang Zhou, Nan Yang, Feifei Li, Mingxue Liao and Pin Lv.
- arXiv: https://arxiv.org/abs/2612.30707

The full arXiv paper was reviewed on 2027-01-02, including its method and experimental sections. EvoLog represents source-version identifiers, an active-source set, passage-to-source mapping and append-only Add/Replace/Delete/Restore operations. Retrieval applies query-specific source applicability for current, historical and evolution scopes; the paper emphasizes preserving original passages rather than reconstructing documents into entity/relation/fact representations. This is strong prior art for source-state history, stale-evidence avoidance and dynamic RAG. A scoped GitHub repository search did not surface a public EvoLog implementation during this audit. The paper's formalized state object is a source version and its passages; the reviewed formulation does not center persistent answer-claim occurrence/proposition-version lineage or qualifier-sensitive answer-transition classification. This distinction is grounded in the reviewed method, not a claim about uninspected future artifacts.

### 4. When Does a Memory Descendant Need Repair? Structural Lineage vs. Stale State in Persistent Agent Memory

- Authors: Joongwon Chae, Lihui Luo, Wenjie Li, Yang Liu, Zichen Liang, Peter E. Lobie and Peiwu Qin.
- arXiv: https://arxiv.org/abs/2611.35443

This is among the closest adjacent works for lineage and repair. It distinguishes historical dependency, update sensitivity and stored-state error, and compares structural descendants with LLM-attributed material-support provenance. It introduces support certificates to explain when a conclusion can remain valid without retaining every structural edge. AXIOM's evidence-support groups and selective revalidation overlap strongly with this problem. AXIOM's proposed difference is its focus on successive persistent RAG answer claims, qualifier-sensitive proposition transitions, and explicit answer-occurrence/proposition-version separation. That difference needs a direct comparison of schemas, algorithms and evaluation tasks; it must not be asserted from abstracts alone.

### 5. From Faulty Memories to Corrected Actions: Dependency-Guided Rollback Repair for Memory-Augmented Agents

- Authors: Yiqi Wang, Caili Yu, Jiaqi Zhang, Yiqun Duan, Mingkai Zheng, Zhangkai Wu, Kaize Shi and Taotao Cai.
- arXiv: https://arxiv.org/abs/2608.10502
- Public code: https://github.com/xiaoqi-7/memory-rollback

This work constructs a typed memory-to-action dependency graph, traces downstream effects from diagnosed faulty memories, preserves nodes with independent trusted support, and selectively replays answer-relevant affected computation. It evaluates 150 controlled cases and a 50-case adapted LongMemEval-V2 stress subset; the paper reports 85.3% immediate recovery on the controlled benchmark and 68.0% on the adapted subset for its method. It also reports a trade-off in recurrence under selective replay. This is strong adjacent prior art for dependency-guided invalidation and selective repair. AXIOM must not claim dependency graphs, support checks or selective repair in general as novel. Its intended scope is narrower and answer-version specific: qualifier-sensitive claim transition reconciliation and version-specific support correspondence in persistent RAG answers.

### 6. Remembering Through Change — Provenance-Preserving Hypergraph Memory for Multimodal Agents (MHG-Mem)

- Authors: Jielong Tang et al.
- arXiv: https://arxiv.org/abs/2610.29995

MHG-Mem represents entity mentions, observed facts, state evolution and provenance to original visual evidence using typed hyperedges. It is relevant prior art for entity-state evolution, evidence provenance and higher-order memory structure. Its primary setting is multimodal agent memory and entity evolution, rather than textual answer-version reconciliation. AXIOM should not claim provenance-preserving state history or evidence-linked memory as unique.

### 7. Respecting Temporal-Causal Consistency — Entity-Event RAG

- Authors: Ze Yu Zhang, Zitao Li, Yaliang Li, Bolin Ding and Bryan Kian Hsiang Low.
- Venue: EACL 2026.
- Paper: https://aclanthology.org/2026.eacl-long.90/

This work uses separate entity and event subgraphs to preserve temporal and causal context in narrative RAG. It is relevant to temporal consistency and version-aware reasoning, though its focus is narrative entity/event retrieval rather than persistent answer-claim lineage.

### 8. Structural Alignment as the Basis to Improve Significant Change Detection in Versioned Sentences

- Authors: Tan Ping Ping, Karin Verspoor and Timothy Miller.
- Paper: https://aclanthology.org/U15-1.pdf

This work studies structural alignment and significant semantic change in versioned sentences. AXIOM must acknowledge prior semantic change detection and explain its distinct proposition/qualifier taxonomy and persistent-answer scope.

### 9. Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks

- Authors: Patrick Lewis et al.
- Venue: NeurIPS 2020.
- Paper: https://proceedings.neurips.cc/paper_files/paper/2020/file/6b493230205f780e1bc26945df7481e5-Paper.pdf

The foundational RAG work already identifies provenance and knowledge updating as open challenges. Source-grounded answers and retrieval provenance alone are not novel contributions.

## Feature-level comparison

“Not central in reviewed formulation” means the cited work's inspected problem statement and implementation materials do not make that feature its central task. It does **not** prove the feature is absent from every component or artifact.

| Dimension | ERASE | VersionRAG | EvoLog | Memory Descendant Repair | Faulty Memories Repair | AXIOM V4 |
|---|---|---|---|---|---|---|
| Evolving source/document versions | Yes | Yes | Yes | Source facts in memory lifecycle | Diagnosed faulty memory state | Yes |
| Explicit update/change history | Fact edits | Version and Change graph | Add/Replace/Delete/Restore logs | Correction lifecycle | Fault-to-descendant tracing | Source/evidence transition ledgers |
| Persistent claim/answer lineage | Not central | Not central | Not central in reviewed formulation | Persistent memory descendants | Claim/action/answer trace | Explicit claim lineage and answer occurrences |
| Qualifier-sensitive claim transition taxonomy | Not central | Not central | Not central | Not central | Not central | Implemented heuristically |
| Split/merge answer-claim transitions | Not central | Not central | Not central | Not central | Not central | Implemented heuristically |
| Evidence-support provenance | Fact/source links | Document/version/content/change | Source passages and applicability | Material-support provenance and certificates | Independent-support checks | AND/OR support groups and evidence correspondence |
| Source active/inactive validity state | Not central | Version-specific filtering | Active-source set and query-scope validity filter | Memory state validity | Fault-state diagnosis | Version-specific evidence transitions and stale-support states; no global active-source set |
| Selective revalidation/repair | Fact editing | Version-aware retrieval | Retrieval filtering | Selective memory repair | Selective replay | Claim-level revalidation and repair proposal path |
| End-to-end RAG answer-version evaluation | Evolving QA | Version-aware QA | Dynamic RAG | Agent memory lifecycle | Agent execution recovery | Not yet; current answer-maintenance score is a synthetic proxy |

## AXIOM V4 implementation and evaluation boundary

The current V4 implementation contains:

- Typed heuristic proposition representations with numeric, clock-time, temporal, geographic, scope, condition, polarity and modality signals.
- Identifier-aware tokenization that preserves technical acronyms and distinguishes embedded identifiers from meaningful version values.
- Separate persistent claim-lineage, proposition-version and answer-occurrence records.
- Deterministic candidate scoring, global one-to-one assignment, ambiguity abstention and explicit transition labels.
- Heuristic split/merge transitions with multi-endpoint persistence.
- Explicit retirement evidence for WITHDRAWAL; absence alone is insufficient.
- Append-only reconciliation, source-evidence transition and repair ledgers.
- Version-specific evidence correspondence, AND/OR support groups and stale-support marking.

The current CI evaluation reports 100% transition-edge micro/macro F1 on the 85-example synthetic fixture, the 20-episode researcher pilot, four NIST source-derived episodes and six Kubernetes source-derived episodes. These are regression/development results, not a sealed test result. The five-episode answer-maintenance evaluation is explicitly a synthetic source-evolution proxy, not full RAG generation.

## Safe contribution formulation

> AXIOM V4 implements a qualifier-sensitive claim-lineage reconciliation layer for persistent RAG answers. It separates answer occurrences from proposition versions, classifies transitions across answer revisions—including split and merge—and records version-specific evidence-support correspondence to support selective revalidation.

Do not claim that AXIOM is the first system to track evolving knowledge, preserve provenance, maintain memory lineage, detect stale facts or perform selective repair. Do not claim superiority from the current development-set results.

## Required remaining prior-art work

1. Core VersionRAG implementation spot-check completed against main commit `d19f2cc37d96dd936a2c18fad63618a55c8f43b2`; a full dataset and evaluation-script comparison remains a publication task.
2. EvoLog's paper method and experiments reviewed; no public repository surfaced in the scoped GitHub search. Recheck if a released implementation appears.
3. Compare the support certificates and material-support graph in *When Does a Memory Descendant Need Repair?* with AXIOM's AND/OR support groups and stale-support revalidation.
4. Compare the memory-to-action graph and independent-support checks in *From Faulty Memories to Corrected Actions* with AXIOM's repair proposal and answer-occurrence lineage.
5. Search additional work on proposition tracking, temporal knowledge graphs, claim revision, fact lineage, source-version provenance and RAG answer maintenance.
6. Record exact feature evidence, versions, dates and code paths before final paper contribution claims.

## Threats to validity and publication boundary

The present evidence is limited by researcher-authored/researcher-labelled development episodes, two same-model AI review passes, a small number of public-source-derived examples, heuristic extraction and matching, and a synthetic answer-maintenance proxy. There is no sealed source-disjoint test set, independent human annotation, calibrated probability score or full generated-RAG evaluation. The 100% development results establish regression consistency on the current corpus; they do not establish generalization or superiority.

The engineering implementation can be closed out independently of these research-validity requirements. A publication-ready claim requires the additional collection, annotation, code-level prior-art comparison and end-to-end evaluation above.
