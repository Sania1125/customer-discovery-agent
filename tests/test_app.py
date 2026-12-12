from pathlib import Path

from streamlit.testing.v1 import AppTest


APP = Path(__file__).resolve().parents[1] / "app.py"


def test_sample_ui_and_live_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("DISCOVERY_DB_PATH", str(tmp_path / "tracker.sqlite3"))
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("SERPER_API_KEY", "")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    app = AppTest.from_file(str(APP)).run()
    assert not app.exception
    assert [field.value for field in app.text_area] == ["", ""]
    city = next(field for field in app.selectbox if field.label == "City")
    assert city.value is None
    assert len(city.options) == 20
    assert city.options == sorted(set(city.options), key=str.casefold)
    assert {"Karachi", "Lahore", "Islamabad", "Quetta", "Sialkot"} <= set(city.options)
    assert not any("example" in button.label.casefold() for button in app.button)
    app.sidebar.radio[0].set_value("Sample").run()
    assert any("SAMPLE MODE" in warning.value for warning in app.warning)
    app.selectbox[0].select("Roman Urdu")
    next(button for button in app.button if button.label == "Find prospects").click().run()
    assert not app.exception
    names = [heading.value for heading in app.subheader]
    assert names[-3:] == ["Sample Hostel A", "Sample Hostel B", "Sample Hostel C"]
    assert all(button.disabled for button in app.button if button.label == "Save lead")
    assert any("Assalam-o-alaikum" in field.value for field in app.text_area)
    monkeypatch.setenv("DISCOVERY_ACCESS_TOKEN", "test-passphrase-" * 3)
    app.sidebar.radio[0].set_value("Live").run()
    assert not app.exception
    assert not any(button.label == "Find prospects" for button in app.button)
    app.text_input[0].set_value("test-passphrase-" * 3)
    next(button for button in app.button if button.label == "Unlock live access").click().run()
    app.text_area[0].set_value("Pharmacies need to track inventory.")
    app.text_area[1].set_value("A dashboard with reorder alerts.")
    next(field for field in app.selectbox if field.label == "City").select("Karachi")
    next(button for button in app.button if button.label == "Find prospects").click().run()
    assert not app.exception
    assert any("SERPER_API_KEY" in error.value for error in app.error)
    app.sidebar.radio[1].set_value("Saved Leads").run()
    assert not app.exception
    assert not any("Sample Hostel" in heading.value for heading in app.subheader)


def test_unmatched_brief_runs_exploratory_search(tmp_path, monkeypatch):
    from core import map_discovery
    from core.llm_providers import ProviderError

    def offline(*args):
        raise ProviderError("Unavailable")

    monkeypatch.setattr(map_discovery, "query_map", offline)
    monkeypatch.setenv("DISCOVERY_DB_PATH", str(tmp_path / "tracker.sqlite3"))
    app = AppTest.from_file(str(APP)).run()
    app.text_area[0].set_value("Teams disagree on what to prioritize.")
    app.text_area[1].set_value("A shared decision board.")
    next(field for field in app.selectbox if field.label == "City").select("Karachi")
    next(button for button in app.button if button.label == "Find prospects").click().run()
    assert not app.exception
    assert any(line.value.startswith("Industries to explore") for line in app.caption)
    assert app.subheader


def test_personal_live_uses_session_keys_and_tracker(tmp_path, monkeypatch):
    from core import serper_discovery

    team_db = tmp_path / "team.sqlite3"
    monkeypatch.setenv("DISCOVERY_DB_PATH", str(team_db))
    monkeypatch.setenv("DISCOVERY_ACCESS_TOKEN", "")
    monkeypatch.setenv("SERPER_API_KEY", "unused-owner-serper")
    monkeypatch.setenv("OPENAI_API_KEY", "unused-owner-openai")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    requests = []

    def discover(request, search, report):
        requests.append((request.city, request.industry, search.key))
        return [], []

    monkeypatch.setattr(serper_discovery, "discover_with_serper", discover)
    app = AppTest.from_file(str(APP)).run()
    app.sidebar.radio[0].set_value("Live").run()
    next(field for field in app.text_input if field.label == "Serper API key").set_value("personal-serper")
    industry = next(field for field in app.selectbox if field.label == "Target industry (optional)")
    assert industry.value == "Auto-detect from brief"
    assert "Pharmacies" in industry.options
    industry.select("Pharmacies")
    app.text_area[0].set_value("Pharmacies need to track inventory.")
    app.text_area[1].set_value("A dashboard with reorder alerts.")
    next(field for field in app.selectbox if field.label == "City").select("Karachi")
    next(button for button in app.button if button.label == "Find prospects").click().run()
    assert not app.exception
    assert requests == [("Karachi", "Pharmacies", "personal-serper")]
    assert not team_db.exists()

    next(button for button in app.button if button.label == "Clear session key").click().run()
    assert not app.exception
    assert not any(field.value for field in app.text_input if field.label.endswith("API key"))
