# Customer Discovery Agent · Finding Real Buyers for Digital Solutions

Find local organizations that could use a digital solution. Enter a problem, a proposed solution, and a city. The app retrieves candidate businesses, shows the public evidence behind their ranking, and drafts outreach in English or Roman Urdu.

The sample preset uses **SocietyFix Hostel** in Multan, Pakistan. It shows how hostel staff could review, assign, and resolve student maintenance complaints. Every sample business is fictional and marked **SAMPLE**. Sample mode needs no API credentials.

## Run locally

1. Unzip the project, open a terminal in the folder containing `app.py`, and use Python 3.10 or newer.
2. Create an environment with `python -m venv .venv`. Activate it with `source .venv/bin/activate` on macOS/Linux or `.venv\Scripts\Activate.ps1` in Windows PowerShell.
3. Install dependencies with `python -m pip install -r requirements.txt`.
4. For team Live access, copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and add the provider keys and a team passphrase. Environment variables of the same names also work.
5. Run `python -m streamlit run app.py`. Open the URL printed in the terminal. In Sample mode, click Find prospects to see the fictional walkthrough.

| Setting | Purpose |
| --- | --- |
| `SERPER_API_KEY` | Search API key from the [Serper dashboard](https://serper.dev/). |
| `OPENAI_API_KEY` | Secret API key from the [OpenAI platform](https://platform.openai.com/api-keys). The project must have model access and API quota. |
| `DISCOVERY_ACCESS_TOKEN` | Shared team passphrase of at least 32 characters. Generate one locally using `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Keep it private and share it only with intended viewers. |
| `LLM_PROVIDER` | Defaults to `openai`. |
| `OPENAI_MODEL` | Defaults to `gpt-4o-mini`. Use a model available to your API project that supports the response format the adapter requests. |

Set `DISCOVERY_DB_PATH` if you want to write the tracker to a different local location. The default is `discovery.sqlite3` in the working directory. Keep `.streamlit/secrets.toml` and tracker data out of version control. Run `python -m pytest -q` to check the local implementation.

## Live search and evidence

The app interprets the brief, generates city-specific searches, resolves candidates and duplicates, and checks the source snippets for an explicit city match. It then matches evidence, calculates scores in Python, and creates a draft the user can edit.

Evidence is limited to the results returned by the Serper API in that run. A clickable link takes the user to the underlying page. The app does not fetch third-party pages directly, submit forms, send messages, or bypass access controls. Restricted pages may be unavailable when opened. A retrieved snippet can only describe what was visible to the search provider. A missing review, missing contact, or missing search result leaves the corresponding evidence unknown.

Problem evidence estimates the visibility of the issue in retrieved material. Treat a review as a public report or allegation. Confirm the problem with the organization before recording it as confirmed. Only the user can update the tracker to **Confirmed problem**, **Buying interest**, or **Customer**.

## Scoring and tie-breaks

All four scores run from 0 to 100. The same accepted evidence, lead identity, and retrieval timestamps give the same ranking. A score does not estimate the probability that a lead will buy.

| Component | How it is calculated |
| --- | --- |
| Problem Evidence | Use accepted `problem_signal` sources. Multiply source reliability by the publication recency factor, keep the best weight per distinct hostname (ignoring `www.`), and sum the three highest weights multiplied by 65, 25, and 10 in descending order. Missing positions contribute zero. Round to an integer. |
| Solution Fit | Apply the same formula to accepted `fit_signal` evidence about the business and the features in the brief. |
| Reachability | Website contact form 45, email 40, phone 35, business WhatsApp 35, social page 20. Count each category once and cap the sum at 100. |
| Investigate Priority | Round `0.50 × Problem Evidence + 0.35 × Solution Fit + 0.15 × Reachability`. Use this order to decide whom to investigate first. |

| Source type | Reliability | Publication age | Recency factor |
| --- | ---: | --- | ---: |
| Official | 1.00 | Up to 365 days | 1.00 |
| Review | 0.80 | 366–730 days | 0.80 |
| Directory | 0.65 | Older than 730 days | 0.60 |
| Other | 0.50 | Unknown or future-dated | 0.70 |
| Sample fixture | 1.00 | Uses the sample's fixture dates | Uses the same rule |

Evidence-strength badges reflect **Problem Evidence**. Strong is 65–100, Moderate is 35–64, Weak is 1–34, and Insufficient is 0. Ties sort by Problem Evidence descending, then case-folded business name and stable lead ID ascending. A repeated result from the same hostname adds no independent-domain weight.

## Deploy on Streamlit Community Cloud

1. Push the project files to a GitHub repository. Keep credentials, databases, and CSV backups out of Git.
2. Sign in to Streamlit Community Cloud, select **Create app**, and choose the repository, branch, and `app.py` as the entry point.
3. In **Advanced settings**, choose a supported Python version of 3.10 or newer. Paste the TOML settings there if Live mode is needed.
4. Deploy and open the generated URL. Run the sample preset, then smoke-test Live mode with your configured keys. [Deploy an app](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) · [Configure secrets](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)

Community Cloud storage is ephemeral. The SQLite file can disappear on restart or redeployment. Use **Saved Leads → CSV backup and restore** to export a backup with source URLs, statuses, and notes. Restore only your own exports. The import adds new records and keeps records already saved. When no team passphrase is configured, visitors can select **Live** and enter both their own API keys under **Personal Live API keys**. The keys and the personal tracker are scoped to the session. Use **Clear session keys** when finished. When a valid team passphrase is configured, Live search uses the owner's provider credentials and shared tracker behind the passphrase. Keep notes within the intended team and rotate the passphrase if access changes.

## Known limitations

- Outreach uses neutral templates selected by the model. Suggested job roles are hypotheses for interviews.
- Search indexing and result snippets determine recall. Businesses with little public presence, unindexed reviews, or city names omitted from the available snippets can be missed.
- A city match and an entity match can require manual confirmation for branches, common business names, and ambiguous snippets.
- Evidence matching uses an LLM to select and classify snippets. Citation validation checks provenance and quotation, while a team member still needs to judge whether the snippet shows a genuine problem.
- Hostnames approximate independent sources. Syndication and copied listings can still make the same underlying report appear on multiple domains.
- Live search and model calls use provider quotas, and network errors or quotas can yield a short list. Backups preserve what the app previously found, even if the pages have since changed.

## Map Search without API keys

Map Search looks up named OpenStreetMap features matching a selected industry inside an administrative boundary. It uses the public Overpass API and, Nominatim and Open-Meteo to resolve cities. Multan, Lahore and Islamabad have known administrative areas. When only a city center is available, the app labels the map window as near the city. Map records support identity, location, and category. They do not establish operational problems or buying interest. The mode uses rule-based ranking and outreach. The separate Live mode uses Serper and OpenAI when configured.

Each visitor has a separate Map Search tracker for their browser session. Export a CSV before leaving and restore it when returning. Map data is © OpenStreetMap contributors. See the [ODbL attribution and license](https://www.openstreetmap.org/copyright).

For hostel searches in Multan, Lahore and Islamabad, a dated, manually sourced directory shortlist is available when the map service cannot return matching records. The fallback is labeled in the results and every card links to its listing.

### Pakistan-wide map coverage

Map Search checks the live Overpass provider first, with successful requests cached for one hour. The bundled Pakistan index can resolve populated places and return a dated OpenStreetMap extract if the live lookup fails or yields no matches. The fallback uses a city-center window, so the search can include nearby areas. Coverage varies by town and industry.

The bundled index is derived from the public [Geofabrik Pakistan extract](https://download.geofabrik.de/asia/pakistan.html). It contains OpenStreetMap place names and matching named points and ways. Data © OpenStreetMap contributors, available under the [Open Database License](https://www.openstreetmap.org/copyright). The snapshot can be rebuilt with `pip install osmium` and `python scripts/build_pakistan_index.py INPUT.pbf data/pakistan.osm.gz`.

### Reading problem evidence

Each lead shows what its sources support. A public report can appear as a problem signal with its exact excerpt and source link. The Multan maintenance brief includes a manually reviewed Amna Hall example, based on a BZU accommodation page and a dated retrieval of an undated public review. The original report does not establish the current condition or the complaint workflow. For leads without a relevant report, the card offers a public review search link.

### Qualifying prospects

Filter a search to show leads with a cited problem signal or a listed public business contact. A published report is a reason to follow up. Set Confirmed problem after direct confirmation, Buying interest after the prospect expresses interest, and Customer once they agree to use or buy the solution. These statuses require a conversation note in the tracker.

Search starts with a blank brief. The searchable City dropdown lists 20 Pakistani cities in alphabetical order. Type a name and press Enter if it is missing from the list.

### Industry coverage

The searchable industry dropdown contains 37 choices, from agriculture and manufacturing to finance, logistics, retail, education, and healthcare. Other mapped businesses covers named shops, offices, and trades outside the dedicated categories. Search results depend on name and industry tags in OpenStreetMap. Online-only, informal, and unmapped businesses can be missing.

Search results start with each prospect’s name and two actions. Search live opens a current web search for that organization. The contact button opens its cited public business channel when available or a contact web search. The app sends no messages. Enable Show evidence and save controls in the sidebar to see citations, scores, outreach drafts and tracker actions.

Customer Discovery Agent excludes businesses with explicit closure or inactive feature markers in map data, and skips live web-search candidates whose sources identify them as permanently closed. The app cannot verify operating status when sources omit it. Use Search live to check the current listing before contacting.

With Auto-detect from brief, Map Search uses industry keywords and common workflows to suggest up to three industries. It searches each of them in the selected city and groups the prospects by industry. These are market hypotheses. Choose a specific industry to limit the search.

When a brief has no recognized industry or workflow, Auto-detect still searches broad markets and labels them Industries to explore. The label distinguishes general starting points from matches tied to the brief.

Industry results include a short industry fit note with the workflow where the problem could arise and an outcome to test with the proposed solution. These notes are hypotheses and appear even when no businesses match the industry.
