from datetime import datetime, timezone

import pytest

from db import LeadStore
from schemas import Explanation, Lead, Scores, Source


@pytest.fixture
def live_lead():
    return Lead(
        id="tracker-fixture",
        name="Tracker Test Hostel",
        location="Multan, Pakistan",
        industry="Hostel",
        sources=[
            Source(
                url="https://example.com/tracker-fixture",
                title="Test source",
                snippet="Tracker Test Hostel operates in Multan, Pakistan.",
                retrieved_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
                source_type="directory",
            ),
        ],
        claims=[],
        sample=False,
        scores=Scores(problem=0, fit=0, reachability=0, priority=0, strength="Insufficient"),
        explanation=Explanation(
            why="Insufficient evidence.",
            users="Hostel staff",
            approver="Administrator",
            question="How do you handle maintenance?",
            draft="Hello, how do you handle maintenance?",
        ),
    )


def test_sample_cannot_enter_live_tracker(tmp_path, live_lead):
    store = LeadStore(tmp_path / "leads.sqlite")
    with pytest.raises(ValueError, match="SAMPLE"):
        store.save(live_lead.model_copy(update={"sample": True}))
    source = live_lead.sources[0].model_copy(update={"source_type": "sample"})
    with pytest.raises(ValueError, match="SAMPLE"):
        store.save(live_lead.model_copy(update={"sources": [source]}))
    assert store.all() == []


def test_csv_backup_restores_sources_and_user_changes(tmp_path, live_lead):
    store = LeadStore(tmp_path / "original.sqlite")
    store.save(live_lead)
    assert store.all()[0].status == "Verified prospect"
    notes = "=1+2, first meeting\nManual workflow confirmed."
    store.update(live_lead.id, "Confirmed problem", notes)
    store.save(live_lead)
    assert len(store.all()) == 1

    backup = store.export_csv()
    assert "source_urls" in backup
    assert str(live_lead.sources[0].url) in backup
    assert "'=1+2" in backup

    restored = LeadStore(tmp_path / "restored.sqlite")
    assert restored.import_csv(backup.encode()) == (1, 0)
    assert restored.all() == store.all()
    assert restored.import_csv(backup.encode()) == (0, 1)


def test_csv_with_sample_flag_is_rejected_before_restore(tmp_path, live_lead):
    store = LeadStore(tmp_path / "original.sqlite")
    store.save(live_lead)
    backup = store.export_csv().replace('""sample"":false', '""sample"":true')
    restored = LeadStore(tmp_path / "restored.sqlite")
    with pytest.raises(ValueError, match="Invalid backup entry"):
        restored.import_csv(backup.encode())
    assert restored.all() == []


def test_tracker_updates_only_on_submit(tmp_path, monkeypatch, live_lead):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    path = tmp_path / "ui.sqlite"
    monkeypatch.setenv("DISCOVERY_DB_PATH", str(path))
    store = LeadStore(path)
    store.save(live_lead)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
    monkeypatch.setenv("DISCOVERY_ACCESS_TOKEN", "test-passphrase-" * 3)
    app.sidebar.radio[0].set_value("Live").run()
    assert not app.exception
    assert not any(button.label == "Find prospects" for button in app.button)
    app.text_input[0].set_value("test-passphrase-" * 3)
    next(button for button in app.button if button.label == "Unlock live access").click().run()
    app.sidebar.radio[1].set_value("Saved Leads").run()
    assert not app.exception
    app.selectbox[0].select("Buying interest")
    app.text_area[0].set_value("Discussed pricing with the administrator.")
    assert store.all()[0].status == "Verified prospect"
    next(button for button in app.button if button.label == "Save status and notes").click().run()
    assert not app.exception
    assert store.all()[0].status == "Buying interest"
    assert store.all()[0].notes == "Discussed pricing with the administrator."


def test_qualification_status_requires_conversation_note(tmp_path, live_lead):
    store = LeadStore(tmp_path / "qualification.sqlite")
    store.save(live_lead)
    for status in ("Confirmed problem", "Buying interest", "Customer"):
        with pytest.raises(ValueError, match="Add a note"):
            store.update(live_lead.id, status, " ")
    assert store.all()[0].status == "Verified prospect"
    store.update(live_lead.id, "Customer", "11 Dec: owner accepted the paid pilot.")
    assert store.all()[0].status == "Customer"
