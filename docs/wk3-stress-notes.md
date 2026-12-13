# Week 3 stress notes

Setup: API running with `uvicorn api.main:app --reload --port 8000`. An API key was set,
so these runs called the **real LLM** (openai.vocareum.com), not the fake one.

## 1. Bad requests
- What I sent:
  - (a) Broken JSON, missing the closing brace: `{"question": "hi"`
  - (b) Valid JSON with an empty question: `{"question": ""}`
- What happened:
  - (a) **422**, `json_invalid`, "JSON decode error – Expecting ',' delimiter". Rejected before
    our code ran. Correct.
  - (b) **200 OK**. The server log shows `question=''` and a real LLM call. The response was
    `{"content":"Hello! How can I assist you today?","cost_usd":0.0001,"retries":0}`.
    We paid for an LLM call that had no question in it.
- What I'd change: Reject empty questions at the contract level with
  `Field(..., min_length=1)`, so they get a 422 and never reach the LLM.

## 2. A 5,000-character question
- What I sent: `"Explain RAG. " * 385` (about 5,000 characters, an estimated 1,200–1,500 input
  tokens) to the streaming `/ask` endpoint.
- What happened (status, seconds, cost, compared with a one-line question):
  - **200 OK, 24.23 s total.** Accepted without any check.
  - Server log: the LLM call took about 5.2 s (05:17:22.99 → 05:17:28.23). The remaining
    ~19 s was the answer being streamed word by word.
  - A one-line question took about 1.2–4 s for the LLM call (the empty question took 1.2 s;
    stress-test questions took about 3–4 s), and the fastest full request took 2.99 s.
    So the long question took roughly 5–8× longer end to end.
  - Cost: `/ask` does not return `cost_usd`, so I could not read it. Input tokens were
    roughly 200–300× a one-line question, so cost per request is far higher.
    Repeating this would be an easy way to run up the bill.
- What I'd change: Cap the input with `Field(..., max_length=2000)` so it gets a 422.
  Also cap `max_tokens` on the LLM call and log the cost on the streaming endpoint too.

## 3. A disconnect mid-stream
- What I sent: `curl -N --max-time 1.5` to `/ask` with "What is RAG?". Curl gives up after 1.5 s.
- What happened (curl, terminal 1, /health afterwards):
  - curl: `(28) Operation timed out after 1502 milliseconds with 0 bytes received`.
    **No words arrived at all**, because the endpoint waits for the *whole* LLM answer before
    yielding the first word, and that takes longer than 1.5 s.
  - Terminal 1: `ask question='What is RAG?'` and `200 OK` were logged, with no error or traceback.
    No `asked:` completion line followed, so the work appears to have stopped when the
    client left.
  - `/health` afterwards: `{"status":"ok"}`. The server survived the disconnect.
- What I'd change: Stream real tokens from the LLM (`stream=True`) so the first word arrives
  in under a second, instead of faking a stream after the full answer is ready.
  Check `await request.is_disconnected()` inside the generator to stop work for clients who
  have left, and log disconnects explicitly so they're visible.

## 4. 20 requests, 5 at a time
- What I sent: `python scripts/stress_test.py --requests 20 --concurrent 5`
- What happened (succeeded, p50, p95, anything else):
  - **20 / 20 succeeded**, total wall time 76.67 s, **0.26 req/s**.
  - Latency: min 2.99 s, **p50 16.77 s**, **p95 31.61 s**, max 31.61 s.
    With only 20 requests, p95 is effectively the max.
  - The log shows 5 requests starting in the same millisecond (05:18:37.738), so the server
    handled them concurrently and did not block. The time went to the LLM call plus the
    artificial 0.05 s delay per streamed word, not to the server.
  - This used real LLM calls, so 20 requests cost real money.
- What I'd change: Remove the artificial per-word sleep and use real token streaming.
  Add a timeout on the LLM call, a per-client rate limit, and `max_tokens` so p95 stays
  bounded. Re-test with more requests (e.g. 100) for a meaningful p95.

## After the fix (Part 5)
- What I sent: attack 2 again (`-d @/tmp/long.json`), after adding `max_length=2000`.
- What happened: status ____, ____ s
- Change confirmed: long questions are now rejected before reaching the LLM.