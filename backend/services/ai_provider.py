from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any


DEFAULT_PROVIDER = "ollama"
DEFAULT_CHAT_TIMEOUT_SECONDS = {
    "ollama": 900.0,
    "groq": 180.0,
}
DEFAULT_PROVIDER_DEFINITIONS = {
    "ollama": {
        "default_model": "qwen2.5:14b",
        "default_base_url": "http://localhost:11434/v1",
        "requires_api_key": False,
    },
    "groq": {
        "default_model": "llama-3.3-70b-versatile",
        "default_base_url": "https://api.groq.com/openai/v1",
        "requires_api_key": True,
    },
}


class AIProviderConfigurationError(ValueError):
    """Raised when AI provider settings are invalid."""


class AIProviderDependencyError(RuntimeError):
    """Raised when optional AI dependencies are unavailable."""


@dataclass(frozen=True)
class AIProviderConfig:
    provider: str
    model: str
    base_url: str
    api_key: str | None
    requires_api_key: bool


def _clean_value(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    return normalized or None


def _provider_label(provider: str) -> str:
    return "Ollama" if provider == "ollama" else "Groq"


def _provider_catalog() -> dict[str, dict[str, Any]]:
    return {
        name: {
            "available": True,
            "requiresApiKey": definition["requires_api_key"],
            "defaultModel": definition["default_model"],
        }
        for name, definition in DEFAULT_PROVIDER_DEFINITIONS.items()
    }


def normalize_provider(provider: str | None) -> str:
    normalized = (provider or DEFAULT_PROVIDER).strip().lower()
    if normalized not in DEFAULT_PROVIDER_DEFINITIONS:
        supported = ", ".join(sorted(DEFAULT_PROVIDER_DEFINITIONS))
        raise AIProviderConfigurationError(f"Unsupported AI provider '{normalized}'. Supported providers: {supported}.")
    return normalized


def resolve_ai_provider_config(
    *,
    provider: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    env_getter=os.getenv,
) -> AIProviderConfig:
    provider_name = normalize_provider(_clean_value(provider) or _clean_value(env_getter("AI_PROVIDER")) or DEFAULT_PROVIDER)
    definition = DEFAULT_PROVIDER_DEFINITIONS[provider_name]

    resolved_model = _clean_value(model) or _clean_value(env_getter("AI_MODEL")) or definition["default_model"]
    resolved_base_url = (
        _clean_value(base_url) or _clean_value(env_getter("AI_BASE_URL")) or definition["default_base_url"]
    ).rstrip("/")
    resolved_api_key = _clean_value(api_key)

    if resolved_api_key is None and definition["requires_api_key"]:
        resolved_api_key = _clean_value(env_getter("GROQ_API_KEY"))

    return AIProviderConfig(
        provider=provider_name,
        model=resolved_model,
        base_url=resolved_base_url,
        api_key=resolved_api_key,
        requires_api_key=definition["requires_api_key"],
    )


def _import_openai_client():
    try:
        from openai import OpenAI
    except ImportError as error:
        raise AIProviderDependencyError(
            "The openai package is not installed. Run `pip install -r requirements.txt`."
        ) from error

    return OpenAI


def create_openai_client(
    config: AIProviderConfig,
    *,
    client_factory=None,
    timeout: float | None = None,
    max_retries: int | None = None,
):
    if config.requires_api_key and not config.api_key:
        raise AIProviderConfigurationError("Groq API key missing. Provide GROQ_API_KEY or send X-AI-API-Key.")

    client_factory = client_factory or _import_openai_client()
    api_key = config.api_key or "ollama"
    client_options = {
        "api_key": api_key,
        "base_url": config.base_url,
    }
    if timeout is not None:
        client_options["timeout"] = timeout
    if max_retries is not None:
        client_options["max_retries"] = max_retries

    return client_factory(
        **client_options,
    )


def resolve_chat_timeout_seconds(config: AIProviderConfig, *, env_getter=os.getenv) -> float:
    override = _clean_value(env_getter("AI_REQUEST_TIMEOUT_SECONDS"))
    if override is not None:
        try:
            timeout = float(override)
        except ValueError as error:
            raise AIProviderConfigurationError("AI_REQUEST_TIMEOUT_SECONDS must be a number.") from error
        if timeout <= 0:
            raise AIProviderConfigurationError("AI_REQUEST_TIMEOUT_SECONDS must be greater than zero.")
        return timeout

    return DEFAULT_CHAT_TIMEOUT_SECONDS.get(config.provider, 180.0)


def complete_chat(
    *,
    config: AIProviderConfig,
    messages: list[dict[str, str]],
    temperature: float = 0.2,
    max_tokens: int | None = None,
    response_format: dict[str, str] | None = None,
    client_factory=None,
) -> str:
    client = create_openai_client(
        config,
        client_factory=client_factory,
        timeout=resolve_chat_timeout_seconds(config),
        max_retries=0,
    )
    request_options: dict[str, Any] = {
        "model": config.model,
        "messages": messages,
        "temperature": temperature,
    }
    if max_tokens is not None:
        request_options["max_tokens"] = max_tokens
    if response_format is not None:
        request_options["response_format"] = response_format

    response = client.chat.completions.create(**request_options)
    return ((response.choices[0].message.content) if response.choices else "") or ""


def _build_connected_details(config: AIProviderConfig) -> str:
    return f"{_provider_label(config.provider)} reachable at {config.base_url}"


def _build_disconnected_details(config: AIProviderConfig, error: Exception | str) -> str:
    message = str(error).strip()
    provider_label = _provider_label(config.provider)

    if config.provider == "ollama":
        base_message = f"{provider_label} is not reachable at {config.base_url}. Is it running?"
    else:
        base_message = f"{provider_label} is not reachable at {config.base_url}."

    if not message:
        return base_message

    return f"{base_message} {message}"


def get_ai_status(
    *,
    provider: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    client_factory=None,
    env_getter=os.getenv,
) -> dict[str, Any]:
    config = resolve_ai_provider_config(
        provider=provider,
        model=model,
        base_url=base_url,
        api_key=api_key,
        env_getter=env_getter,
    )

    payload: dict[str, Any] = {
        "provider": config.provider,
        "model": config.model,
        "status": "disconnected",
        "details": "",
        "providers": _provider_catalog(),
    }

    if config.requires_api_key and not config.api_key:
        payload["details"] = "Groq API key missing. Provide GROQ_API_KEY or send X-AI-API-Key."
        return payload

    try:
        client = create_openai_client(
            config,
            client_factory=client_factory,
            timeout=5.0,
            max_retries=0,
        )
    except (AIProviderConfigurationError, AIProviderDependencyError) as error:
        payload["details"] = str(error)
        return payload

    try:
        models_response = client.models.list()
        available_models = [item.id for item in getattr(models_response, "data", []) if getattr(item, "id", None)]
        payload["status"] = "connected"
        payload["details"] = _build_connected_details(config)

        if available_models:
            payload["availableModels"] = available_models
            if config.model not in available_models:
                payload["status"] = "degraded"
                payload["details"] = (
                    f"{_build_connected_details(config)}, but model '{config.model}' was not reported by the provider."
                )
    except Exception as error:  # pragma: no cover - exercised through route tests with fake clients
        payload["details"] = _build_disconnected_details(config, error)

    return payload
