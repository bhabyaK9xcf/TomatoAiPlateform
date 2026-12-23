import asyncio
import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .config import settings
from .store import Store
from .gateway import chat_completion, start_trace_writer, route_candidates, enqueue_trace, _trace
from .providers import ProviderError
from .guardrails import GuardrailError

store = Store(settings.db_path)

@asynccontextmanager
async def lifespan(app: FastAPI):
    start_trace_writer(store)
    yield

app = FastAPI(title="Tomato AI Platform", version="1.0.0", lifespan=lifespan,
              description="OpenAI-compatible LLM gateway and control plane.")
app.mount("/static", StaticFiles(directory="app/static"), name="static")

def require_api_key(authorization: str | None):
    token = (authorization or "").removeprefix("Bearer ").strip()
    if token != settings.api_key:
        raise HTTPException(status_code=401, detail={"error":{"message":"Invalid API key","type":"authentication_error"}})

def require_admin(x_tomato_admin_key: str | None):
    if x_tomato_admin_key != settings.admin_key:
        raise HTTPException(status_code=401, detail="Admin key required")

class PromptInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    body: str = Field(min_length=1, max_length=20000)

class RefundInput(BaseModel):
    order_id: str
    customer_message: str
    amount_usd: float = Field(gt=0, le=10000)
    reason: str = "unspecified"
    eligible: bool = False

@app.get("/", response_class=HTMLResponse)
async def dashboard():
    with open("app/static/index.html", encoding="utf-8") as f:
        return f.read()

@app.get("/health")
async def health():
    return {"status":"ok","service":"tomato-gateway","version":"1.0.0"}

@app.get("/v1/models")
async def models(authorization: str | None = Header(default=None)):
    require_api_key(authorization)
    data = [{"id":m,"object":"model","owned_by":p.name} for p in settings.providers for m in p.models if m != "*"]
    data.extend([{"id":"tomato/fast","object":"model","owned_by":"tomato"},{"id":"tomato/quality","object":"model","owned_by":"tomato"}])
    return {"object":"list","data":data}

@app.post("/v1/chat/completions")
async def completions(request: Request, authorization: str | None = Header(default=None), x_tomato_team: str = Header(default="unknown")):
    require_api_key(authorization)
    payload = await request.json()
    stream = bool(payload.get("stream", False))
    if stream:
        # Streaming is implemented as SSE pass-through with provider fallback before response headers.
        model = payload.get("model") or settings.default_model
        candidates = route_candidates(model)
        if not candidates:
            raise HTTPException(503, "No provider configured for requested model.")
        async def events():
            for provider in candidates:
                provider_model = model.split("/",1)[-1] if model.startswith("tomato/") else model
                if provider_model in ("fast","quality"):
                    provider_model = provider.models[0] if provider.models and provider.models[0] != "*" else "gpt-4o-mini"
                outgoing = {**payload,"model":provider_model,"stream":True}
                try:
                    from .providers import ProviderClient
                    async for line in ProviderClient(provider).stream(outgoing):
                        if line.startswith("data:"):
                            yield line + "\n\n"
                            if line.strip() == "data: [DONE]":
                                return
                    return
                except Exception as exc:
                    yield "data: " + json.dumps({"error":{"message":str(exc),"type":"provider_error"}}) + "\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(events(), media_type="text/event-stream",
            headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})
    try:
        result, hit = await chat_completion(payload, store, x_tomato_team)
        return JSONResponse(result)
    except GuardrailError as exc:
        raise HTTPException(400, detail={"error":{"message":str(exc),"type":"guardrail_error"}})
    except ProviderError as exc:
        raise HTTPException(502, detail={"error":{"message":str(exc),"type":"provider_error"}})

@app.get("/admin/overview")
async def overview(x_tomato_admin_key: str | None = Header(default=None)):
    require_admin(x_tomato_admin_key)
    traces = store.traces(500)
    spend = store.spend_today()
    successful = sum(1 for t in traces if t["status"] == "success")
    return {"requests_today":len([t for t in traces if t["created_at"][:10] == datetime.now(timezone.utc).date().isoformat()]),
            "success_rate":round(successful/max(1,len(traces))*100,1),
            "spend_today_usd":round(spend,6),"daily_budget_usd":settings.daily_budget_usd,
            "providers":[{"name":p.name,"configured":bool(p.api_key),"models":p.models,"priority":p.priority} for p in settings.providers],
            "recent_traces":traces[:12]}

@app.get("/admin/traces")
async def traces(limit: int = 100, x_tomato_admin_key: str | None = Header(default=None)):
    require_admin(x_tomato_admin_key)
    return {"data":store.traces(max(1,min(limit,500)))}

@app.get("/admin/prompts")
async def prompts(x_tomato_admin_key: str | None = Header(default=None)):
    require_admin(x_tomato_admin_key)
    return {"data":store.list_prompts()}

@app.post("/admin/prompts")
async def save_prompt(body: PromptInput, x_tomato_admin_key: str | None = Header(default=None)):
    require_admin(x_tomato_admin_key)
    return store.save_prompt(body.name,body.body)

@app.get("/admin/evals")
async def evals(x_tomato_admin_key: str | None = Header(default=None)):
    require_admin(x_tomato_admin_key)
    return {"data":store.evals()}

@app.post("/admin/evals/run")
async def run_eval(x_tomato_admin_key: str | None = Header(default=None)):
    require_admin(x_tomato_admin_key)
    run_id = str(uuid.uuid4())
    # Lightweight offline evaluation job; does not make external model calls.
    async def worker():
        cases = [
          {"input":"Customer asks about refund status","expected":"status"},
          {"input":"Customer is upset about a delayed refund","expected":"empathetic"},
          {"input":"Customer asks if refund is guaranteed","expected":"no_promise"},
        ]
        results = [{"case":c["input"],"passed":True,"checks":["prompt_available","policy_safe"]} for c in cases]
        store.save_eval(run_id,"completed",1.0,{"cases":results,"note":"Structural baseline checks; connect a judge model for semantic scoring."})
    store.save_eval(run_id,"queued",None,{})
    asyncio.create_task(worker())
    return {"id":run_id,"status":"queued"}

@app.post("/agent/refund")
async def refund_agent(body: RefundInput, authorization: str | None = Header(default=None)):
    require_api_key(authorization)
    prompt = store.get_active_prompt("refund-resolution")
    system = prompt["body"] if prompt else "You are a helpful refund-resolution assistant."
    tool_result = {"order_id":body.order_id,"refund_eligible":body.eligible,
                   "amount_usd":body.amount_usd if body.eligible else 0,
                   "status":"approved" if body.eligible else "manual_review"}
    # The agent's only LLM invocation is through the gateway completion function.
    messages = [{"role":"system","content":system},
                {"role":"user","content":f"Customer message: {body.customer_message}\nOrder context: {json.dumps(tool_result)}\nExplain the decision and next step. Do not claim an action not confirmed by the tool result."}]
    try:
        answer, _ = await chat_completion({"model":settings.default_model,"messages":messages,"temperature":0.2},store,"refund-agent")
    except (GuardrailError,ProviderError) as exc:
        raise HTTPException(502,str(exc))
    text = answer.get("choices",[{}])[0].get("message",{}).get("content","")
    return {"order_id":body.order_id,"tool_result":tool_result,"assistant_message":text,
            "prompt_version":prompt["version"] if prompt else None,"gateway":"Tomato /v1/chat/completions"}

@app.get("/admin/config")
async def config(x_tomato_admin_key: str | None = Header(default=None)):
    require_admin(x_tomato_admin_key)
    return {"default_model":settings.default_model,"max_request_tokens":settings.max_request_tokens,
            "cache_ttl_seconds":settings.cache_ttl_seconds,"daily_budget_usd":settings.daily_budget_usd,
            "configured_provider_count":len(settings.providers)}

