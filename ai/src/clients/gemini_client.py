from __future__ import annotations

import os

from google import genai
from google.genai import types

from .base import AIClientBase, AIClientConfig


class GeminiClient(AIClientBase):
    def __init__(
        self,
        api_key: str | None = None,
        model_name: str = "gemini-3.1-flash-lite",
    ) -> None:
        config = AIClientConfig(
            provider_name="gemini",
            model_name=model_name,
        )
        super().__init__(config)

        key = api_key or os.getenv("GEMINI_API_KEY")
        if not key:
            raise ValueError("GEMINI_API_KEY is not configured.")

        self._api_key = key
        self._client = self._create_client(30_000)

    def generate(self, prompt: str) -> str:
        return self._generate_with_client(self._client, prompt)

    def generate_with_timeout(self, prompt: str, *, timeout_ms: int) -> str:
        timeout_ms = min(timeout_ms, 30_000)
        if timeout_ms <= 0:
            raise TimeoutError("AI request budget exhausted.")
        if timeout_ms == 30_000:
            return self._generate_with_client(self._client, prompt)

        client = self._create_client(timeout_ms)
        try:
            return self._generate_with_client(client, prompt)
        finally:
            client.close()

    def _create_client(self, timeout_ms: int) -> genai.Client:
        return genai.Client(
            api_key=self._api_key,
            http_options=types.HttpOptions(
                timeout=timeout_ms,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    def _generate_with_client(self, client: genai.Client, prompt: str) -> str:
        response = client.models.generate_content(
            model=self.config.model_name,
            contents=prompt,
        )

        if not response.text:
            raise RuntimeError("Gemini returned an empty response.")

        return response.text