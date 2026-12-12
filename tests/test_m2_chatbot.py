import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from fastapi import FastAPI
from backend.app.api.chatbot import router
from backend.app.schemas.chatbot import ChatbotRequest, ChatbotResponse
from modules.chatbot.retrieval import load_knowledge, retrieve
from modules.chatbot.service import ChatbotError, answer_question

api_test_app = FastAPI()
api_test_app.include_router(router)
client = TestClient(api_test_app)


def test_load_existing_json_once():
    load_knowledge.cache_clear()
    data = load_knowledge()
    assert len(data["patches"]) == 2061
    assert len(data["faq_entries"]) == 38
    assert load_knowledge() is data


@pytest.mark.parametrize("question,source", [
    ("What is Dryad AI?", "data/grid.geojson"),
    ("How does forest mortality prediction work?", "data/processed/m1_model_card.json"),
    ("What is NDVI?", "data/processed/vegetation/vegetation.geojson"),
    ("How is ignition risk calculated?", "data/processed/m3_model_card.json"),
    ("What fire monitoring data is used?", "data/processed/fires_in_box.csv"),
    ("How does risk-aware routing work?", "data/eval/routing_eval_20261211T223837Z_search.csv"),
])
def test_module_retrieval(question, source):
    result = retrieve(question)
    assert result["kind"] == "faq"
    assert source in result["sources"]


def test_exact_patch_lookup_returns_real_values():
    result = retrieve("What does patch P_r000_c024 indicate?")
    assert result["kind"] == "patch"
    assert result["evidence"]["record"] == load_knowledge()["patches"]["P_r000_c024"]


def test_unknown_patch_is_handled_without_model():
    result = retrieve("Tell me about P_r999_c999")
    assert result["kind"] == "missing_patch"
    with patch.dict(os.environ, {}, clear=True), patch("modules.chatbot.service._groq_completion") as call:
        reply = answer_question("Tell me about P_r999_c999")
    assert "couldn't find patch" in reply["answer"]
    call.assert_not_called()


def test_missing_patch_values_are_null_not_zero():
    record = load_knowledge()["patches"]["P_r000_c023"]
    assert "vegetation" in record
    assert any(value is None for value in record["vegetation"].values()) or any(value is None for value in record["static_terrain_and_fuel"].values())


def test_unsupported_question_does_not_call_groq():
    with patch("modules.chatbot.service._groq_completion") as call:
        result = answer_question("What is the capital of France?")
    assert result["success"] is True
    assert "couldn't find supporting information" in result["answer"]
    assert result["sources"] == []
    call.assert_not_called()


def test_no_key_and_no_key_disclosure():
    with patch.dict(os.environ, {}, clear=True):
        with pytest.raises(ChatbotError) as error:
            answer_question("What is NDVI?")
    assert error.value.status_code == 503
    assert "GROQ_API_KEY" not in str(error.value)


def test_groq_error_is_friendly():
    with patch.dict(os.environ, {"GROQ_API_KEY": "test-only-secret"}), patch("modules.chatbot.service._groq_completion", side_effect=RuntimeError("provider details")):
        with pytest.raises(ChatbotError) as error:
            answer_question("What is NDVI?")
    assert error.value.status_code == 502
    assert "provider details" not in str(error.value)
    assert "test-only-secret" not in str(error.value)


def test_response_schema_and_endpoint_mock():
    class Message:
        content = "NDVI is a normalized vegetation index."
    class Choice:
        message = Message()
    class Completion:
        choices = [Choice()]
    with patch.dict(os.environ, {"GROQ_API_KEY": "test-only-secret"}), patch("modules.chatbot.service._groq_completion", return_value=Completion()):
        response = client.post("/api/v1/chatbot", json={"question": "What is NDVI?"})
    assert response.status_code == 200
    parsed = ChatbotResponse(**response.json())
    assert parsed.success and parsed.sources
    assert ChatbotRequest(question="What is NDVI?").question
    assert client.get("/chatbot").status_code == 200


def test_patch_missing_value_prompt_has_no_zero_assumption():
    from modules.chatbot.service import SYSTEM_PROMPT
    assert "never zero" in SYSTEM_PROMPT
    assert "Do not routinely append disclaimers" in SYSTEM_PROMPT
    assert "live fires, current weather" in SYSTEM_PROMPT
    assert "Do not put source file paths" in SYSTEM_PROMPT
