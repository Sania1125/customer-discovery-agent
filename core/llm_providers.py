"""Provider transport and validation for model-generated JSON."""

from typing import Protocol, TypeVar

import requests
from pydantic import BaseModel, ValidationError


class ProviderError(RuntimeError):
    """A provider or model error that can be displayed to the user."""


class LLMProvider(Protocol):
    def complete(self, system: str, prompt: str) -> str: ...


class OpenAIProvider:
    url = "https://api.openai.com/v1/chat/completions"

    def __init__(self, key: str, model: str = "gpt-4o-mini"):
        self.key = key
        self.model = model

    def complete(self, system: str, prompt: str) -> str:
        if not self.key:
            raise ProviderError("OpenAI is missing OPENAI_API_KEY. Configure it or switch to Sample mode.")
        try:
            response = requests.post(
                self.url,
                headers={"Authorization": f"Bearer {self.key}"},
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": prompt},
                    ],
                    "response_format": {"type": "json_object"},
                    "max_completion_tokens": 3500,
                },
                timeout=(5, 45),
                allow_redirects=False,
            )
        except requests.RequestException:
            raise ProviderError("OpenAI could not be reached. Check the connection and retry.") from None
        checked(response, "OpenAI")
        try:
            message = response.json()["choices"][0]["message"]
            content = message.get("content")
            return content if isinstance(content, str) else ""
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            return ""


def checked(response: requests.Response, name: str) -> None:
    status = response.status_code
    if status in {401, 403}:
        raise ProviderError(f"{name} rejected its API key or access. Check your credentials and provider access.")
    if status == 429:
        raise ProviderError(f"{name} reached a rate limit or credit limit. Check your quota and try again later.")
    if status == 402:
        raise ProviderError(f"{name} has insufficient API credits. Check billing before retrying.")
    if status < 200 or status >= 300:
        raise ProviderError(f"{name} returned HTTP {status}. Check provider settings or try again later.")


Schema = TypeVar("Schema", bound=BaseModel)


def structured(llm: LLMProvider, schema: type[Schema], system: str, prompt: str) -> Schema:
    instructions = system + "\nReturn only a JSON object matching this schema:\n" + str_schema(schema)
    for retry in range(2):
        retry_message = "\nThe prior response was invalid. Return a fresh object matching the schema exactly."
        raw = llm.complete(instructions + (retry_message if retry else ""), prompt)
        try:
            return schema.model_validate_json(raw)
        except ValidationError:
            continue
    raise ProviderError(f"The AI returned invalid {schema.__name__} JSON twice. Try a shorter or simpler search.")


def str_schema(schema: type[BaseModel]) -> str:
    import json

    return json.dumps(schema.model_json_schema(), ensure_ascii=True)
