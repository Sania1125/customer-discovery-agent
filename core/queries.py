"""Build a bounded mix of city-specific candidate and problem searches."""

import json

from pydantic import BaseModel, ConfigDict, Field

from core.interpret import Interpretation
from core.llm_providers import LLMProvider, ProviderError, structured
from schemas import SearchRequest


class Queries(BaseModel):
    model_config = ConfigDict(extra="forbid")

    businesses: list[str] = Field(min_length=3, max_length=5)
    problem_signals: list[str] = Field(min_length=3, max_length=5)


def generate_queries(request: SearchRequest, context: Interpretation, llm: LLMProvider) -> list[str]:
    result = structured(
        llm,
        Queries,
        "Create search phrases for discovering actual organizations. Business phrases should seek local "
        "business websites or directory listings. Problem phrases should seek reviews or complaints linked "
        "to organizations in those same segments. Provide distinct short phrases with at most 14 words. "
        "The software attaches city and country. Do not name hypothetical businesses or write URLs.",
        json.dumps({"form": request.model_dump(), "interpretation": context.model_dump()}),
    )
    phrases = {}
    for phrase in result.businesses + result.problem_signals:
        phrase = " ".join(phrase.split())[:160]
        if phrase:
            query = f'{phrase} "{request.city}" "{request.country}"'
            phrases.setdefault(query.casefold(), query)
    if len(phrases) < 6:
        raise ProviderError("The AI returned fewer than six distinct search phrases. Try specifying an industry.")
    return list(phrases.values())
