"""api/main.py — Capstone API.

W3: wraps the W2 async pipeline behind a stable HTTP contract (ADR 0002).
W4: /ask_batched uses tool-calling to return confidence and sources (additive, schema v1).

Run with:
    uvicorn api.main:app --reload --port 8000

Hit with curl:
    curl -X POST http://localhost:8000/ask_batched \
         -H "Content-Type: application/json" \
         -d '{"question": "What is RAG?"}'
"""
import asyncio
import json
import logging

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

# W2 pipeline — the underlying engine
from src.pipeline.pipeline import ask_llm as _pipeline_ask_llm
from src.pipeline.pipeline import Question as _PipelineQuestion

from src.pipeline.settings import Settings
from src.pipeline.cost import cost_from_usage

settings = Settings()
MODEL = settings.model
if not settings.use_fake:
    from src.pipeline.pipeline import _client as client


logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)s  %(message)s")
log = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Public API models — locked in ADR 0002 (W4 changes are additive only)
# ─────────────────────────────────────────────────────────────────────────────
class Question(BaseModel):
    """Public request shape — locked in ADR 0002."""
    question: str = Field(..., min_length=1, max_length=2000)


class Answer(BaseModel):
    """Public response shape — locked in ADR 0002."""
    content: str
    cost_usd: float
    retries: int
    word_count: int = 0
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    sources: list[str] = []
    schema_version: str = "v1"


# ─────────────────────────────────────────────────────────────────────────────
# W4 — tool-calling
# ─────────────────────────────────────────────────────────────────────────────
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "answer_question",
            "description": "Return a structured answer to the user's question.",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string"},
                    "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                    "sources": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["content", "confidence", "sources"],
            },
        },
    }
]


async def ask_llm(question: str, *, tries: int = 3) -> Answer:
    """Ask the model via a forced tool call; retry with 1s, 2s backoff."""
    # No API key: use the pipeline's stand-in model
    if settings.use_fake:
        r = await _pipeline_ask_llm(_PipelineQuestion(text=question))
        return Answer(
            content=r.text,
            cost_usd=r.cost_usd,
            retries=r.retries,
            word_count=len(r.text.split()),
        )

    for attempt in range(tries):
        try:
            resp = await client.chat.completions.create(
                model=MODEL,
                messages=[{"role": "user", "content": question}],
                tools=TOOLS,
                tool_choice={"type": "function", "function": {"name": "answer_question"}},
            )
            call = resp.choices[0].message.tool_calls[0]
            args = json.loads(call.function.arguments)
            return Answer(
                content=args["content"],
                confidence=args["confidence"],
                sources=args["sources"],
                cost_usd=cost_from_usage(MODEL, resp.usage),
                retries=attempt,
                word_count=len(args["content"].split()),
                schema_version="v1",
            )
        except Exception:
            if attempt == tries - 1:
                raise
            await asyncio.sleep(2 ** attempt)
    raise RuntimeError("unreachable")


app = FastAPI(
    title="Capstone API",
    description="Wraps the W2 async pipeline. Contract locked in ADR 0002 (W3); internals upgraded W4+.",
    version="1.0.0",
)


# ─────────────────────────────────────────────────────────────────────────────
# /ask_batched — non-streaming endpoint
# ─────────────────────────────────────────────────────────────────────────────
@app.post("/ask_batched", response_model=Answer)
async def ask_batched(q: Question) -> Answer:
    """Non-streaming. Returns the full Answer in a single JSON body."""
    log.info("ask_batched  question=%r", q.question[:80])
    return await ask_llm(q.question)


# ─────────────────────────────────────────────────────────────────────────────
# /health — liveness probe
# ─────────────────────────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "ok"}


# ─────────────────────────────────────────────────────────────────────────────
# /ask — streaming endpoint (the contracted one)
# ─────────────────────────────────────────────────────────────────────────────
async def stream_answer(question_text: str):
    """Yield the answer as the model produces it (real end-to-end stream)."""
    # No API key: fall back to word-by-word from the stand-in model
    if settings.use_fake:
        r = await _pipeline_ask_llm(_PipelineQuestion(text=question_text))
        for word in r.text.split(" "):
            yield word + " "
            await asyncio.sleep(0.05)
        return

    stream = await client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": question_text}],
        stream=True,
        stream_options={"include_usage": True},
    )
    async for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content

@app.post("/ask")
async def ask(q: Question):
    """Streaming /ask — the contracted endpoint."""
    log.info("ask  question=%r", q.question[:80])
    return StreamingResponse(
        stream_answer(q.question),
        media_type="text/plain",
    )