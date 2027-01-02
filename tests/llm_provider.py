"""Provider factory tests. Run with `python -m pytest tests/test_llm_provider.py`."""

import pytest

from agents import llm


def test_openrouter_reads_api_key_from_project_environment_file(
    monkeypatch, tmp_path
):
    env_file = tmp_path / ".env"
    env_file.write_text("OPENROUTER_API_KEY=dotenv-test-key\n", encoding="utf-8")
    monkeypatch.setattr(llm, "PROJECT_ENV_FILE", env_file)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    captured = {}

    def make_chat_openai(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(llm, "ChatOpenAI", make_chat_openai)
    llm._load_project_environment()
    llm.get_llm(provider="openrouter")

    assert captured["api_key"] == "dotenv-test-key"


def test_openrouter_factory_uses_configured_api_key_and_model(monkeypatch):
    captured = {}

    def make_chat_openai(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-api-key")
    monkeypatch.setattr(llm, "ChatOpenAI", make_chat_openai)

    llm.get_llm(
        provider="openrouter",
        model="provider/model",
        temperature=0.25,
        timeout_seconds=15,
    )

    assert captured == {
        "model": "provider/model",
        "base_url": "https://openrouter.ai/api/v1",
        "api_key": "test-api-key",
        "temperature": 0.25,
        "timeout": 15,
    }


def test_openrouter_requires_an_api_key(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    with pytest.raises(llm.LLMConnectionError, match="OPENROUTER_API_KEY"):
        llm.get_llm(provider="openrouter")


def test_ollama_remains_the_default_provider(monkeypatch):
    captured = {}

    def make_chat_ollama(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(llm, "ChatOllama", make_chat_ollama)

    llm.get_llm(model="llama3.1:8b")

    assert captured["model"] == "llama3.1:8b"
    assert captured["base_url"] == llm.DEFAULT_BASE_URL
    assert captured["num_gpu"] == -1
