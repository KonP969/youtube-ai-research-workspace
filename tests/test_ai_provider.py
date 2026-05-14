import unittest
from types import SimpleNamespace

from backend.services.ai_provider import (
    AIProviderConfigurationError,
    complete_chat,
    get_ai_status,
    resolve_ai_provider_config,
)


class FakeModelsClient:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.models = SimpleNamespace(
            list=lambda: SimpleNamespace(data=[SimpleNamespace(id="qwen2.5:14b"), SimpleNamespace(id="qwen2.5:7b")])
        )


class AIProviderTests(unittest.TestCase):
    def test_resolve_ai_provider_config_uses_provider_defaults(self):
        config = resolve_ai_provider_config(
            env_getter=lambda name: {
                "AI_PROVIDER": "ollama",
            }.get(name)
        )

        self.assertEqual(config.provider, "ollama")
        self.assertEqual(config.model, "qwen2.5:14b")
        self.assertEqual(config.base_url, "http://localhost:11434/v1")
        self.assertFalse(config.requires_api_key)

    def test_resolve_ai_provider_config_rejects_unknown_provider(self):
        with self.assertRaises(AIProviderConfigurationError):
            resolve_ai_provider_config(provider="unsupported")

    def test_get_ai_status_returns_disconnected_when_groq_key_is_missing(self):
        payload = get_ai_status(
            provider="groq",
            env_getter=lambda name: {
                "AI_PROVIDER": "groq",
                "GROQ_API_KEY": None,
            }.get(name),
        )

        self.assertEqual(payload["provider"], "groq")
        self.assertEqual(payload["status"], "disconnected")
        self.assertIn("API key missing", payload["details"])

    def test_get_ai_status_returns_connected_when_models_are_available(self):
        payload = get_ai_status(
            provider="ollama",
            model="qwen2.5:14b",
            client_factory=FakeModelsClient,
        )

        self.assertEqual(payload["provider"], "ollama")
        self.assertEqual(payload["status"], "connected")
        self.assertIn("qwen2.5:14b", payload["availableModels"])

    def test_get_ai_status_marks_model_mismatch_as_degraded(self):
        payload = get_ai_status(
            provider="ollama",
            model="llama3.3:latest",
            client_factory=FakeModelsClient,
        )

        self.assertEqual(payload["status"], "degraded")
        self.assertIn("was not reported by the provider", payload["details"])

    def test_get_ai_status_uses_short_timeout_and_disables_retries(self):
        captured = {}

        class CapturingClient(FakeModelsClient):
            def __init__(self, *args, **kwargs):
                captured["kwargs"] = kwargs
                super().__init__(*args, **kwargs)

        payload = get_ai_status(
            provider="ollama",
            model="qwen2.5:14b",
            client_factory=CapturingClient,
        )

        self.assertEqual(payload["status"], "connected")
        self.assertEqual(captured["kwargs"]["timeout"], 5.0)
        self.assertEqual(captured["kwargs"]["max_retries"], 0)

    def test_complete_chat_uses_longer_default_timeout_for_ollama(self):
        captured = {}

        class CapturingCompletions:
            def create(self, **kwargs):
                captured["create_kwargs"] = kwargs
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content='{"summary":"ok"}'))]
                )

        class CapturingClient:
            def __init__(self, *args, **kwargs):
                captured["kwargs"] = kwargs
                self.chat = SimpleNamespace(completions=CapturingCompletions())

        config = resolve_ai_provider_config(provider="ollama", model="qwen3:4b")
        result = complete_chat(
            config=config,
            messages=[{"role": "user", "content": "test"}],
            max_tokens=123,
            response_format={"type": "json_object"},
            client_factory=CapturingClient,
        )

        self.assertEqual(result, '{"summary":"ok"}')
        self.assertEqual(captured["kwargs"]["timeout"], 900.0)
        self.assertEqual(captured["kwargs"]["max_retries"], 0)
        self.assertEqual(captured["create_kwargs"]["max_tokens"], 123)
        self.assertEqual(captured["create_kwargs"]["response_format"], {"type": "json_object"})


if __name__ == "__main__":
    unittest.main()
