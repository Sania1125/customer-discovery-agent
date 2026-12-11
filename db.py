"""SQLite tracker and a versioned CSV backup for live leads."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from schemas import Lead

STATUSES = (
    "Verified prospect",
    "Problem signal",
    "Confirmed problem",
    "Buying interest",
    "Customer",
)
CONVERSATION_STATUSES = frozenset(STATUSES[2:])
COLUMNS = (
    "backup_version", "name", "location", "industry", "status", "notes",
    "evidence_strength", "source_urls", "lead_json", "notes_json",
)
MAX_BACKUP_BYTES = 10_000_000
MAX_NOTES = 4_000


@dataclass(frozen=True)
class SavedLead:
    lead: Lead
    status: str
    notes: str


def spreadsheet_text(value: str) -> str:
    """Keep public text and user notes inert when viewing a CSV in spreadsheets."""
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def _validate_live(lead: Lead) -> None:
    if lead.sample or any(
        source.source_type.casefold() == "sample" for source in lead.sources
    ):
        raise ValueError("SAMPLE leads cannot be saved or imported.")
    if not lead.sources:
        raise ValueError("A lead needs retrieved sources before it can be saved.")


class LeadStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as database:
            database.execute(
                """
                CREATE TABLE IF NOT EXISTS leads (
                    id TEXT PRIMARY KEY,
                    lead_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT ''
                )
                """
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        database = sqlite3.connect(self.path, timeout=5)
        try:
            with database:
                yield database
        finally:
            database.close()

    def save(self, lead: Lead) -> None:
        _validate_live(lead)
        suggested = STATUSES[1] if lead.scores.problem > 0 else STATUSES[0]
        with self._connect() as database:
            database.execute(
                """
                INSERT INTO leads(id, lead_json, status)
                VALUES (?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET lead_json = excluded.lead_json
                """,
                (lead.id, lead.model_dump_json(), suggested),
            )

    def all(self) -> list[SavedLead]:
        with self._connect() as database:
            rows = database.execute(
                "SELECT lead_json, status, notes FROM leads ORDER BY id"
            ).fetchall()
        saved = [SavedLead(Lead.model_validate_json(lead), status, notes) for lead, status, notes in rows]
        return sorted(saved, key=lambda entry: (entry.lead.name.casefold(), entry.lead.id))

    def update(self, lead_id: str, status: str, notes: str) -> None:
        if status not in STATUSES:
            raise ValueError("Select a valid tracker status.")
        if status in CONVERSATION_STATUSES and not notes.strip():
            raise ValueError("Add a note documenting the conversation, interest, or agreement before saving this status.")
        if len(notes) > MAX_NOTES:
            raise ValueError(f"Keep notes within {MAX_NOTES:,} characters.")
        with self._connect() as database:
            cursor = database.execute(
                "UPDATE leads SET status = ?, notes = ? WHERE id = ?",
                (status, notes, lead_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("This lead is no longer available in the tracker.")

    def export_csv(self) -> str:
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=COLUMNS)
        writer.writeheader()
        for entry in self.all():
            lead = entry.lead
            writer.writerow(
                dict(
                    backup_version=1,
                    name=spreadsheet_text(lead.name),
                    location=spreadsheet_text(lead.location),
                    industry=spreadsheet_text(lead.industry),
                    status=entry.status,
                    notes=spreadsheet_text(entry.notes),
                    evidence_strength=spreadsheet_text(lead.scores.strength),
                    source_urls=" | ".join(dict.fromkeys(source.url for source in lead.sources)),
                    lead_json=lead.model_dump_json(),
                    notes_json=json.dumps(entry.notes, ensure_ascii=False),
                )
            )
        return buffer.getvalue()

    def import_csv(self, payload: bytes) -> tuple[int, int]:
        """Restore this app's own export. Keep existing rows and their notes."""
        if len(payload) > MAX_BACKUP_BYTES:
            raise ValueError("Choose a CSV backup smaller than 10 MB.")
        seen = set()
        records = []
        try:
            reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig"), newline=""), strict=True)
            if not reader.fieldnames or tuple(reader.fieldnames) != COLUMNS:
                raise ValueError("Choose a CSV backup exported by Customer Discovery Agent.")
            for row in reader:
                try:
                    if None in row or row["backup_version"] != "1" or row["status"] not in STATUSES:
                        raise ValueError("Invalid backup version or status.")
                    lead = Lead.model_validate_json(row["lead_json"])
                    _validate_live(lead)
                    notes = json.loads(row["notes_json"])
                    if not isinstance(notes, str) or len(notes) > MAX_NOTES:
                        raise ValueError("Invalid notes.")
                    if lead.id in seen:
                        raise ValueError("Duplicate lead ID.")
                    seen.add(lead.id)
                    records.append((lead.id, lead.model_dump_json(), row["status"], notes))
                except (TypeError, ValueError) as error:
                    raise ValueError(f"Invalid backup entry at CSV line {reader.line_num}.") from error
        except (csv.Error, UnicodeError) as error:
            raise ValueError("The CSV could not be read. Use an unedited UTF-8 tracker backup.") from error
        with self._connect() as database:
            cursor = database.executemany(
                """
                INSERT INTO leads(id, lead_json, status, notes)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO NOTHING
                """,
                records,
            )
        return cursor.rowcount, len(records) - cursor.rowcount
