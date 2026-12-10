from core.scoring import rank, score
from sample_data import PRESET, sample_leads
from schemas import SearchRequest


def test_scoring_and_order_are_deterministic():
    leads = sample_leads(SearchRequest(**PRESET))
    strongest = leads[0]
    assert strongest.name == "Sample Hostel A"
    assert rank(list(reversed(leads))) == leads
    assert strongest.scores == score(list(reversed(strongest.claims)), list(reversed(strongest.sources)))
    assert strongest.scores.priority == 62
    assert leads[-1].scores.problem == 0


def test_same_host_cannot_increase_problem_score():
    lead = sample_leads(SearchRequest(**PRESET))[0]
    assert score(lead.claims * 5, lead.sources * 5) == lead.scores


def test_tie_break_by_problem_then_name_then_id():
    leads = sample_leads(SearchRequest(**PRESET))
    first = leads[0].model_copy(update={"id": "z", "name": "Same"})
    second = first.model_copy(update={"id": "a"})
    third = first.model_copy(update={"name": "Alphabetically first",
                                     "scores": first.scores.model_copy(update={"problem": 0})})
    assert [lead.id for lead in rank([first, third, second])] == ["a", "z", "z"]
    assert rank([first, third, second])[-1] == third
