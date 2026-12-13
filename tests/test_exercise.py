"""My Week 3 exercise tests."""
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from api.main import app
from src.pipeline.pipeline import Answer as PipelineAnswer
from src.pipeline.pipeline import Question as PipelineQuestion
from src.pipeline.pipeline import ask_llm_with_retry

client = TestClient(app)


def fake_llm_returning(text):
    """A stand-in for the LLM that always answers `text`."""
    return AsyncMock(return_value=PipelineAnswer(question="q", text=text, cost_usd=0.0001))


def test_ask_rejects_wrong_field_name():
    response = client.post("/ask", json={"q": "hi"})
    assert response.status_code == 422

def test_batched_returns_the_full_contract():
    with patch("api.main._pipeline_ask_llm", fake_llm_returning("42")):
        response = client.post("/ask_batched", json={"question": "Answer?"})
    assert response.status_code == 200
    assert response.json() == {"content": "42", "cost_usd": 0.0001, "retries": 0}


async def test_retry_recovers_on_second_attempt():
    good = PipelineAnswer(question="Hi", text="Recovered.", cost_usd=0.0001)
    flaky = AsyncMock(side_effect=[RuntimeError("blip"), good])
    with patch("src.pipeline.pipeline.ask_llm", flaky), \
         patch("src.pipeline.pipeline.asyncio.sleep", AsyncMock()):
        result = await ask_llm_with_retry(PipelineQuestion(text="Hi"))
    assert flaky.call_count == 2
    assert result.retries == 1
    assert result.text == "Recovered."

def test_rejects_empty_question():
    with patch("api.main._pipeline_ask_llm", fake_llm_returning("x")):
        response = client.post("/ask_batched", json={"question": ""})
    assert response.status_code == 422

def test_rejects_too_long_question():
    with patch("api.main._pipeline_ask_llm", fake_llm_returning("x")):
        response = client.post("/ask_batched", json={"question": "x" * 2001})
    assert response.status_code == 422

def test_batched_returns_the_full_contract():
    with patch("api.main._pipeline_ask_llm", fake_llm_returning("42")):
        response = client.post("/ask_batched", json={"question": "Answer?"})
    assert response.status_code == 200
    body = response.json()
    assert body["content"] == "42"
    assert body["cost_usd"] == 0.0001
    assert body["retries"] == 0


def test_answer_includes_word_count():
    with patch("api.main._pipeline_ask_llm", fake_llm_returning("one two three")):
        response = client.post("/ask_batched", json={"question": "Count?"})
    assert response.json()["word_count"] == 3