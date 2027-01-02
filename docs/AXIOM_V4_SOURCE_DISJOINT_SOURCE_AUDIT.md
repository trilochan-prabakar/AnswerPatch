# AXIOM V4 — Source-disjoint episode source audit

**Audit date:** 2027-01-02  
**Scope:** 16 source-disjoint episodes in the OpenSSL 3.0, RFC 7234/9111 and PostgreSQL 16/17 groups.  
**Purpose:** Check that the paraphrased prior/current statements and their stated transition rationale are traceable to the cited official sources.  
**Status:** First-pass source verification completed for the claims listed below. This is not independent annotation or gold-label adjudication; the episode labels remain `ai_assisted_provisional`.

## Audit method and limits

Each episode was checked against the versioned official source URL and the section/locator recorded in its JSONL row. For RFC transitions, both the predecessor and successor RFCs were checked where needed. For PostgreSQL transitions, the PostgreSQL 17 migration notes were checked and predecessor-specific documentation was checked where the row explicitly cites it. This audit checks source support and wording fidelity; it does not certify the AXIOM relation taxonomy as uniquely correct.

## Episode-level findings

| Episode | Source support | First-pass finding |
|---|---|---|
| `openssl30-low-level-deprecation-001` | Supported | OpenSSL 3.0 states low-level APIs had long been informally discouraged and are now formally deprecated. FACTUAL_MODIFICATION is defensible. |
| `openssl30-legacy-provider-availability-001` | Supported | OpenSSL says legacy EVP algorithms remain available in 3.0 but are not available by default and require loading the legacy provider. QUALIFICATION is defensible. |
| `openssl30-fips-provider-default-001` | Supported with wording caution | FIPS is one of the standard providers and is disabled by default, requiring explicit enablement. The current row combines the provider's standard status with its default/configuration state; QUALIFICATION is plausible, but the previous claim should not be read as asserting that it is enabled by default. |
| `openssl30-engine-to-provider-001` | Supported | OpenSSL explicitly says new algorithms provided via engines still work and recommends converting engines to providers for future compatibility. QUALIFICATION is plausible; preserve the source's conditional caveat that engine support can be limited by build options. |
| `openssl30-versioning-scheme-001` | Supported | OpenSSL 3.0 uses MAJOR.MINOR.PATCH; 1.1.1 and earlier used a trailing letter for patch levels. FACTUAL_MODIFICATION is defensible. |
| `openssl30-license-change-001` | Supported | The guide states previous dual OpenSSL/SSLeay licensing was replaced by Apache License v2 from 3.0. FACTUAL_MODIFICATION is defensible; do not construe this as a complete license audit of every bundled component. |
| `rfc9111-warning-header-obsoleted-001` | Supported | RFC 7234 defines Warning; RFC 9111 obsoletes it and gives the rationale. SUPERSESSION is defensible. |
| `rfc9111-location-invalidation-modality-001` | Supported | RFC 7234 required invalidation of Location/Content-Location URIs; RFC 9111 says these are candidates and MAY be invalidated. Appendix B explicitly says this invalidation is no longer required but remains allowed. POLARITY_OR_MODALITY_CHANGE is defensible. |
| `rfc9111-location-origin-scope-001` | Supported | RFC 7234 bars invalidation when the URI host differs; RFC 9111 bars it when the URI origin differs. Appendix B explicitly records the host-to-origin change. REFINEMENT is defensible. |
| `rfc9111-public-directive-reuse-qualification-001` | Supported | RFC 7234 says public allows storage where otherwise prohibited; RFC 9111 clarifies that public does not make a response reusable under any condition and remains subject to Section 3 constraints. QUALIFICATION is defensible. |
| `rfc9111-no-store-response-scope-001` | Supported, but wording should be tightened | RFC 7234 already prohibits intentional non-volatile storage and requires best-effort removal from volatile storage. RFC 9111 retains that language and explicitly adds that the response MUST NOT be used to satisfy another request. The row's current paraphrase captures the new restriction but should avoid implying that RFC 7234 had no request-side or storage-scope requirements. QUALIFICATION is plausible. |
| `postgres17-old-snapshot-threshold-removal-001` | Supported, with scope caution | PostgreSQL 17 migration notes explicitly remove the server variable and explain the prior snapshot-too-old behavior. The row's phrase “removes ... the snapshot-too-old mechanism” is a stronger summary than the release-note heading; prefer “removes the server setting that enabled this behavior” unless a separate source explicitly confirms the whole mechanism's removal. FACTUAL_MODIFICATION remains plausible. |
| `postgres17-session-authorization-superuser-semantics-001` | Supported | PostgreSQL 17 explicitly changes the reference time from connection time to command-issuance time. FACTUAL_MODIFICATION is defensible. |
| `postgres17-pg-stat-statements-timing-column-rename-001` | Supported | PostgreSQL 17 explicitly renames both timing columns. FACTUAL_MODIFICATION is defensible; this is a schema-identifier change even though the represented timing concepts remain. |
| `postgres17-wal-file-boundary-function-semantics-001` | Supported | PostgreSQL 17 explicitly changes the boundary result from previous LSN segment to current LSN segment. FACTUAL_MODIFICATION is defensible. |
| `postgres17-pg-stat-bgwriter-counter-removal-001` | Supported | PostgreSQL 17 explicitly removes both fields and says they are redundant with similar pg_stat_io columns. FACTUAL_MODIFICATION is defensible. |

## Required dataset wording correction

One PostgreSQL row currently says PostgreSQL 17 “removes the `old_snapshot_threshold` server setting and the snapshot-too-old mechanism.” The cited release note directly establishes removal of the setting and describes the behavior it previously enabled; to avoid overclaiming a broader implementation removal, change the current claim to:

> PostgreSQL 17 removes the `old_snapshot_threshold` server setting, which previously enabled vacuum to remove rows that could still be visible to old snapshots and thereby cause snapshot-too-old errors.

The rationale should say that the server setting is removed, not assert that every underlying snapshot-age mechanism was removed.

The no-store row should also be revised to make the delta explicit: RFC 7234 already prohibited storing the request/response and required best-effort volatile removal; RFC 9111 additionally states that the response MUST NOT be used to satisfy another request. This is a precision improvement, not a change to the provisional relation label.

## Source references checked

- OpenSSL 3.0 Migration Guide: https://docs.openssl.org/3.0/man7/migration_guide/
- RFC 7234: https://www.rfc-editor.org/rfc/rfc7234.html
- RFC 9111: https://www.rfc-editor.org/rfc/rfc9111.html
- PostgreSQL 17 Release Notes: https://www.postgresql.org/docs/17/release-17.html
- PostgreSQL 16 Resource Consumption Configuration: https://www.postgresql.org/docs/16/runtime-config-resource.html
- PostgreSQL 16 Release Notes: https://www.postgresql.org/docs/16/release-16.html

## Audit decision

The 16 rows are traceable to the cited primary sources at the claim level in this first-pass review. Two wording corrections are required (PostgreSQL snapshot threshold and RFC no-store). Relation labels remain provisional and require an independent model-family review with the existing labels/predictions hidden. Do not convert these labels to gold, tune the algorithm against them, or claim independent adjudication based on this source audit.
