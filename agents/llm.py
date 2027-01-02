"""Centralized LLM configuration for all agents."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_ollama import ChatOllama
from langchain_core.messages import BaseMessage

LLMProvider = Literal["ollama", "openrouter"]

PROJECT_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def _load_project_environment() -> None:
    load_dotenv(PROJECT_ENV_FILE, override=False)


_load_project_environment()

DEFAULT_MODEL = os.getenv("OLLAMA_MODEL", "gemma4:31b-cloud ")
DEFAULT_BASE_URL = os.getenv("OLLAMA_BASE_URL","http://localhost:11434")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
DEFAULT_TEMPERATURE = float(os.getenv("OLLAMA_TEMPERATURE","0.0"))
DEFAULT_TIMEOUT_SECONDS = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "60"))
MAX_RETRIES = 2
RETRY_DELAY_SECONDS = 1.0


class LLMConnectionError(RuntimeError):
    """Raised when the selected LLM provider is unavailable or misconfigured."""


OllamaConnectionError = LLMConnectionError


def _format_llm_error(provider: LLMProvider) -> str:
    provider_name = "OpenRouter" if provider == "openrouter" else "Ollama"
    return (
        f"{provider_name} is currently unavailable. "
        "Check your provider configuration and try again."
    )


def get_llm(
    model: str | None = None,
    temperature: float | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    provider: LLMProvider = "ollama",
):
    """
    Return a configured chat model for the selected provider.
    """

    selected_model = model or (
        DEFAULT_OPENROUTER_MODEL if provider == "openrouter" else DEFAULT_MODEL
    )
    selected_temperature = (
        DEFAULT_TEMPERATURE if temperature is None else temperature
    )

    if provider == "openrouter":
        api_key = os.getenv("OPENROUTER_API_KEY")
        if not api_key:
            raise LLMConnectionError(
                "OpenRouter API key is missing. Set the OPENROUTER_API_KEY "
                "environment variable to use OpenRouter."
            )
        return ChatOpenAI(
            model=selected_model,
            base_url=OPENROUTER_BASE_URL,
            api_key=api_key,
            temperature=selected_temperature,
            timeout=timeout_seconds,
        )

    if provider != "ollama":
        raise ValueError(f"Unsupported LLM provider: {provider}")

    return ChatOllama(
        model=selected_model,
        base_url=DEFAULT_BASE_URL,
        temperature=selected_temperature,
        client_kwargs={"timeout": timeout_seconds},
        num_gpu=-1,
    )

class LLMManager:
    """
    Convenience wrapper around the selected chat model.

    Every LLM agent can share the same
    instance of this class.
    """

    def __init__(
        self,
        model: str | None = None,
        temperature: float | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        max_retries: int = MAX_RETRIES,
        provider: LLMProvider = "ollama",
    ):

        self.provider = provider
        self._model_name = model or (
            DEFAULT_OPENROUTER_MODEL if provider == "openrouter" else DEFAULT_MODEL
        )
        self.llm = get_llm(
            model=self._model_name,
            temperature=temperature,
            timeout_seconds=timeout_seconds,
            provider=provider,
        )
        self.max_retries = max_retries

    def invoke(self, prompt: str | list[BaseMessage]) -> str:
        if isinstance(prompt, str):
            prompt_text = prompt
        elif isinstance(prompt, list):
            prompt_text = "\n".join([f"[{getattr(m, 'type', 'message')}] {getattr(m, 'content', str(m))}" for m in prompt])
        else:
            prompt_text = str(prompt)

        print("\n" + "=" * 70, flush=True)
        print(f"[LLM INVOCATION] Model: {self.model_name}", flush=True)
        print(f"[LLM INVOCATION] Prompt length: {len(prompt_text)} characters", flush=True)
        print("-" * 70, flush=True)
        print("[REAL-TIME PROMPT SENT TO LLM]:", flush=True)
        print(prompt_text, flush=True)
        print("-" * 70, flush=True)
        print("[LLM] Starting invocation...", flush=True)

        for attempt in range(self.max_retries + 1):
            start_time = time.perf_counter()

            try:
                response = self.llm.invoke(prompt)
                elapsed = time.perf_counter() - start_time
                content = response.content

                print(
                    f"[LLM] Completed in {elapsed:.2f} seconds",
                    flush=True,
                )
                print(
                    f"[LLM] Response length: {len(content)} characters",
                    flush=True,
                )
                print("[LLM] Response:", flush=True)
                print(content, flush=True)
                print("=" * 70 + "\n", flush=True)

                return content

            except Exception as exc:
                elapsed = time.perf_counter() - start_time
                retries_remaining = self.max_retries - attempt

                print(
                    f"[LLM] Attempt {attempt + 1} failed after {elapsed:.2f} seconds: "
                    f"{type(exc).__name__}: {exc}",
                    flush=True,
                )

                if retries_remaining == 0:
                    print("[LLM] No retries remaining.", flush=True)
                    raise LLMConnectionError(
                        _format_llm_error(self.provider)
                    ) from exc

                delay = RETRY_DELAY_SECONDS * (attempt + 1)
                print(
                    f"[LLM] Retrying in {delay:.1f} seconds "
                    f"({retries_remaining} retries remaining)...",
                    flush=True,
                )
                time.sleep(delay)

        raise LLMConnectionError(
            _format_llm_error(self.provider)
        )

    async def ainvoke(self, prompt: str | list[BaseMessage]) -> str:
        """
        Async version.
        """
        if isinstance(prompt, str):
            prompt_text = prompt
        elif isinstance(prompt, list):
            prompt_text = "\n".join([f"[{getattr(m, 'type', 'message')}] {getattr(m, 'content', str(m))}" for m in prompt])
        else:
            prompt_text = str(prompt)

        print("\n" + "=" * 70, flush=True)
        print(f"[LLM ASYNC INVOCATION] Model: {self.model_name}", flush=True)
        print(f"[LLM ASYNC INVOCATION] Prompt length: {len(prompt_text)} characters", flush=True)
        print("-" * 70, flush=True)
        print("[REAL-TIME PROMPT SENT TO LLM]:", flush=True)
        print(prompt_text, flush=True)
        print("-" * 70, flush=True)

        response = await self.llm.ainvoke(
            prompt
        )

        return response.content

    @property
    def model_name(self) -> str:
        return self._model_name

    def __repr__(self):

        return (
            f"LLMManager("
            f"model='{self.model_name}')"
        )