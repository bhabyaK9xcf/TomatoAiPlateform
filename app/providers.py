import json
import httpx
from .config import ProviderConfig

class ProviderError(RuntimeError):
    pass

class ProviderClient:
    def __init__(self, config: ProviderConfig):
        self.config = config

    async def complete(self, payload: dict) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        url = self.config.base_url.rstrip("/") + "/chat/completions"
        try:
            async with httpx.AsyncClient(timeout=self.config.timeout_seconds) as client:
                response = await client.post(url, headers=headers, json=payload)
                response.raise_for_status()
                return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(f"{self.config.name}: {exc}") from exc

    async def stream(self, payload: dict):
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        url = self.config.base_url.rstrip("/") + "/chat/completions"
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream("POST", url, headers=headers, json=payload) as response:
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", "replace")
                    raise ProviderError(f"{self.config.name}: HTTP {response.status_code}: {body[:500]}")
                async for line in response.aiter_lines():
                    if line:
                        yield line

def supports_model(config: ProviderConfig, requested: str) -> bool:
    return "*" in config.models or requested in config.models
