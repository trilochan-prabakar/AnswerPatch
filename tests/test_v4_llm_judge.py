import json

import pytest

from axiom import llm


def test_llm_judge_validates_strict_transition_schema(monkeypatch):
    monkeypatch.setenv("AXIOM_LLM_BASE_URL", "https://llm.example.test/v1")
    monkeypatch.setenv("AXIOM_LLM_MODEL", "judge-model")
    monkeypatch.setattr(
        llm,
        "_post_chat_completion",
        lambda payload: {
            "choices": [{"message": {"content": json.dumps({
                "relation": "PARAPHRASE",
                "confidence": 0.93,
                "rationale": "The propositions preserve the same value and scope.",
            })}}],
        },
    )

    result = llm.judge_claim_transition(
        "The service supports 12 users.",
        "12 users are supported by the service.",
    )
    assert result["relation"] == "PARAPHRASE"
    assert result["confidence"] == 0.93


def test_llm_judge_rejects_unsupported_relation(monkeypatch):
    monkeypatch.setenv("AXIOM_LLM_BASE_URL", "https://llm.example.test/v1")
    monkeypatch.setenv("AXIOM_LLM_MODEL", "judge-model")
    monkeypatch.setattr(
        llm,
        "_post_chat_completion",
        lambda payload: {
            "choices": [{"message": {"content": '{"relation":"MAGIC","confidence":1,"rationale":"x"}'}}],
        },
    )

    with pytest.raises(llm.GenerationError, match="invalid transition JSON"):
        llm.judge_claim_transition("Claim A.", "Claim B.")
