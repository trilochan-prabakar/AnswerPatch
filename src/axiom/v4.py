"""AXIOM V4 qualifier-sensitive claim-lineage reconciliation.

This module is a deterministic, auditable first implementation of the V4
reconciliation contract. Its heuristic confidence values are ranking scores,
not calibrated probabilities. It intentionally abstains when assignment is
ambiguous and does not use text similarity as proof of semantic identity.
"""
from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from typing import Iterable

from .text import normalize, tokens

_TOKEN = re.compile(r"[A-Za-z0-9]+")
_NUMBER = re.compile(
    r"(?P<cmp>at\s+least|no\s+fewer\s+than|more\s+than|greater\s+than|"
    r"over|at\s+most|no\s+more\s+than|less\s+than|under|up\s+to|exactly)?\s*"
    r"(?P<value>[+-]?(?:\d{1,2}:\d{2}|\d{1,3}(?:,\d{3})+|\d+)(?:[.,]\d+)?)\s*(?P<unit>%|percent|percentage|"
    r"milliseconds?|seconds?|minutes?|hours?|days?|weeks?|months?|years?|"
    r"kb|mb|gb|tb|bytes?|users?|requests?|items?|units?)?",
    re.IGNORECASE,
)
_TEMPORAL = re.compile(
    r"\b(?:until|since|from|before|after|during|between|through|by)\s+"
    r"(?:the\s+)?(?:\d{1,4}(?:[-/]\d{1,2}(?:[-/]\d{1,4})?)?|"
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|"
    r"dec(?:ember)?)(?:\s+\d{4})?|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"weekdays?|weekends?|today|tomorrow|yesterday|noon|midnight)"
    r"(?:\s+(?:to|through|and)\s+(?:\d{1,4}|[a-z]+))?",
    re.IGNORECASE,
)
_SCOPE = re.compile(
    r"\b(?:only|exclusively|all|every|each|any|some|most|few|no\s+more\s+than|"
    r"no\s+fewer\s+than|no|at\s+least|at\s+most|except|excluding|"
    r"including|within|outside|enterprise|authenticated|unauthenticated|"
    r"registered|guest|internal|external|consumer|commercial|government|"
    r"public|private)\b",
    re.IGNORECASE,
)
_CONDITION = re.compile(
    r"\b(?:if|unless|provided\s+that|only\s+if|when|whenever|"
    r"subject\s+to|in\s+the\s+event\s+that)\b",
    re.IGNORECASE,
)
_POLARITY = re.compile(
    r"\b(?:not|never|neither|nor|cannot|can't|doesn't|don't|isn't|"
    r"aren't|wasn't|weren't|without|fail(?:s|ed)\s+to)\b",
    re.IGNORECASE,
)
_MODALITY = re.compile(
    r"\b(?:must|shall|required|may|might|could|can|cannot|should|"
    r"possibly|probably|necessarily|certainly|likely|unlikely)\b",
    re.IGNORECASE,
)
_GEO = re.compile(
    r"\b(?:in|within|outside|across|throughout|near)\s+"
    r"(?!the\s+(?:cloud|internet|region|country|city|office|workspace|environment|world|market|organization|company|department|site|area|location|zone|server|database|network|system|service|platform|team|users|customers|employees|function|framework|category|subcategory|namespace|version|api|field|object|controller|policy|identifier|component|section)\b|the\s+[A-Z][A-Za-z]+\s+(?:function|framework|category|subcategory|namespace|version|api|field|object|controller|policy|identifier|component|section)\b|(?:policy|namespace|function|framework|category|subcategory|version|api|field|object|controller|identifier|component|section|resource|selector|request|response)\b|(?:CSF|PR|ID|API|HTTP|TLS|JSON|YAML)\b|a\b|an\b|this\b|that\b|these\b|those\b|our\b|their\b|"
    r"local\b|remote\b|global\b|online\b|cloud\b|internet\b|production\b|"
    r"staging\b|test\b|server\b|database\b|network\b|system\b|service\b|"
    r"platform\b|region\b|country\b|city\b|office\b|workspace\b|environment\b|"
    r"world\b|market\b|organization\b|company\b|department\b|site\b|area\b|"
    r"location\b|zone\b|user\b|users\b|customer\b|customers\b|employee\b|employees\b|team\b|teams\b)"
    r"([A-Z][A-Za-z]+(?:[ -][A-Z][A-Za-z]+){0,3}"
    r"(?:\s+(?:and|or)\s+[A-Z][A-Za-z]+(?:[ -][A-Z][A-Za-z]+){0,3})*)\b",
    re.IGNORECASE,
)
_SUPERSESSION = re.compile(
    r"\b(?:supersedes|superseded by|replaces|replaced by|replaced with|"
    r"renamed to|renamed from|moved to|moves? [\w.-]+ to|moved from|migrates? to|migrated to|"
    r"decomposed into|re-sequenced|incorporates? (?:the )?meaning into|moves? the meaning of [\w.-]+ into|"
    r"recommends? [\w.-]+ instead|replacements? for|directs? users? to|should use|stopped being served)\b", re.I,
)
_REMOVAL = re.compile(
    r"\b(?:removes?|removed|removal|rejects?|rejected|rejection|deprecated|retired|no longer served|stopped being served)\b",
    re.I,
)
_VALUE_CHANGE = re.compile(r"\b(?:changed|increased|decreased|shifted)\s+from\b", re.I)
_NO_LONGER_REQUIRED = re.compile(r"\bno\s+longer\s+requires?\b", re.I)
_PERMISSION_CUE = re.compile(r"\b(?:permits?|allows?|may)\b", re.I)
_VAGUE_TEMPORAL = re.compile(r"\b(?:limited|short|brief|long|extended|temporary|permanent)\s+(?:period|time|duration)\b", re.I)
_EXPLICIT_SPLIT_GROUP = re.compile(r"\b(?:decomposition|decomposed|split into|distributed across|replacement consists of|replaced by|together with)\b", re.I)
_AUTH_NO_REQUIRED = re.compile(r"\b(?:publicly accessible|without authentication|unauthenticated|no authentication)\b", re.I)
_AUTH_REQUIRED = re.compile(r"\b(?:requires? authentication|authentication required|authenticated requests?)\b", re.I)
_CLAUSE_BOUNDARY = re.compile(r";|,\s*(?:but|although|whereas|while|however)\b|\b(?:but|although|whereas|while|however)\b", re.I)
_STOP = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "of", "to", "for", "and", "or", "but", "in", "on", "at", "by", "with",
    "as", "that", "this", "it", "its", "from", "into", "their", "there",
    "has", "have", "had", "does", "do", "did", "will", "would",
    "v", "beta", "alpha", "rc", "version", "period",
}


@dataclass(frozen=True)
class V4Qualifier:
    """One extracted qualifier; unknown and absent are not interchangeable."""

    kind: str
    value: str
    surface: str
    start: int
    end: int
    extraction_method: str = "regex"
    status: str = "OBSERVED"


@dataclass(frozen=True)
class V4Proposition:
    """Versioned, partially structured representation of one claim."""

    text: str
    normalized_text: str
    subject: str | None
    predicate: str | None
    object_value: str | None
    entity_refs: tuple[str, ...]
    content_tokens: tuple[str, ...]
    qualifiers: tuple[V4Qualifier, ...]
    qualifier_status: tuple[tuple[str, str], ...]
    polarity: str
    polarity_basis: str
    modality: tuple[str, ...]
    modality_basis: str
    extraction_warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class V4Transition:
    """A directed transition; endpoint indices refer to input sequence order."""

    source_indices: tuple[int, ...]
    target_indices: tuple[int, ...]
    relation: str
    score: float
    score_kind: str
    rationale: tuple[str, ...]
    qualifier_delta: tuple[dict, ...] = ()


def _canonical_numeric_value(raw: str) -> str:
    """Normalize signed decimals, clock times and conventional thousands separators."""
    value = raw.strip()
    if re.fullmatch(r"\d{1,2}:\d{2}", value):
        hour, minute = value.split(":")
        return f"{int(hour)}:{minute}"
    if "," in value:
        unsigned = value.lstrip("+-")
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+", unsigned):
            value = value.replace(",", "")
        else:
            value = value.replace(",", ".")
    sign = ""
    if value.startswith(("+", "-")):
        sign, value = value[0], value[1:]
    whole, dot, fraction = value.partition(".")
    whole = whole.lstrip("0") or "0"
    fraction = fraction.rstrip("0")
    return sign + whole + (("." + fraction) if fraction else "")


def _is_identifier_number(text: str, match: re.Match) -> bool:
    """Exclude digits embedded in version, API-field and named-identifier tokens."""
    before, after = text[:match.start("value")], text[match.end("value"):]
    if before and before[-1] in "._:/-":
        return True
    if after and after[0] in "_:/-":
        return True
    if after.startswith(".") and len(after) > 1 and after[1].isalnum():
        return True
    if before and before[-1].isalpha() and not before.endswith(" "):
        return True
    if after and after[0].isalpha() and not after.startswith(" "):
        return True
    if re.search(r"\b(?:version|api|identifier|RFC)\s+$", before, re.I):
        return True
    return False


def _unique_qualifiers(text: str) -> tuple[V4Qualifier, ...]:
    found: list[V4Qualifier] = []
    temporal_spans = [(m.start(), m.end()) for m in _TEMPORAL.finditer(text)]
    patterns = (
        ("numeric", _NUMBER),
        ("temporal", _TEMPORAL),
        ("scope", _SCOPE),
        ("condition", _CONDITION),
        ("geographic", _GEO),
    )
    for kind, pattern in patterns:
        for match in pattern.finditer(text):
            if kind == "numeric" and _is_identifier_number(text, match):
                continue
            if kind == "numeric" and len(match.group("value").replace(",", "").replace("+", "").replace("-", "")) == 4 and 1000 <= float(_canonical_numeric_value(match.group("value"))) <= 2999:
                if any(start <= match.start() and match.end() <= end for start, end in temporal_spans):
                    continue
            value = " ".join(match.group(0).lower().split())
            if kind == "numeric":
                value = " ".join(
                    part for part in (
                        (match.group("cmp") or "").lower(),
                        _canonical_numeric_value(match.group("value")),
                        (match.group("unit") or "").lower(),
                    ) if part
                )
            found.append(V4Qualifier(kind, value, match.group(0), match.start(), match.end()))
    # Keep distinct spans: overlapping typed qualifiers are useful (e.g. "only if").
    return tuple(sorted(found, key=lambda item: (item.start, item.end, item.kind)))


def _identifier_tokens(text: str) -> list[str]:
    """Tokenize camelCase and version-like identifiers without losing field names."""
    expanded = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    expanded = re.sub(r"([A-Za-z])(\d)", r"\1 \2", expanded)
    expanded = re.sub(r"(\d)([A-Za-z])", r"\1 \2", expanded)
    return [token.lower() for token in _TOKEN.findall(expanded)]


def _structural_tokens(text: str) -> set[str]:
    """Return lexical structure while excluding stopwords and numeric values."""
    return {
        _canonical_token(token) for token in _identifier_tokens(text)
        if token not in _STOP and not token.isdigit()
    }


def _canonical_token(token: str) -> str:
    """Apply a deliberately small, deterministic inflection normalization."""
    irregular = {
        "supported": "support", "operated": "operate", "changed": "change",
        "managed": "manage", "provided": "provide", "created": "create",
        "retained": "store", "contains": "represent", "contained": "represent",
        "represented": "represent", "identifies": "identify", "identified": "identify",
        "specified": "specify", "specifies": "specify", "stores": "store",
    }
    if token in irregular:
        return irregular[token]
    if token in {"news", "series", "species", "status", "analysis", "business"}:
        return token
    if token.endswith("ies") and len(token) > 4:
        return token[:-3] + "y"
    if token.endswith("s") and len(token) > 3 and not token.endswith(("ss", "us", "is", "ws")):
        return token[:-1]
    return token


def represent_claim(
    text: str,
    *,
    subject: str | None = None,
    predicate: str | None = None,
    object_value: str | None = None,
    entity_refs: Iterable[str] = (),
    qualifier_status: dict[str, str] | None = None,
) -> V4Proposition:
    """Extract typed qualifier cues and preserve optional structured arguments.

    Subject, predicate and object are not guessed by this lexical baseline.
    An upstream extractor may supply them explicitly. Missing qualifier fields
    are marked UNASSESSED, not silently treated as semantically absent.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("claim text must be a non-empty string")
    for name, value in (("subject", subject), ("predicate", predicate), ("object_value", object_value)):
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError(f"{name} must be a non-empty string when supplied")
    entity_refs = tuple(entity_refs)
    if any(not isinstance(item, str) or not item.strip() for item in entity_refs):
        raise ValueError("entity_refs must contain non-empty strings")
    qualifiers = _unique_qualifiers(text)
    polarity_hits = tuple(match.group(0).lower() for match in _POLARITY.finditer(text))
    polarity = "NEGATIVE" if polarity_hits else "POSITIVE"
    modality = tuple(sorted({match.group(0).lower() for match in _MODALITY.finditer(text)}))
    qualifier_tokens = set()
    for item in qualifiers:
        qualifier_tokens.update(_identifier_tokens(item.surface))
    qualifier_tokens.update(_identifier_tokens(" ".join(polarity_hits)))
    qualifier_tokens.update(modality)
    content = tuple(sorted(
        _canonical_token(token) for token in _identifier_tokens(text)
        if token not in _STOP and token not in qualifier_tokens and not token.isdigit()
    ))
    warnings = []
    if re.search(r"\b(?:it|they|this|that|he|she|they)\b", text, re.I):
        warnings.append("possible_unresolved_reference")
    if len(content) < 2:
        warnings.append("sparse_proposition_content")
    if _VAGUE_TEMPORAL.search(text):
        warnings.append("vague_temporal_qualifier")
    if _CLAUSE_BOUNDARY.search(text) and (polarity_hits or modality):
        warnings.append("polarity_or_modality_scope_unresolved")
    if subject is None or predicate is None or object_value is None:
        warnings.append("structured_arguments_not_extracted")
    qualifier_kinds = ("numeric", "temporal", "geographic", "scope", "condition")
    observed = {item.kind for item in qualifiers}
    supplied_status = qualifier_status or {}
    allowed_statuses = {"OBSERVED", "EXPLICITLY_ABSENT", "UNASSESSED"}
    if set(supplied_status) - set(qualifier_kinds):
        raise ValueError("qualifier_status contains an unsupported qualifier kind")
    statuses = []
    for kind in qualifier_kinds:
        status = supplied_status.get(kind, "OBSERVED" if kind in observed else "UNASSESSED")
        if status not in allowed_statuses:
            raise ValueError(f"invalid qualifier status for {kind}")
        if kind in observed and status != "OBSERVED":
            raise ValueError(f"observed {kind} qualifier cannot be marked absent or unassessed")
        statuses.append((kind, status))
    return V4Proposition(
        text=text,
        normalized_text=normalize(text),
        subject=subject,
        predicate=predicate,
        object_value=object_value,
        entity_refs=entity_refs,
        content_tokens=content,
        qualifiers=qualifiers,
        qualifier_status=tuple(statuses),
        polarity=polarity,
        polarity_basis="EXPLICIT_NEGATION_MARKER" if polarity_hits else "DEFAULT_POSITIVE_HEURISTIC",
        modality=modality,
        modality_basis="EXPLICIT_MODALITY_MARKER" if modality else "NO_MODALITY_MARKER_MATCH",
        extraction_warnings=tuple(warnings),
    )


def _jaccard(left: Iterable[str], right: Iterable[str]) -> float:
    a, b = set(left), set(right)
    return len(a & b) / len(a | b) if a or b else 0.0


def _similarity(left: V4Proposition, right: V4Proposition) -> float:
    if left.normalized_text == right.normalized_text:
        return 1.0
    lexical = _jaccard(left.content_tokens, right.content_tokens)
    sequence = SequenceMatcher(None, left.normalized_text, right.normalized_text).ratio()
    return round(0.65 * lexical + 0.35 * sequence, 6)


def _qualifier_map(prop: V4Proposition) -> dict[str, tuple[str, ...]]:
    result: dict[str, list[str]] = {}
    for qualifier in prop.qualifiers:
        result.setdefault(qualifier.kind, []).append(qualifier.value)
    return {key: tuple(sorted(values)) for key, values in result.items()}


def _named_anchor_tokens(text: str) -> set[str]:
    """Extract exact, non-generic lexical anchors for explicit source changes.

    Removal/replacement statements often add explanatory words and version
    qualifiers, lowering whole-sentence similarity even when the named API,
    module or product is unchanged. Exact shared identifiers are candidate
    evidence only; they never establish semantic identity on their own.
    """
    generic = {
        "about", "after", "again", "also", "among", "and", "api", "apis",
        "are", "been", "before", "being", "between", "both", "but", "can",
        "class", "continues", "corresponding", "deprecated", "documentation",
        "does", "each", "from", "function", "functions", "has", "have",
        "instead", "into", "is", "its", "legacy", "module", "modules",
        "more", "most", "new", "not", "old", "only", "package", "packages",
        "part", "provide", "provided", "provides", "replacement", "replacements",
        "removed", "removes", "removal", "same", "should", "standard",
        "third", "this", "those", "to", "tool", "tools", "use", "users",
        "using", "was", "were", "with", "python",
    }
    return {
        token.lower()
        for token in _TOKEN.findall(text)
        if (
            len(token) >= 3
            and not token.isdigit()
            and token.lower() not in generic
            and token.lower() not in _STOP
        )
    }


def _pair_score(
    previous: V4Proposition, current: V4Proposition, threshold: float
) -> float:
    """Allow explicit supersession cues to survive low lexical similarity."""
    score = _similarity(previous, current)
    if (
        (_AUTH_NO_REQUIRED.search(previous.text) and _AUTH_REQUIRED.search(current.text))
        or (_AUTH_REQUIRED.search(previous.text) and _AUTH_NO_REQUIRED.search(current.text))
    ):
        return max(score, min(1.0, threshold + 0.01))
    if _SUPERSESSION.search(current.text) or _REMOVAL.search(current.text):
        shared_anchors = _named_anchor_tokens(previous.text) & _named_anchor_tokens(current.text)
        if shared_anchors:
            return max(score, min(1.0, threshold + 0.01))
    return score


def _qualifier_delta(left: V4Proposition, right: V4Proposition) -> tuple[dict, ...]:
    before, after = _qualifier_map(left), _qualifier_map(right)
    before_status, after_status = dict(left.qualifier_status), dict(right.qualifier_status)
    # Assessment-state changes are part of the audit trail even when no
    # qualifier span was extracted on either side. In particular,
    # UNASSESSED -> EXPLICITLY_ABSENT must not disappear as "no change".
    kinds = set(before_status) | set(after_status) | set(before) | set(after)
    return tuple(
        {
            "kind": kind,
            "before": before.get(kind, ()),
            "after": after.get(kind, ()),
            "before_status": before_status.get(kind, "UNASSESSED"),
            "after_status": after_status.get(kind, "UNASSESSED"),
        }
        for kind in sorted(kinds)
        if (
            before.get(kind, ()) != after.get(kind, ())
            or before_status.get(kind, "UNASSESSED") != after_status.get(kind, "UNASSESSED")
        )
    )


def _classify_pair(left: V4Proposition, right: V4Proposition, score: float) -> tuple[str, tuple[str, ...], tuple[dict, ...]]:
    delta = _qualifier_delta(left, right)
    rationale: list[str] = [f"candidate_similarity={score:.4f}"]
    if (
        (_AUTH_NO_REQUIRED.search(left.text) and _AUTH_REQUIRED.search(right.text))
        or (_AUTH_REQUIRED.search(left.text) and _AUTH_NO_REQUIRED.search(right.text))
    ):
        return "CONTRADICTION", ("authentication requirement changes from public/unauthenticated to authenticated-only, or vice versa",), delta
    if "vague_temporal_qualifier" in left.extraction_warnings or "vague_temporal_qualifier" in right.extraction_warnings:
        if left.text != right.text:
            return "INCONCLUSIVE", ("vague temporal duration language changes without a defined comparison boundary",), delta
    left_scope, right_scope = set(_qualifier_map(left).get("scope", ())), set(_qualifier_map(right).get("scope", ()))
    explicit_scope_contrast = bool(re.search(r"\b(?:whereas|previously|formerly|in contrast)\b", right.text, re.I))
    if (("no" in left_scope and "all" in right_scope) or ("all" in left_scope and "no" in right_scope)) and (
        _jaccard(left.content_tokens, right.content_tokens) >= 0.80 or explicit_scope_contrast
    ):
        return "CONTRADICTION", ("the same selector scope changes between selecting no items and all items",), delta
    if left.normalized_text == right.normalized_text:
        return "UNCHANGED", ("normalized wording is identical",), delta
    if _VALUE_CHANGE.search(right.text):
        return "FACTUAL_MODIFICATION", ("source text explicitly states that an attribute value changed",), delta
    if (
        _NO_LONGER_REQUIRED.search(right.text)
        and re.search(r"\brequires?\b", left.text, re.I)
        and _PERMISSION_CUE.search(right.text)
    ):
        return "POLARITY_OR_MODALITY_CHANGE", (
            "a prior normative requirement is removed while the action remains permitted",
        ), delta
    scope_unresolved = (
        "polarity_or_modality_scope_unresolved" in left.extraction_warnings
        or "polarity_or_modality_scope_unresolved" in right.extraction_warnings
    )
    if (
        scope_unresolved
        and (left.polarity != right.polarity or left.modality != right.modality)
        and not _SUPERSESSION.search(right.text)
    ):
        return "INCONCLUSIVE", (
            "polarity or modality changes in a multi-clause claim whose operator scope is not resolved",
        ), delta
    if left.polarity != right.polarity:
        rationale.append("polarity marker changed")
        if set(left.content_tokens) == set(right.content_tokens) and not delta and left.modality == right.modality:
            rationale.append("same proposition and qualifiers with reversed polarity")
            return "CONTRADICTION", tuple(rationale), delta
        return "POLARITY_OR_MODALITY_CHANGE", tuple(rationale), delta
    if _SUPERSESSION.search(right.text):
        rationale.append("explicit supersession or replacement cue in target claim")
        return "SUPERSESSION", tuple(rationale), delta
    if left.modality != right.modality:
        rationale.append("modality markers changed")
        return "POLARITY_OR_MODALITY_CHANGE", tuple(rationale), delta
    if _REMOVAL.search(right.text):
        rationale.append("explicit removal or deprecation status change in target claim")
        return "FACTUAL_MODIFICATION", tuple(rationale), delta
    value_changed = {
        item["kind"] for item in delta
        if item["before"] != item["after"]
    }
    assessment_changed = any(
        item.get("before_status") != item.get("after_status")
        and not item.get("before") and not item.get("after")
        for item in delta
    )
    if assessment_changed:
        rationale.append("qualifier assessment state changed; continuity is inconclusive until the qualifier is assessed")
        return "INCONCLUSIVE", tuple(rationale), delta
    if "numeric" in value_changed:
        rationale.append("numeric value, comparator or unit changed")
        return "FACTUAL_MODIFICATION", tuple(rationale), delta
    if value_changed:
        rationale.append("truth-condition-bearing qualifier changed")
        return "QUALIFICATION", tuple(rationale), delta
    old_tokens, new_tokens = set(left.content_tokens), set(right.content_tokens)
    if old_tokens and old_tokens < new_tokens and _jaccard(old_tokens, new_tokens) >= 0.55:
        rationale.append("target adds compatible lexical content")
        return "REFINEMENT", tuple(rationale), delta
    if score >= 0.45:
        rationale.append("no extracted truth-condition qualifier conflict")
        return "PARAPHRASE", tuple(rationale), delta
    return "INCONCLUSIVE", ("insufficient structured evidence for continuity",), delta


def _explicit_split_group(
    old: V4Proposition, candidates: list[int], current: list[V4Proposition]
) -> tuple[int, ...] | None:
    """Recognize source-explicit decompositions while requiring distinct target content."""
    if len(candidates) < 2 or not all(_EXPLICIT_SPLIT_GROUP.search(current[index].text) for index in candidates):
        return None
    old_tokens = _structural_tokens(old.text)
    target_sets = [_structural_tokens(current[index].text) for index in candidates]
    if any(_jaccard(old_tokens, target) < 0.20 for target in target_sets):
        return None
    for position, target in enumerate(target_sets):
        other_union = set().union(*(items for i, items in enumerate(target_sets) if i != position))
        if not (target - other_union - old_tokens):
            return None
    return tuple(candidates)


def _split_merge_candidates(
    previous: list[V4Proposition], current: list[V4Proposition], threshold: float
) -> tuple[list[V4Transition], set[int], set[int]]:
    transitions: list[V4Transition] = []
    used_old: set[int] = set()
    used_new: set[int] = set()
    matrix = [[_similarity(old, new) for new in current] for old in previous]

    # Split: one old proposition is covered by a set of two or more target propositions.
    for old_index, old in enumerate(previous):
        if old_index in used_old:
            continue
        candidates = [
            index for index, score in enumerate(matrix[old_index])
            if index not in used_new and (
                score >= max(0.25, threshold * 0.55)
                or (
                    _EXPLICIT_SPLIT_GROUP.search(current[index].text)
                    and _jaccard(old.content_tokens, current[index].content_tokens) >= 0.20
                )
            )
        ]
        if len(candidates) < 2:
            continue
        old_tokens = _structural_tokens(old.text)
        explicit_group = _explicit_split_group(old, candidates, current)
        if explicit_group is not None:
            group_tokens = set(token for index in explicit_group for token in _structural_tokens(current[index].text))
            coverage = _jaccard(old_tokens, group_tokens)
            transitions.append(V4Transition(
                (old_index,), explicit_group, "SPLIT", round(coverage, 4), "explicit_source_change_cue",
                ("source text explicitly identifies a decomposition or multi-field replacement across the target group",),
            ))
            used_old.add(old_index)
            used_new.update(explicit_group)
            continue
        best_group = None
        # Prefer the smallest qualifying group. This prevents an extra,
        # merely similar target from being swept into a split after two
        # targets already explain the predecessor.
        from itertools import combinations
        for group_size in range(2, len(candidates) + 1):
            qualifying = []
            for group in combinations(candidates, group_size):
                combined = set(token for index in group for token in _structural_tokens(current[index].text))
                distinct = all(
                    _jaccard(_structural_tokens(current[a].text), _structural_tokens(current[b].text)) < 0.82
                    for pos, a in enumerate(group) for b in group[pos + 1:]
                )
                coverage = _jaccard(old_tokens, combined)
                best_single_coverage = max(
                    (_jaccard(old_tokens, _structural_tokens(current[index].text)) for index in group),
                    default=0.0,
                )
                if distinct and coverage >= 0.50 and coverage - best_single_coverage >= 0.05:
                    qualifying.append((coverage, coverage - best_single_coverage, tuple(group)))
            if qualifying:
                best_group = max(qualifying, key=lambda item: (item[0], item[1], tuple(-i for i in item[2])))
                break
        if best_group is not None:
            coverage, _, group = best_group
            transitions.append(V4Transition(
                (old_index,), group, "SPLIT", round(coverage, 4), "heuristic_score",
                ("smallest qualifying target group jointly covers prior proposition content",),
            ))
            used_old.add(old_index)
            used_new.update(group)

    # Merge: two or more old propositions are jointly covered by one target proposition.
    for new_index, new in enumerate(current):
        if new_index in used_new:
            continue
        candidates = [
            index for index, row in enumerate(matrix)
            if row[new_index] >= max(0.25, threshold * 0.55) and index not in used_old
        ]
        if len(candidates) < 2:
            continue
        target_tokens = _structural_tokens(new.text)
        best_group = None
        from itertools import combinations
        for group_size in range(2, len(candidates) + 1):
            qualifying = []
            for group in combinations(candidates, group_size):
                combined = set(token for index in group for token in _structural_tokens(previous[index].text))
                distinct = all(
                    _jaccard(_structural_tokens(previous[a].text), _structural_tokens(previous[b].text)) < 0.82
                    for pos, a in enumerate(group) for b in group[pos + 1:]
                )
                coverage = _jaccard(target_tokens, combined)
                best_single_coverage = max(
                    (_jaccard(target_tokens, _structural_tokens(previous[index].text)) for index in group),
                    default=0.0,
                )
                if distinct and coverage >= 0.50 and coverage - best_single_coverage >= 0.05:
                    qualifying.append((coverage, coverage - best_single_coverage, tuple(group)))
            if qualifying:
                best_group = max(qualifying, key=lambda item: (item[0], item[1], tuple(-i for i in item[2])))
                break
        if best_group is not None:
            coverage, _, group = best_group
            transitions.append(V4Transition(
                group, (new_index,), "MERGE", round(coverage, 4), "heuristic_score",
                ("smallest qualifying predecessor group jointly covers target proposition content",),
            ))
            used_old.update(group)
            used_new.add(new_index)
    return transitions, used_old, used_new


def _maximum_weight_matching(
    scores: list[list[float]], threshold: float
) -> list[tuple[int, int]]:
    """Return a maximum-weight one-to-one assignment using the Hungarian method."""
    if not isinstance(threshold, (int, float)) or isinstance(threshold, bool) or not math.isfinite(threshold) or not 0.0 <= threshold <= 1.0:
        raise ValueError("threshold must be a finite number between 0 and 1")
    row_count = len(scores)
    if not row_count:
        return []
    if any(not isinstance(row, (list, tuple)) for row in scores):
        raise ValueError("score matrix rows must be sequences")
    column_count = len(scores[0])
    if any(len(row) != column_count for row in scores):
        raise ValueError("score matrix must be rectangular")
    if any(
        not isinstance(score, (int, float)) or isinstance(score, bool)
        or not math.isfinite(score) or not 0.0 <= score <= 1.0
        for row in scores for score in row
    ):
        raise ValueError("score matrix values must be finite numbers between 0 and 1")
    if not column_count:
        return []
    size = max(row_count, column_count)
    costs = [
        [
            1.0 - scores[i][j]
            if i < row_count and j < column_count and scores[i][j] >= threshold
            else 1.0
            for j in range(size)
        ]
        for i in range(size)
    ]
    # Hungarian minimization with 1-based potentials and augmenting paths.
    u = [0.0] * (size + 1)
    v = [0.0] * (size + 1)
    p = [0] * (size + 1)
    way = [0] * (size + 1)
    for i in range(1, size + 1):
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (size + 1)
        used = [False] * (size + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = float("inf")
            j1 = 0
            for j in range(1, size + 1):
                if used[j]:
                    continue
                cur = costs[i0 - 1][j - 1] - u[i0] - v[j]
                if cur < minv[j]:
                    minv[j] = cur
                    way[j] = j0
                if minv[j] < delta:
                    delta = minv[j]
                    j1 = j
            for j in range(size + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    matches = []
    for j in range(1, size + 1):
        i = p[j]
        if i and i <= row_count and j <= column_count:
            if scores[i - 1][j - 1] >= threshold:
                matches.append((i - 1, j - 1))
    return sorted(matches)


def reconcile_claims(
    previous_claims: Iterable[str],
    current_claims: Iterable[str],
    *,
    threshold: float = 0.48,
    ambiguity_margin: float = 0.04,
    retirement_evidence: dict[int | str, str] | None = None,
) -> dict:
    """Reconcile two ordered claim sets with explicit qualifier checks and abstention.

    Returned scores are heuristic ranking scores, not calibrated probabilities.
    Structural split/merge detection is conservative and remains a research
    heuristic pending benchmark evaluation.
    """
    for name, value in (("threshold", threshold), ("ambiguity_margin", ambiguity_margin)):
        if (
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not math.isfinite(value)
            or not 0.0 <= value <= 1.0
        ):
            raise ValueError(f"{name} must be a finite number between 0 and 1")
    previous = [represent_claim(text) for text in previous_claims]
    current = [represent_claim(text) for text in current_claims]
    explicit_retirements: dict[int, str] = {}
    if retirement_evidence is not None:
        if not isinstance(retirement_evidence, dict):
            raise ValueError("retirement_evidence must be an object mapping previous claim indices to evidence")
        for raw_index, evidence in retirement_evidence.items():
            if type(raw_index) is int:
                index = raw_index
            elif isinstance(raw_index, str) and raw_index.isdecimal():
                index = int(raw_index)
            else:
                raise ValueError("retirement_evidence keys must be non-negative integer claim indices")
            if not 0 <= index < len(previous):
                raise ValueError(f"retirement_evidence index {index} is out of range")
            if not isinstance(evidence, str) or not evidence.strip():
                raise ValueError(f"retirement_evidence for claim {index} must be non-empty text")
            if index in explicit_retirements:
                raise ValueError(f"duplicate retirement_evidence index {index}")
            explicit_retirements[index] = evidence.strip()
    transitions, used_old, used_new = _split_merge_candidates(previous, current, threshold)
    old_indices = [index for index in range(len(previous)) if index not in used_old]
    new_indices = [index for index in range(len(current)) if index not in used_new]
    score_matrix = [
        [_pair_score(previous[old_index], current[new_index], threshold) for new_index in new_indices]
        for old_index in old_indices
    ]
    assignments = _maximum_weight_matching(score_matrix, threshold)
    assigned_old: set[int] = set()
    assigned_new: set[int] = set()
    for local_old, local_new in assignments:
        old_index = old_indices[local_old]
        new_index = new_indices[local_new]
        score = score_matrix[local_old][local_new]
        old_alternatives = [
            score_matrix[local_old][column]
            for column in range(len(new_indices))
            if column != local_new and score_matrix[local_old][column] >= threshold
        ]
        new_alternatives = [
            score_matrix[row][local_new]
            for row in range(len(old_indices))
            if row != local_old and score_matrix[row][local_new] >= threshold
        ]
        if ((old_alternatives and score - max(old_alternatives) <= ambiguity_margin)
                or (new_alternatives and score - max(new_alternatives) <= ambiguity_margin)):
            transitions.append(V4Transition(
                (old_index,), (new_index,), "INCONCLUSIVE", round(score, 4), "heuristic_score",
                ("competing candidate assignments are within the ambiguity margin",),
                _qualifier_delta(previous[old_index], current[new_index]),
            ))
        else:
            relation, rationale, delta = _classify_pair(previous[old_index], current[new_index], score)
            transitions.append(V4Transition(
                (old_index,), (new_index,), relation, round(score, 4), "heuristic_score", rationale, delta,
            ))
        assigned_old.add(old_index)
        assigned_new.add(new_index)

    used_old.update(assigned_old)
    used_new.update(assigned_new)
    low_candidate_threshold = max(0.20, threshold * 0.75)
    for old_index in range(len(previous)):
        if old_index in used_old:
            continue
        ranked_available = sorted(
            ((_pair_score(previous[old_index], current[new_index], threshold), new_index)
             for new_index in range(len(current)) if new_index not in used_new),
            key=lambda item: (-item[0], item[1]),
        )
        ranked_claimed = sorted(
            ((_pair_score(previous[old_index], current[new_index], threshold), new_index)
             for new_index in range(len(current)) if new_index in used_new),
            key=lambda item: (-item[0], item[1]),
        )
        if ranked_available and ranked_available[0][0] >= low_candidate_threshold:
            score, new_index = ranked_available[0]
            transitions.append(V4Transition(
                (old_index,), (new_index,), "INCONCLUSIVE", round(score, 4), "heuristic_score",
                ("best unassigned candidate is below the reconciliation threshold; abstaining rather than forcing withdrawal",),
                _qualifier_delta(previous[old_index], current[new_index]),
            ))
            used_old.add(old_index)
            used_new.add(new_index)
        elif ranked_claimed and ranked_claimed[0][0] >= low_candidate_threshold:
            score, _ = ranked_claimed[0]
            transitions.append(V4Transition(
                (old_index,), (), "INCONCLUSIVE", round(score, 4), "heuristic_score",
                ("plausible successor is already assigned to another predecessor; refusing a duplicate one-to-one link",),
            ))
            used_old.add(old_index)
        elif old_index in explicit_retirements:
            transitions.append(V4Transition(
                (old_index,), (), "WITHDRAWAL", 1.0, "explicit_retirement_evidence",
                ("explicit retirement evidence supplied: " + explicit_retirements[old_index],),
            ))
            used_old.add(old_index)
        else:
            transitions.append(V4Transition(
                (old_index,), (), "INCONCLUSIVE", 0.0, "absence_is_not_evidence",
                ("no plausible successor appears in the supplied current claim set, but omission alone does not establish withdrawal",),
            ))
            used_old.add(old_index)
    for new_index in range(len(current)):
        if new_index in used_new:
            continue
        ranked = sorted(
            ((_pair_score(item, current[new_index], threshold), old_index)
             for old_index, item in enumerate(previous) if old_index not in used_old),
            key=lambda item: (-item[0], item[1]),
        )
        if ranked and ranked[0][0] >= low_candidate_threshold:
            score, old_index = ranked[0]
            transitions.append(V4Transition(
                (old_index,), (new_index,), "INCONCLUSIVE", round(score, 4), "heuristic_score",
                ("best predecessor is below the reconciliation threshold; abstaining rather than forcing a new lineage",),
                _qualifier_delta(previous[old_index], current[new_index]),
            ))
            used_new.add(new_index)
            used_old.add(old_index)
        else:
            transitions.append(V4Transition(
                (), (new_index,), "NEW", 1.0, "rule",
                ("no plausible predecessor candidate was identified",),
            ))
            used_new.add(new_index)
    transitions.sort(key=lambda item: (
        item.source_indices[0] if item.source_indices else len(previous) + 1,
        item.target_indices[0] if item.target_indices else len(current) + 1,
        item.relation,
    ))
    return {
        "algorithm": "axiom-v4-qualifier-sensitive-heuristic-0.4",
        "score_semantics": "heuristic_score_not_probability",
        "previous_count": len(previous),
        "current_count": len(current),
        "retirement_evidence_supplied": {str(index): evidence for index, evidence in sorted(explicit_retirements.items())},
        "transitions": [asdict(item) for item in transitions],
        "previous_representations": [asdict(item) for item in previous],
        "current_representations": [asdict(item) for item in current],
    }
