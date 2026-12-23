from app.config import ProviderConfig
from app.providers import supports_model

def test_provider_model_match():
    p=ProviderConfig("mock","https://example.test/v1","",["model-a"])
    assert supports_model(p,"model-a")
    assert not supports_model(p,"model-b")

def test_wildcard_provider():
    p=ProviderConfig("mock","https://example.test/v1","",["*"])
    assert supports_model(p,"any-model")
