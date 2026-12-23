import json
import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

@dataclass
class ProviderConfig:
    name: str
    base_url: str
    api_key: str
    models: list[str]
    priority: int = 100
    cost_per_1k_input: float = 0.0
    cost_per_1k_output: float = 0.0
    timeout_seconds: float = 45.0

def _provider_configs() -> list[ProviderConfig]:
    raw = os.getenv("TOMATO_PROVIDERS_JSON", "").strip()
    if raw:
        entries = json.loads(raw)
        configs = []
        for item in entries:
            key = os.getenv(item.get("api_key_env", ""), "") if item.get("api_key_env") else item.get("api_key", "")
            if key or item.get("allow_no_key", False):
                configs.append(ProviderConfig(
                    name=item["name"], base_url=item["base_url"].rstrip("/"),
                    api_key=key, models=item.get("models", ["*"]),
                    priority=int(item.get("priority", 100)),
                    cost_per_1k_input=float(item.get("cost_per_1k_input", 0)),
                    cost_per_1k_output=float(item.get("cost_per_1k_output", 0)),
                    timeout_seconds=float(item.get("timeout_seconds", 45)),
                ))
        return sorted(configs, key=lambda p: p.priority)

    defaults = [
        ("openai", "https://api.openai.com/v1", "OPENAI_API_KEY", ["gpt-4o-mini", "gpt-4o"], 1, .00015, .0006),
        ("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", ["llama-3.3-70b-versatile"], 2, .00059, .00079),
        ("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", ["*"], 3, .001, .002),
        ("together", "https://api.together.xyz/v1", "TOGETHER_API_KEY", ["*"], 4, .001, .002),
        ("ollama", os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1"), "OLLAMA_API_KEY", ["*"], 5, 0, 0),
    ]
    return [ProviderConfig(n, url, os.getenv(k, ""), models, priority, ci, co)
            for n, url, k, models, priority, ci, co in defaults if os.getenv(k, "") or n == "ollama"]

@dataclass
class Settings:
    api_key: str = os.getenv("TOMATO_API_KEY", "tomato-dev-key")
    admin_key: str = os.getenv("TOMATO_ADMIN_KEY", "tomato-admin-dev-key")
    db_path: str = os.getenv("TOMATO_DB_PATH", "./data/tomato.db")
    default_model: str = os.getenv("TOMATO_DEFAULT_MODEL", "tomato/fast")
    daily_budget_usd: float = float(os.getenv("TOMATO_DAILY_BUDGET_USD", "25"))
    max_request_tokens: int = int(os.getenv("TOMATO_MAX_REQUEST_TOKENS", "12000"))
    cache_ttl_seconds: int = int(os.getenv("TOMATO_CACHE_TTL_SECONDS", "60"))
    trace_queue_size: int = int(os.getenv("TOMATO_TRACE_QUEUE_SIZE", "1000"))
    providers: list[ProviderConfig] = None

settings = Settings()
settings.providers = _provider_configs()
Path(settings.db_path).parent.mkdir(parents=True, exist_ok=True)
