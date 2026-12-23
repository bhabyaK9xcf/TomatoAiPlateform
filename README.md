# Tomato AI Platform

A multi-team, OpenAI-compatible LLM gateway with provider routing and fallbacks, a control-plane dashboard, prompt versioning, budgets, caching, guardrails, asynchronous traces, evaluations, and a refund-resolution agent.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
cp .env.example .env
# Add at least one provider API key to .env
uvicorn app.main:app --reload
```

Open http://localhost:8000. API docs are at http://localhost:8000/docs.

## Configure a provider

Set `OPENAI_API_KEY` or `GROQ_API_KEY` in `.env`. Additional OpenAI-compatible providers can be configured using `TOMATO_PROVIDERS_JSON`. Never commit provider keys. The dashboard uses `TOMATO_ADMIN_KEY`; inference uses `TOMATO_API_KEY`.

## Example request

```bash
curl http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer tomato-dev-key" \
  -H "Content-Type: application/json" \
  -H "X-Tomato-Team: support" \
  -d '{"model":"tomato/fast","messages":[{"role":"user","content":"Hello Tomato"}]}'
```

Streaming is supported with `"stream": true`. Use `GET /v1/models` to inspect available models.

## Reference refund agent

```bash
curl http://localhost:8000/agent/refund \
  -H "Authorization: Bearer tomato-dev-key" -H "Content-Type: application/json" \
  -d '{"order_id":"ORD-10482","customer_message":"My item arrived damaged","amount_usd":49.99,"eligible":true}'
```

## Admin
- `GET /admin/overview`
- `GET /admin/traces`
- `GET /admin/prompts`, `POST /admin/prompts`
- `POST /admin/evals/run`, `GET /admin/evals`
- Admin authentication: `X-Tomato-Admin-Key`

## Tests and deployment

```bash
pytest -q
docker build -t tomato-ai-platform .
docker run --env-file .env -p 8000:8000 tomato-ai-platform
```

A Render Blueprint is included in `render.yaml`. Add provider API keys in Render's environment settings and replace all development secrets. Configure a persistent disk for the SQLite database.

See [ARCHITECTURE.md](ARCHITECTURE.md) for data-plane, control-plane, telemetry, evaluation, and scaling details.

## Important limitations

This is a runnable reference implementation. It uses SQLite, an in-process cache, and a bounded asyncio telemetry queue. The baseline evaluation runner checks platform invariants; it is not a semantic LLM judge. Token and cost estimates depend on provider usage metadata where available. For production scale, use Postgres, Redis, independent queue workers, proper tenant RBAC, provider rate limits, and stronger policy enforcement.
