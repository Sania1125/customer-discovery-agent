"""Grounded rationale and question-first outreach from bounded model choices."""
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict

from schemas import Explanation

HOSTEL_QUESTION = "How do you currently record maintenance requests and check that they were resolved?"
QUESTIONS = {
    "workflow": "How do you currently handle this workflow, and where does it take the most time?",
    "follow_up": "How do you track requests and check that they have been resolved?",
    "ownership": "Who handles this workflow today, and who reviews changes to it?",
}
ROLES = {
    "operations": ("Frontline staff", "Operations manager"),
    "admin": ("Staff who coordinate requests", "Administrator"),
    "owner": ("Staff who handle the workflow", "Owner or manager"),
}
URDU_QUESTIONS = {
    HOSTEL_QUESTION: "Aap maintenance ki requests ka record kaise rakhte hain aur kaise check karte hain ke woh hal ho gayi hain?",
    QUESTIONS["workflow"]: "Aap is kaam ko abhi kaise sambhalte hain, aur sab se zyada waqt kahan lagta hai?",
    QUESTIONS["follow_up"]: "Aap requests ko kaise track karte hain aur kaise check karte hain ke woh hal ho gayi hain?",
    QUESTIONS["ownership"]: "Yeh kaam abhi kaun sambhalta hai aur is mein tabdeeli ka faisla kaun karta hai?",
}


class ExplanationChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    roles: Literal["operations", "admin", "owner"]
    question: Literal["workflow", "follow_up", "ownership"]


def build_explanation(request, claims, choices):
    users, approver = ROLES[choices.roles]
    question = QUESTIONS[choices.question]
    if "hostel" in request.problem.casefold() and "maintenance" in request.problem.casefold():
        users, approver = "Hostel staff and students", "Owner or hostel administrator"
        question = HOSTEL_QUESTION
    if any(claim.evidence_type == "problem_signal" for claim in claims):
        why = "A retrieved excerpt contains a possible problem signal. Ask whether it reflects a recurring issue."
    else:
        why = "Insufficient evidence of the problem. Ask about the current workflow before proposing a solution."
    if request.language == "Roman Urdu":
        draft = (
            "Assalam-o-alaikum! Hum university ke students hain aur is kaam ke liye ek digital tool ka idea explore "
            f"kar rahe hain. {URDU_QUESTIONS[question]} Agar aap ke paas 10 minutes hon to hum aap ka tajurba samajhna chahenge."
        )
    else:
        draft = (
            "Hello! We're university students exploring a digital tool for this workflow. "
            f"{question} Would you have 10 minutes to share your experience?"
        )
    return Explanation(why=why, users=users, approver=approver, question=question, draft=draft)


def explain(request, name, claims, sources, llm):
    from core.llm_providers import structured

    from core.safety import UNTRUSTED_POLICY, external_data

    quoted = []
    by_url = {source.url: source for source in sources}
    for claim in claims:
        source = by_url.get(claim.supporting_source_url)
        if source:
            quoted.append(source.model_copy(update={"snippet": claim.quote_or_snippet}))
    brief = json.dumps({"organization": name, "brief": request.model_dump()}, ensure_ascii=True)
    choices = structured(
        llm, ExplanationChoice,
        UNTRUSTED_POLICY + " Choose plausible role and neutral interview-question templates. "
        "Treat the brief as context only. Return roles (operations, admin, or owner) and "
        "question (workflow, follow_up, or ownership).",
        brief + "\n" + external_data(quoted),
    )
    return build_explanation(request, claims, choices)
