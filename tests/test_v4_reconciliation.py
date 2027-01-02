from axiom.v4 import _EXPLICIT_SPLIT_GROUP, _SUPERSESSION, _classify_pair, _jaccard, _qualifier_delta, reconcile_claims, represent_claim


def _single(result):
    assert len(result["transitions"]) == 1
    return result["transitions"][0]


def test_representation_extracts_numeric_temporal_scope_and_polarity():
    claim = represent_claim("Only registered users may access 12 GB until June 2027.")
    kinds = {item.kind for item in claim.qualifiers}
    assert {"numeric", "temporal", "scope"} <= kinds
    assert claim.polarity == "POSITIVE"
    assert "may" in claim.modality


def test_identical_claim_is_unchanged():
    item = _single(reconcile_claims(
        ["The service supports 12 users."],
        ["The service supports 12 users."],
    ))
    assert item["relation"] == "UNCHANGED"


def test_numeric_change_is_not_paraphrase():
    item = _single(reconcile_claims(
        ["The service supports 12 users."],
        ["The service supports 20 users."],
    ))
    assert item["relation"] == "FACTUAL_MODIFICATION"
    assert item["qualifier_delta"][0]["kind"] == "numeric"


def test_scope_change_is_qualification_not_paraphrase():
    item = _single(reconcile_claims(
        ["Users can access the portal."],
        ["Only users can access the portal."],
    ))
    assert item["relation"] == "QUALIFICATION"


def test_polarity_change_is_explicit():
    item = _single(reconcile_claims(
        ["The portal is available."],
        ["The portal is not available."],
    ))
    assert item["relation"] == "CONTRADICTION"


def test_clause_scoped_polarity_change_abstains_when_operator_scope_is_unresolved():
    item = _single(reconcile_claims(
        ["The service is available, but it is not enabled."],
        ["The service is available, but it is enabled."],
    ))
    assert item["relation"] == "INCONCLUSIVE"
    assert "scope is not resolved" in item["rationale"][0]


def test_clause_scoped_modality_change_abstains_when_operator_scope_is_unresolved():
    item = _single(reconcile_claims(
        ["The portal is open, but guests may not enter."],
        ["The portal is open, but guests must not enter."],
    ))
    assert item["relation"] == "INCONCLUSIVE"


def test_vague_temporal_terms_abstain_instead_of_being_treated_as_paraphrases():
    item = _single(reconcile_claims(
        ["The cache retains entries for a limited period."],
        ["The cache retains entries for a short period."],
    ))
    assert item["relation"] == "INCONCLUSIVE"


def test_enterprise_and_authenticated_population_are_scope_qualifiers():
    enterprise = _single(reconcile_claims(
        ["The service is available to customers."],
        ["The service is available to enterprise customers."],
    ))
    authenticated = _single(reconcile_claims(
        ["The rate limit is 100 requests per minute."],
        ["The rate limit is 100 requests per minute for authenticated clients."],
    ))
    assert enterprise["relation"] == "QUALIFICATION"
    assert authenticated["relation"] == "QUALIFICATION"


def test_no_pods_to_all_pods_is_a_contradiction_not_polarity_marker_change():
    item = _single(reconcile_claims(
        ["An empty selector selects no pods."],
        ["An empty selector selects all pods in the namespace."],
    ))
    assert item["relation"] == "CONTRADICTION"


def test_versioned_empty_selector_contrast_is_a_contradiction():
    item = _single(reconcile_claims(
        ["An empty spec.selector in a policy/v1beta1 PodDisruptionBudget selects no pods."],
        ["An empty spec.selector in a policy/v1 PodDisruptionBudget now selects all pods in the namespace, whereas in policy/v1beta1 it selected no pods."],
    ))
    assert item["relation"] == "CONTRADICTION"


def test_authentication_requirement_reversal_is_a_contradiction():
    item = _single(reconcile_claims(
        ["The endpoint is publicly accessible without authentication."],
        ["The endpoint requires authentication for every request."],
    ))
    assert item["relation"] == "CONTRADICTION"


def test_explicit_value_change_language_is_factual_modification():
    item = _single(reconcile_claims(
        ["The default failurePolicy is Ignore."],
        ["The default failurePolicy changed from Ignore to Fail."],
    ))
    assert item["relation"] == "FACTUAL_MODIFICATION"


def test_protocol_versions_are_numeric_qualifiers_but_embedded_identifiers_are_not():
    for claim_text in (
        "CSF 1.1 identifies the PR.AC category.",
        "The service uses TLS 1.2.",
    ):
        claim = represent_claim(claim_text)
        assert any(item.kind == "numeric" for item in claim.qualifiers)
    for claim_text in (
        "Kubernetes serves batch/v1beta1 APIs.",
        "The PR.DS-3 subcategory moved to ID.AM-08.",
        "The database encrypts data using AES-256.",
    ):
        claim = represent_claim(claim_text)
        assert not any(item.kind == "numeric" for item in claim.qualifiers)


def test_rfc_document_numbers_are_identifiers_not_numeric_claim_qualifiers():
    for claim_text in (
        "RFC 7234 defines the Warning response header field.",
        "RFC 9111 obsoletes the Warning response header field.",
    ):
        claim = represent_claim(claim_text)
        assert not any(item.kind == "numeric" for item in claim.qualifiers)

    item = _single(reconcile_claims(
        ["RFC 7234 prohibits invalidating a Location URI when its host differs."],
        ["RFC 9111 prohibits invalidating a Location URI when its origin differs."],
    ))
    assert item["relation"] != "FACTUAL_MODIFICATION"
    assert not any(delta["kind"] == "numeric" for delta in item["qualifier_delta"])


def test_tls_protocol_version_change_is_a_factual_modification():
    item = _single(reconcile_claims(
        ["The service uses TLS 1.2."],
        ["The service uses TLS 1.3."],
    ))
    assert item["relation"] == "FACTUAL_MODIFICATION"


def test_clock_time_change_is_a_factual_modification():
    item = _single(reconcile_claims(
        ["The maintenance window starts at 01:00 UTC."],
        ["The maintenance window starts at 02:00 UTC."],
    ))
    assert item["relation"] == "FACTUAL_MODIFICATION"


def test_framework_and_namespace_references_are_not_geographic_qualifiers():
    for claim_text in (
        "The CSF 2.0 framework places the category in the Govern function.",
        "An empty selector selects all pods in the namespace.",
    ):
        claim = represent_claim(claim_text)
        assert not any(item.kind == "geographic" for item in claim.qualifiers)


def test_source_explicit_supersession_cues_are_recognized():
    cases = (
        ("The Event uses the involvedObject field.", "The Event field involvedObject was renamed to regarding."),
        ("Kubernetes serves CronJob through batch/v1beta1.", "The batch/v1beta1 CronJob API was deprecated and stopped being served, with batch/v1 as its supported successor."),
        ("CSF 1.1 identifies the access-control category as PR.AC.", "CSF 2.0 moves PR.AC to the revised and re-sequenced PR.AA category."),
    )
    for previous, current in cases:
        result = reconcile_claims([previous], [current])
        assert len(result["transitions"]) == 1, (previous, current, result)
        item = result["transitions"][0]
        left, right = represent_claim(previous), represent_claim(current)
        assert item["relation"] == "SUPERSESSION", (
            previous, current, left.content_tokens, right.content_tokens,
            _jaccard(left.content_tokens, right.content_tokens),
            bool(_SUPERSESSION.search(current)), item,
        )


def test_explicit_source_decomposition_uses_all_distinct_targets():
    result = reconcile_claims(
        ["In CSF 1.1, PR.IP contains subcategories."],
        [
            "The CSF 2.0 decomposition of PR.IP places its former subcategories in the Govern function.",
            "The CSF 2.0 decomposition of PR.IP places its former subcategories in the Identify function.",
            "The CSF 2.0 decomposition of PR.IP places its former subcategories in the Protect function.",
        ],
    )
    splits = [item for item in result["transitions"] if item["relation"] == "SPLIT"]
    old_prop = represent_claim("In CSF 1.1, PR.IP contains subcategories.")
    target_props = [
        represent_claim(item) for item in (
            "The CSF 2.0 decomposition of PR.IP places its former subcategories in the Govern function.",
            "The CSF 2.0 decomposition of PR.IP places its former subcategories in the Identify function.",
            "The CSF 2.0 decomposition of PR.IP places its former subcategories in the Protect function.",
        )
    ]
    diagnostics = [
        {
            "tokens": item.content_tokens,
            "jaccard": _jaccard(old_prop.content_tokens, item.content_tokens),
            "explicit_cue": bool(_EXPLICIT_SPLIT_GROUP.search(item.text)),
        }
        for item in target_props
    ]
    assert splits, (result["transitions"], old_prop.content_tokens, diagnostics)
    split = splits[0]
    assert split["target_indices"] == (0, 1, 2) or split["target_indices"] == [0, 1, 2]


def test_temporal_change_is_qualification():
    item = _single(reconcile_claims(
        ["Support is available until June."],
        ["Support is available until July."],
    ))
    assert item["relation"] == "QUALIFICATION"


def test_paraphrase_without_qualifier_change_retains_lineage():
    previous = "The portal is available on weekdays."
    current = "Weekday portal access is available."
    left, right = represent_claim(previous), represent_claim(current)
    item = _single(reconcile_claims([previous], [current]))
    assert item["relation"] in {"PARAPHRASE", "REFINEMENT"}, (
        left.content_tokens, right.content_tokens, _qualifier_delta(left, right),
        _jaccard(left.content_tokens, right.content_tokens), item,
    )


def test_split_is_structural_not_forced_to_one_to_one():
    result = reconcile_claims(
        ["The portal is available in Chennai and Bengaluru."],
        ["The portal is available in Chennai.", "The portal is available in Bengaluru."],
    )
    assert any(item["relation"] == "SPLIT" for item in result["transitions"])



def test_split_excludes_redundant_similar_target():
    result = reconcile_claims(
        ["The portal is available in Chennai and Bengaluru."],
        [
            "The portal is available in Chennai.",
            "The portal is available in Bengaluru.",
            "The portal is available in Mumbai.",
        ],
    )
    split = next(item for item in result["transitions"] if item["relation"] == "SPLIT")
    assert split["target_indices"] == (0, 1) or split["target_indices"] == [0, 1]

def test_merge_is_structural_not_forced_to_one_to_one():
    result = reconcile_claims(
        ["The portal is available in Chennai.", "The portal is available in Bengaluru."],
        ["The portal is available in Chennai and Bengaluru."],
    )
    assert any(item["relation"] == "MERGE" for item in result["transitions"])


def test_merge_excludes_redundant_similar_predecessor():
    result = reconcile_claims(
        [
            "The portal is available in Chennai.",
            "The portal is available in Bengaluru.",
            "The portal is available in Mumbai.",
        ],
        ["The portal is available in Chennai and Bengaluru."],
    )
    merge = next(item for item in result["transitions"] if item["relation"] == "MERGE")
    assert merge["source_indices"] == (0, 1) or merge["source_indices"] == [0, 1]


def test_unmatched_claims_without_retirement_evidence_are_inconclusive_and_new():
    result = reconcile_claims(
        ["The server runs Linux."],
        ["The policy applies to contractors."],
    )
    relations = {item["relation"] for item in result["transitions"]}
    assert "INCONCLUSIVE" in relations
    assert "NEW" in relations
    assert "WITHDRAWAL" not in relations


def test_explicit_retirement_evidence_is_required_for_withdrawal():
    result = reconcile_claims(
        ["The dashboard exposes CSV export."],
        [],
        retirement_evidence={0: "The current product specification explicitly removes CSV export."},
    )
    item = _single(result)
    assert item["relation"] == "WITHDRAWAL"
    assert item["score_kind"] == "explicit_retirement_evidence"
    assert "explicitly removes CSV export" in item["rationale"][0]


def test_retirement_evidence_validation_rejects_invalid_indices_and_empty_evidence():
    import pytest
    for evidence in ({True: "removed"}, {-1: "removed"}, {1: "removed"}, {0: ""}, {"bad": "removed"}, []):
        with pytest.raises(ValueError, match="retirement_evidence"):
            reconcile_claims(["A prior claim."], [], retirement_evidence=evidence)


def test_invalid_parameters_rejected():
    import pytest

    with pytest.raises(ValueError):
        reconcile_claims(["A claim."], ["Another claim."], threshold=1.1)
    with pytest.raises(ValueError):
        reconcile_claims(["A claim."], ["Another claim."], ambiguity_margin=-0.1)


def test_symmetric_competing_claims_abstain_without_duplicate_endpoints():
    result = reconcile_claims(
        [
            "The portal supports registered user access.",
            "The portal supports registered user access.",
        ],
        [
            "The portal supports registered user access.",
            "The portal supports registered user access.",
        ],
    )
    transitions = result["transitions"]
    assert len(transitions) == 2
    assert all(item["relation"] == "INCONCLUSIVE" for item in transitions)
    sources = [index for item in transitions for index in item["source_indices"]]
    targets = [index for item in transitions for index in item["target_indices"]]
    assert sorted(sources) == [0, 1]
    assert sorted(targets) == [0, 1]


def test_matching_rejects_ragged_score_matrix():
    import pytest
    from axiom.v4 import _maximum_weight_matching

    with pytest.raises(ValueError, match="rectangular"):
        _maximum_weight_matching([[0.9, 0.8], [0.7]], threshold=0.5)


def test_matching_rejects_ragged_matrix_with_empty_first_row():
    import pytest
    from axiom.v4 import _maximum_weight_matching

    with pytest.raises(ValueError, match="rectangular"):
        _maximum_weight_matching([[], [0.7]], threshold=0.5)


def test_matching_rejects_non_finite_or_out_of_range_scores():
    import pytest
    from axiom.v4 import _maximum_weight_matching

    for scores in ([[float("nan")]], [[float("inf")]], [[-0.1]], [[1.1]]):
        with pytest.raises(ValueError, match="finite numbers between 0 and 1"):
            _maximum_weight_matching(scores, threshold=0.5)


def test_matching_rejects_invalid_threshold():
    import pytest
    from axiom.v4 import _maximum_weight_matching

    for threshold in (float("nan"), float("inf"), -0.1, 1.1):
        with pytest.raises(ValueError, match="threshold"):
            _maximum_weight_matching([[0.5]], threshold=threshold)


def test_unmatched_predecessor_does_not_reuse_an_assigned_target():
    result = reconcile_claims(
        [
            "The portal supports registered user access.",
            "The portal supports registered users access.",
        ],
        ["The portal supports registered user access."],
    )
    target_indices = [
        target
        for transition in result["transitions"]
        for target in transition["target_indices"]
    ]
    assert len(target_indices) == len(set(target_indices))
    assert target_indices == [0]
    assert any(
        transition["relation"] == "INCONCLUSIVE"
        and transition["source_indices"]
        and not transition["target_indices"]
        and "already assigned" in " ".join(transition["rationale"])
        for transition in result["transitions"]
    )


def test_empty_claims_are_handled():
    assert reconcile_claims([], [])["transitions"] == []
    assert _single(reconcile_claims([], ["A new claim."]))["relation"] == "NEW"


def test_comparator_no_more_than_is_not_misread_as_negation():
    claim = represent_claim("The service supports no more than 12 users.")
    assert claim.polarity == "POSITIVE"
    item = _single(reconcile_claims(
        ["The service supports no more than 12 users."],
        ["The service supports no more than 20 users."],
    ))
    assert item["relation"] == "FACTUAL_MODIFICATION"


def test_signed_numeric_values_are_preserved():
    claim = represent_claim("The temperature threshold is -5 units.")
    numeric = next(item for item in claim.qualifiers if item.kind == "numeric")
    assert numeric.value == "-5 units"


def test_thousands_separator_is_not_misread_as_decimal():
    claim = represent_claim("The service supports 1,200 users.")
    numeric = next(item for item in claim.qualifiers if item.kind == "numeric")
    assert numeric.value == "1200 users"
    item = _single(reconcile_claims(
        ["The service supports 1,200 users."],
        ["The service supports 1,500 users."],
    ))
    assert item["relation"] == "FACTUAL_MODIFICATION"


def test_year_change_is_temporal_not_numeric():
    item = _single(reconcile_claims(
        ["The policy remains active until June 2027."],
        ["The policy remains active until June 2028."],
    ))
    assert item["relation"] == "QUALIFICATION"
    assert {delta["kind"] for delta in item["qualifier_delta"]} == {"temporal"}


def test_duplicate_candidates_are_not_misclassified_as_split():
    result = reconcile_claims(
        ["The service is available in Chennai."],
        ["The service is available in Chennai.", "The service is available in Chennai."],
    )
    assert not any(item["relation"] == "SPLIT" for item in result["transitions"])
    assert any(item["relation"] == "INCONCLUSIVE" for item in result["transitions"])


def test_modality_change_is_not_automatically_contradiction():
    item = _single(reconcile_claims(
        ["The portal can accept applications."],
        ["The portal must accept applications."],
    ))
    assert item["relation"] == "POLARITY_OR_MODALITY_CHANGE"


def test_explicit_replacement_is_recorded_as_supersession():
    item = _single(reconcile_claims(
        ["The policy allows 12 users."],
        ["The new policy replaces the prior rule and allows 20 users."],
        threshold=0.30,
    ))
    assert item["relation"] in {"SUPERSESSION", "FACTUAL_MODIFICATION"}


def test_geographic_qualifier_captures_conjoined_locations():
    claim = represent_claim("The service is available in Chennai and Bengaluru.")
    locations = [item for item in claim.qualifiers if item.kind == "geographic"]
    assert len(locations) == 1
    assert "chennai and bengaluru" in locations[0].value


def test_global_assignment_maximizes_total_lineage_score():
    from axiom.v4 import _maximum_weight_matching

    matches = _maximum_weight_matching(
        [[0.90, 0.80], [0.85, 0.10]],
        threshold=0.20,
    )
    assert matches == [(0, 1), (1, 0)]


def test_proposition_representation_preserves_structured_arguments_and_unknowns():
    claim = represent_claim(
        "The service supports 12 users.",
        subject="service",
        predicate="supports",
        object_value="12 users",
        entity_refs=["service:1"],
        qualifier_status={"temporal": "EXPLICITLY_ABSENT"},
    )
    assert claim.subject == "service"
    assert claim.predicate == "supports"
    assert claim.object_value == "12 users"
    assert claim.entity_refs == ("service:1",)
    statuses = dict(claim.qualifier_status)
    assert statuses["numeric"] == "OBSERVED"
    assert statuses["temporal"] == "EXPLICITLY_ABSENT"
    assert statuses["geographic"] == "UNASSESSED"


def test_qualifier_assessment_status_change_is_preserved_in_delta():
    before = represent_claim(
        "The service is available.",
        qualifier_status={"temporal": "UNASSESSED"},
    )
    after = represent_claim(
        "The service is available.",
        qualifier_status={"temporal": "EXPLICITLY_ABSENT"},
    )
    delta = _qualifier_delta(before, after)
    assert delta == ({
        "kind": "temporal",
        "before": (),
        "after": (),
        "before_status": "UNASSESSED",
        "after_status": "EXPLICITLY_ABSENT",
    },)


def test_unchanged_claim_retains_qualifier_assessment_delta():
    before = represent_claim(
        "The service is available.",
        qualifier_status={"temporal": "UNASSESSED"},
    )
    after = represent_claim(
        "The service is available.",
        qualifier_status={"temporal": "EXPLICITLY_ABSENT"},
    )
    relation, _, delta = _classify_pair(before, after, 1.0)
    assert relation == "UNCHANGED"
    assert len(delta) == 1
    assert delta[0]["before_status"] == "UNASSESSED"
    assert delta[0]["after_status"] == "EXPLICITLY_ABSENT"


def test_qualifier_assessment_change_is_not_misreported_as_semantic_qualification():
    before = represent_claim(
        "The service is available.",
        qualifier_status={"temporal": "UNASSESSED"},
    )
    after = represent_claim(
        "The service is available to registered users.",
        qualifier_status={"temporal": "EXPLICITLY_ABSENT"},
    )
    relation, rationale, delta = _classify_pair(before, after, 0.8)
    temporal_delta = next(item for item in delta if item["kind"] == "temporal")
    assert relation == "INCONCLUSIVE"
    assert temporal_delta["before_status"] == "UNASSESSED"
    assert temporal_delta["after_status"] == "EXPLICITLY_ABSENT"
    assert any("assessment state" in item for item in rationale)


def test_observed_qualifier_cannot_be_marked_absent():
    import pytest

    with pytest.raises(ValueError, match="observed numeric"):
        represent_claim(
            "The service supports 12 users.",
            qualifier_status={"numeric": "EXPLICITLY_ABSENT"},
        )


def test_geographic_qualifier_is_case_insensitive():
    claim = represent_claim("the service is available in chennai and bengaluru.")
    locations = [item for item in claim.qualifiers if item.kind == "geographic"]
    assert len(locations) == 1
    assert locations[0].value == "in chennai and bengaluru"


def test_generic_environment_terms_are_not_geographic_qualifiers():
    for text in (
        "The service is available in the cloud.",
        "The service runs in production.",
        "The service is deployed in the region.",
        "The service is available to users.",
        "The service is available to customers.",
    ):
        claim = represent_claim(text)
        assert not any(item.kind == "geographic" for item in claim.qualifiers)
    for text in (
        "The service is available in the US.",
        "The service is available in the Hague.",
    ):
        claim = represent_claim(text)
        assert any(item.kind == "geographic" for item in claim.qualifiers)


def test_explicit_supersession_survives_low_lexical_similarity():
    result = reconcile_claims(
        ["The catalog supports 24 users."],
        ["The catalog replaces the previous limit and supports 31 users."],
    )
    assert len(result["transitions"]) == 1
    assert result["transitions"][0]["relation"] == "SUPERSESSION"


def test_supersession_cue_does_not_match_an_unrelated_claim():
    result = reconcile_claims(
        ["The database stores 24 users."],
        ["The catalog replaces the previous limit and supports 31 users."],
    )
    assert {item["relation"] for item in result["transitions"]} == {"INCONCLUSIVE", "NEW"}



def test_reconcile_rejects_non_numeric_boolean_and_non_finite_thresholds():
    import pytest

    for threshold in (True, False, "0.5", None, float("nan"), float("inf"), -0.1, 1.1):
        with pytest.raises(ValueError, match="threshold"):
            reconcile_claims(["A claim exists."], ["A claim exists."], threshold=threshold)


def test_reconcile_rejects_non_numeric_boolean_and_non_finite_ambiguity_margins():
    import pytest

    for margin in (True, False, "0.04", None, float("nan"), float("inf"), -0.1, 1.1):
        with pytest.raises(ValueError, match="ambiguity_margin"):
            reconcile_claims(
                ["A claim exists."],
                ["A claim exists."],
                ambiguity_margin=margin,
            )


def test_explicit_api_removal_matches_shared_named_identifier_below_similarity_threshold():
    cases = [
        (
            "The distutils package is deprecated in Python 3.10.",
            "Python 3.12 removes the distutils package from the standard library; Setuptools continues to provide it as a third-party package.",
            "FACTUAL_MODIFICATION",
        ),
        (
            "The asynchat module was deprecated in Python 3.6.",
            "Python 3.12 removes the asynchat module; the documentation recommends asyncio instead.",
            "SUPERSESSION",
        ),
        (
            "The asyncore module was deprecated in Python 3.6.",
            "Python 3.12 removes the asyncore module; the documentation recommends asyncio instead.",
            "SUPERSESSION",
        ),
        (
            "The imp module provides legacy module-import and loading APIs.",
            "Python 3.12 removes the imp module and documents corresponding importlib replacements for its APIs.",
            "SUPERSESSION",
        ),
        (
            "ConfigParser.readfp is a deprecated method dating from Python 3.2.",
            "Python 3.12 removes ConfigParser.readfp and directs users to read_file().",
            "SUPERSESSION",
        ),
        (
            "configparser exposes the deprecated SafeConfigParser class name.",
            "Python 3.12 removes configparser.SafeConfigParser; users should use ConfigParser.",
            "SUPERSESSION",
        ),
    ]
    for previous, current, expected in cases:
        result = reconcile_claims([previous], [current])
        assert len(result["transitions"]) == 1, (previous, result["transitions"])
        transition = result["transitions"][0]
        assert transition["source_indices"] == (0,) or transition["source_indices"] == [0]
        assert transition["target_indices"] == (0,) or transition["target_indices"] == [0]
        assert transition["relation"] == expected, (previous, transition)


def test_removal_cue_without_shared_named_identifier_does_not_force_lineage():
    result = reconcile_claims(
        ["The database stores customer records."],
        ["Python 3.12 removes the asyncore module."],
    )
    assert {item["relation"] for item in result["transitions"]} == {"INCONCLUSIVE", "NEW"}


def test_plain_removal_is_factual_modification_not_supersession():
    item = _single(reconcile_claims(
        ["The locale module provides the resetlocale() function."],
        ["Python 3.13 removes locale.resetlocale()."],
    ))
    assert item["relation"] == "FACTUAL_MODIFICATION"


def test_removing_cache_invalidation_requirement_while_permitting_it_is_modality_change():
    item = _single(reconcile_claims(
        ["After a successful response to an unsafe request, RFC 7234 requires a cache to invalidate URI references in the Location and Content-Location response fields when present."],
        ["RFC 9111 no longer requires a cache to invalidate the Location and Content-Location URI references after an unsafe request, although it still permits that invalidation."],
    ))
    assert item["relation"] == "POLARITY_OR_MODALITY_CHANGE"
    assert any(
        "prior normative requirement is removed" in rationale
        for rationale in item["rationale"]
    )
