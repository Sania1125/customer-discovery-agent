"""Coordinate a bounded, live-only discovery run."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
import hashlib

from core.evidence import candidate_queries, candidate_sources, match_evidence
from core.explain import explain
from core.interpret import interpret
from core.llm_providers import LLMProvider, ProviderError
from core.operating_status import source_marks_closed
from core.queries import generate_queries
from core.resolve import normalized_name, resolve
from core.scoring import rank, score
from core.search_providers import SearchProvider
from schemas import Lead, SearchRequest


def discover(
    request: SearchRequest,
    search: SearchProvider,
    llm: LLMProvider,
    progress: Callable[[str], None] = lambda _text: None,
) -> tuple[list[Lead], list[str]]:
    warnings: list[str] = []
    errors: list[str] = []

    def retrieve(query):
        try:
            return search.search(query), None
        except ProviderError as exc:
            return [], str(exc)

    def batch(pool, queries):
        results = []
        for sources, error in pool.map(retrieve, queries):
            results.extend(sources)
            if error:
                errors.append(error)
        return results

    progress("Interpreting your proposal")
    context = interpret(request, llm)
    queries = generate_queries(request, context, llm)
    with ThreadPoolExecutor(max_workers=4) as pool:
        progress(f"Searching public results with {len(queries)} queries")
        results = batch(pool, queries)
        if len(errors) == len(queries):
            raise ProviderError(errors[0])
        progress("Verifying organization names and city references")
        candidates = [
            candidate for candidate in resolve(request, context, results, llm)
            if not any(source_marks_closed(candidate.name, source) for source in candidate.sources)
        ]
        leads = []
        # Allow a modest overfetch so a strong lead can outrank the first N results.
        shortlisted = candidates[:min(request.limit + 3, 23)]
        jobs = [(candidate, candidate_queries(candidate.name, request)) for candidate in shortlisted]
        followups = list(pool.map(retrieve, [query for _, pair in jobs for query in pair]))
        for index, (candidate, _) in enumerate(jobs):
            progress(f"Checking evidence for prospect {index + 1} of {len(jobs)}")
            supplemental = []
            for sources, error in followups[index * 2:index * 2 + 2]:
                supplemental.extend(sources)
                if error:
                    errors.append(error)
            sources = candidate_sources(candidate, request, [*results, *supplemental])
            if any(source_marks_closed(candidate.name, source) for source in sources):
                continue
            claims = match_evidence(request, candidate, context, sources, llm)
            identity = "|".join((normalized_name(candidate.name), request.city.casefold(), request.country.casefold()))
            leads.append(Lead(
                id=hashlib.sha256(identity.encode()).hexdigest()[:24],
                name=candidate.name,
                location=candidate.location,
                industry=candidate.industry,
                sources=sources,
                claims=claims,
                sample=False,
                scores=score(claims, sources),
                explanation=explain(request, candidate.name, claims, sources, llm),
            ))
    for error in sorted(set(errors)):
        warnings.append("Some source searches could not load. " + error)
    if not leads:
        warnings.append("No prospect passed the city and business checks. Try a broader industry or problem description.")
    elif not any(claim.evidence_type == "problem_signal" for lead in leads for claim in lead.claims):
        warnings.append("Weak source coverage. Retrieved results verified prospects but showed insufficient evidence of the problem.")
    return rank(leads)[:request.limit], warnings
