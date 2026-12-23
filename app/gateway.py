import asyncio
import hashlib
import json
import time
import uuid
from datetime import datetime, timezone
from .config import settings
from .guardrails import check_request, estimate_tokens, redact_output, GuardrailError
from .providers import ProviderClient, ProviderError, supports_model

_clients = {p.name: ProviderClient(p) for p in settings.providers}
_cache: dict[str, tuple[float, dict]] = {}
_trace_queue: asyncio.Queue = asyncio.Queue(maxsize=settings.trace_queue_size)
_trace_task = None
_dropped_traces = 0

def _cache_key(payload):
    clean = {k: v for k, v in payload.items() if k not in ("stream", "user", "metadata")}
    return hashlib.sha256(json.dumps(clean, sort_keys=True, default=str).encode()).hexdigest()

async def trace_writer(store):
    global _dropped_traces
    while True:
        item = await _trace_queue.get()
        try:
            await asyncio.to_thread(store.add_trace, item)
        except Exception:
            _dropped_traces += 1
        finally:
            _trace_queue.task_done()

def start_trace_writer(store):
    global _trace_task
    if _trace_task is None or _trace_task.done():
        _trace_task = asyncio.create_task(trace_writer(store))

def enqueue_trace(item):
    global _dropped_traces
    try:
        _trace_queue.put_nowait(item)
    except asyncio.QueueFull:
        _dropped_traces += 1

def route_candidates(model: str):
    requested = model
    if model.startswith("tomato/"):
        requested = model.split("/", 1)[1]
        if requested == "fast":
            return sorted(settings.providers, key=lambda p: (p.cost_per_1k_input + p.cost_per_1k_output, p.priority))
        if requested == "quality":
            return sorted(settings.providers, key=lambda p: p.priority)
    return [p for p in settings.providers if supports_model(p, requested)]

def estimate_cost(provider, input_tokens, output_tokens):
    return (input_tokens * provider.cost_per_1k_input + output_tokens * provider.cost_per_1k_output) / 1000

async def chat_completion(payload: dict, store, team="unknown"):
    started = time.perf_counter()
    trace_id = str(uuid.uuid4())
    messages = payload.get("messages") or []
    check_request(messages, settings.max_request_tokens)
    model = payload.get("model") or settings.default_model
    cache_key = _cache_key({**payload, "model": model, "_team": team})
    cached = _cache.get(cache_key)
    if cached and cached[0] > time.time():
        result = dict(cached[1])
        result["id"] = "chatcmpl-" + trace_id
        enqueue_trace(_trace(trace_id, team, model, "cache", "success", started, 0, 0, 0, True, None))
        return result, True
    candidates = route_candidates(model)
    if not candidates:
        raise ProviderError(f"No configured provider supports model '{model}'. Configure TOMATO_PROVIDERS_JSON or a provider API key.")
    if store.spend_today() >= settings.daily_budget_usd:
        raise GuardrailError("Daily Tomato LLM budget has been reached.")
    errors = []
    input_tokens = estimate_tokens(messages)
    for provider in candidates:
        provider_model = model.split("/", 1)[-1] if model.startswith("tomato/") else model
        if provider_model in ("fast", "quality"):
            provider_model = provider.models[0] if provider.models and provider.models[0] != "*" else "gpt-4o-mini"
        request = {**payload, "model": provider_model, "stream": False}
        try:
            result = await _clients[provider.name].complete(request)
            choice = (result.get("choices") or [{}])[0]
            content = choice.get("message", {}).get("content")
            if isinstance(content, str):
                choice["message"]["content"] = redact_output(content)
            usage = result.get("usage") or {}
            in_tok = int(usage.get("prompt_tokens", input_tokens))
            out_tok = int(usage.get("completion_tokens", max(1, len(str(content or "")) // 4)))
            cost = estimate_cost(provider, in_tok, out_tok)
            result["model"] = model
            result["tomato"] = {"provider": provider.name, "trace_id": trace_id, "cache_hit": False}
            _cache[cache_key] = (time.time() + settings.cache_ttl_seconds, result)
            enqueue_trace(_trace(trace_id, team, model, provider.name, "success", started, in_tok, out_tok, cost, False, None))
            return result, False
        except ProviderError as exc:
            errors.append(str(exc))
    enqueue_trace(_trace(trace_id, team, model, "none", "error", started, input_tokens, 0, 0, False, "; ".join(errors)[:1000]))
    raise ProviderError("All configured providers failed: " + " | ".join(errors))

def _trace(trace_id, team, model, provider, status, started, input_tokens, output_tokens, cost, cache_hit, error):
    return {"id": trace_id, "created_at": datetime.now(timezone.utc).isoformat(),
            "team": team, "model": model, "provider": provider, "status": status,
            "latency_ms": round((time.perf_counter()-started)*1000, 2),
            "input_tokens": input_tokens, "output_tokens": output_tokens,
            "cost_usd": round(cost, 8), "cache_hit": int(cache_hit), "error": error}
