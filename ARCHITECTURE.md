# Tomato AI Platform — Architecture

## Goals
A multi-team, OpenAI-compatible LLM gateway with a control plane and a reference refund-resolution agent. The design separates the synchronous inference path from telemetry and evaluation work.

## System overview

```mermaid
flowchart LR
  T[40 Product Teams] --> G[FastAPI Gateway]
  A[Refund Agent] --> G
  G --> AU[API Key Auth]
  AU --> GR[Guardrails]
  GR --> C[Response Cache]
  C --> R[Model Router]
  R --> P1[OpenAI-compatible Provider A]
  R --> P2[Provider B / fallback]
  G -. enqueue .-> Q[Bounded async trace queue]
  Q --> W[Trace writer worker]
  W --> DB[(SQLite trace store)]
  CP[Admin Control Plane] --> DB
  CP --> PR[Prompt Registry]
  CP --> EV[Evaluation runner]
```

## Data plane
- `POST /v1/chat/completions` follows the OpenAI chat-completions request/response shape.
- `GET /v1/models` advertises configured models and Tomato aliases.
- Bearer API-key authentication is required for inference.
- Guardrails enforce a configurable input token ceiling and block a small set of high-risk request patterns. Output email addresses are redacted.
- `tomato/fast` chooses the lowest configured input+output cost profile; `tomato/quality` follows provider priority. Provider errors trigger fallback.
- Successful non-streaming responses are cached in-process for a short TTL. Streaming uses Server-Sent Events and provider pass-through.
- A daily spend ceiling prevents new requests after the configured budget is reached.

## Control plane
- Admin endpoints require `X-Tomato-Admin-Key`.
- Overview, provider readiness, traces, prompt versions, evaluation runs, and runtime config are available under `/admin`.
- Prompt registry stores immutable versions and marks one active version per prompt name.
- The browser dashboard is served at `/`.

## Async telemetry and evals
- Inference enqueues trace records using a non-blocking bounded queue. If full, the gateway drops telemetry rather than delaying user requests.
- A background task persists trace events to SQLite.
- The evaluation runner creates a background job and records baseline structural checks. This is a scaffold for model-graded and dataset-backed evaluations.

## Refund-resolution reference agent
`POST /agent/refund` checks eligibility using a deterministic mock business tool, then invokes the configured model via the same internal gateway completion function. The agent never calls a provider SDK directly. The tool result is passed to the model as context; the model is instructed not to claim an unconfirmed refund.

## Storage and scaling notes
SQLite makes the demo deployable with a persistent disk. For a multi-instance production deployment, replace it with Postgres and move the bounded queue to Redis Streams, SQS, or Kafka; run trace consumers and evaluation workers as independent processes. The in-memory cache should become Redis. Add SSO/RBAC, tenant-level quotas, provider-specific rate limits, encryption, retention controls, and robust token accounting before production use.

## Operational security
- Provider secrets are read from environment variables; never commit keys.
- Change the development API/admin keys before deployment.
- Admin endpoints are protected by a separate key.
- This reference implementation is a starter platform, not a compliance-certified production service.
