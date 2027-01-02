# AXIOM V4 — Dataset Provenance and Source-License Review

**Review date:** 2027-01-02  
**Scope:** The 29 public-source-derived development episodes plus six AI-assisted provisional OpenSSL test episodes, five AI-assisted provisional IETF HTTP-caching test episodes and five AI-assisted provisional PostgreSQL test episodes.  
**Status:** Source license identified and attribution metadata recorded; this is a provenance review, not legal advice or a final legal clearance.

## Source inventory

| Dataset | Episodes | Primary source | Identified source terms | Handling |
|---|---:|---|---|---|
| NIST CSF 1.1-to-2.0 FAQ | 4 | [NIST Cybersecurity Framework FAQs](https://www.nist.gov/cyberframework/faqs) | NIST states website information is public information except material marked copyrighted; appropriate byline/photo/image credits are requested. | Transition statements are paraphrased; source URL and locator retained. Page-level third-party marks must still be checked before redistribution. |
| Kubernetes API migration guide | 6 | [Kubernetes Deprecated API Migration Guide](https://kubernetes.io/docs/reference/using-api/deprecation-guide/) | Kubernetes documentation is distributed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). | Claims are paraphrased; attribution and source links are retained. Any redistribution must provide appropriate credit, link the license and indicate modifications. |
| Python 3.12/3.13 release notes | 11 | [Python 3.12 What's New](https://docs.python.org/3.12/whatsnew/3.12.html); [Python 3.13 What's New](https://docs.python.org/3.13/whatsnew/3.13.html) | Python documentation is licensed under the [Python Software Foundation License Version 2](https://docs.python.org/3/license.html). | Factual transitions are paraphrased; release URLs and section locators are retained. This review does not cover separately incorporated third-party material. |
| Terraform Kubernetes provider release history | 8 | [v4.0.0-beta1](https://github.com/hashicorp/terraform-provider-kubernetes/releases/tag/v4.0.0-beta1), [v3.6.0](https://github.com/hashicorp/terraform-provider-kubernetes/releases/tag/v3.6.0), [v3.4.0](https://github.com/hashicorp/terraform-provider-kubernetes/releases/tag/v3.4.0) | The source repository's [LICENSE](https://github.com/hashicorp/terraform-provider-kubernetes/blob/main/LICENSE) identifies Mozilla Public License 2.0. | Release-note facts are paraphrased; exact release links and locators are retained; no provider source code is reproduced. |

| OpenSSL 3.0 migration seed | 6 | [OpenSSL 3.0 Migration Guide](https://docs.openssl.org/3.0/man7/migration_guide/); [FIPS Module Guide](https://docs.openssl.org/3.0/man7/fips_module/) | OpenSSL's official [license page](https://mirror.openssl-library.org/source/license/index.html) states that Apache License v2 applies to OpenSSL 3.0 and later; releases through 1.1.1 retain the dual OpenSSL and SSLeay license. | Six claims are paraphrased, source URLs and section locators are retained, and all labels remain AI-assisted provisional. Final redistribution review remains outstanding. |\n\n| IETF HTTP caching evolution seed | 5 | [RFC 7234](https://www.rfc-editor.org/rfc/rfc7234.html) and [RFC 9111](https://www.rfc-editor.org/rfc/rfc9111.html) | IETF RFCs are subject to the [IETF Trust Legal Provisions](https://trustee.ietf.org/license-info/) in effect on publication; RFCs contain document-specific copyright and code-component notices. | Five transition claims are paraphrased with both RFC versions and section locators retained. No RFC code component or substantial text is reproduced. Labels remain AI-assisted provisional; legal and factual review remains outstanding. |\n\n## Provenance controls

Every public-source-derived episode carries:
- publisher, title, canonical HTTPS URL and source locator;
- a stable episode ID, source group and scenario family;
- a development split assignment;
- an annotation status and method;
- a reuse-review status that describes the source terms and attribution handling.

The dataset records are paraphrased factual transition statements, not copied source paragraphs. The source URLs and locators allow a reviewer to trace each claim back to the underlying release note or documentation section.

## Remaining checks before external redistribution

1. Inspect the exact NIST FAQ page for third-party material or copyright markings; the general NIST website policy is not a substitute for page-level review.
2. Confirm that any future excerpt, figure, screenshot or substantial quotation complies with the source's specific license and attribution requirements.
3. Preserve the source URL, title, locator, license and modification notice if the dataset is exported or published.
4. Re-run provenance validation after any source or episode changes.

This review identifies the applicable source terms and documents the dataset's paraphrase/attribution approach. It does not provide a legal opinion or guarantee that every element on every source page is free of third-party rights.


| PostgreSQL 16-to-17 release-history seed | 5 | [PostgreSQL 17 Release Notes](https://www.postgresql.org/docs/17/release-17.html); [PostgreSQL 16 Resource Consumption](https://www.postgresql.org/docs/16/runtime-config-resource.html); [PostgreSQL 16 Release Notes](https://www.postgresql.org/docs/16/release-16.html) | PostgreSQL documentation is published under the PostgreSQL documentation license; consult the [PostgreSQL license page](https://www.postgresql.org/about/licence/) and retain attribution. | Five transition claims cover removal of `old_snapshot_threshold`, changed `SET SESSION AUTHORIZATION` superuser-status timing, renamed `pg_stat_statements` columns, WAL filename boundary semantics and removal of redundant `pg_stat_bgwriter` fields. Claims are paraphrased; labels remain AI-assisted provisional; final redistribution review remains outstanding. |

The PostgreSQL seed is assigned exclusively to the `test` split under the distinct source group `postgresql-16-to-17-release-history`. The `old_snapshot_threshold` predecessor is directly grounded in PostgreSQL 16's resource configuration documentation; the remaining prior-version baselines are linked to the PostgreSQL 16 release documentation and the changes are described in the PostgreSQL 17 migration notes. These are candidate reference labels, not independent gold truth.
