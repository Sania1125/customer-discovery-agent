"""Dated OSM coverage index for Pakistani cities and their surrounding areas."""
import gzip
import json
import sqlite3
import tempfile
import unicodedata
from contextlib import closing
from datetime import datetime
from functools import lru_cache
from threading import Lock
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "pakistan.osm.gz"
_WORKSPACE = tempfile.TemporaryDirectory(prefix="market-pakistan-")
_INIT_LOCK = Lock()


def city_key(value):
    text = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(text.split())


SCHEMA = """
CREATE TABLE prospects (category TEXT, lat REAL, lon REAL, kind TEXT, osm_id INTEGER,
                        name TEXT, tag_key TEXT, tag_value TEXT, phone TEXT);
CREATE TABLE places (alias TEXT, priority INTEGER, name TEXT, lat REAL, lon REAL);
CREATE TABLE metadata (snapshot TEXT);
"""
INSERTS = {
    "metadata": "INSERT INTO metadata VALUES (?)",
    "places": "INSERT INTO places VALUES (?, ?, ?, ?, ?)",
    "prospects": "INSERT INTO prospects VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
}


def database():
    path = Path(_WORKSPACE.name) / "pakistan.sqlite"
    with _INIT_LOCK:
        if not path.exists():
            temporary = path.with_suffix(".tmp")
            temporary.unlink(missing_ok=True)
            with closing(sqlite3.connect(temporary)) as db, gzip.open(DATA, "rt", encoding="utf-8") as source:
                db.executescript(SCHEMA)
                for line in source:
                    table, *row = json.loads(line)
                    db.execute(INSERTS[table], row)
                db.execute("CREATE INDEX place_alias ON places(alias, priority)")
                db.execute("CREATE INDEX prospect_area ON prospects(category, lat, lon)")
                db.commit()
            temporary.replace(path)
    return path


def connect():
    return sqlite3.connect(f"{database().as_uri()}?mode=ro", uri=True)


@lru_cache(maxsize=1)
def pakistan_cities():
    """Return the display names of indexed cities, towns, and municipalities."""
    with closing(connect()) as db:
        rows = db.execute("SELECT DISTINCT name FROM places WHERE priority <= 2 ORDER BY name")
        names = {city_key(name): name for (name,) in rows}
    return tuple(sorted(names.values(), key=str.casefold))


def city_center(city):
    with closing(connect()) as db:
        row = db.execute(
            """SELECT name, lat, lon FROM places WHERE alias=?
               ORDER BY priority, CASE WHEN lower(name)=? THEN 0 ELSE 1 END, name, lat, lon LIMIT 1""",
            (city_key(city), city_key(city)),
        ).fetchone()
    return row


def index_records(area, category):
    south, west, north, east = area
    lat, lon = (south + north) / 2, (west + east) / 2
    with closing(connect()) as db:
        date = db.execute("SELECT snapshot FROM metadata").fetchone()[0]
        rows = db.execute(
            """SELECT kind, osm_id, name, tag_key, tag_value, phone FROM prospects
               WHERE category=? AND lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?
               ORDER BY ((lat-?)*(lat-?)+(lon-?)*(lon-?)), osm_id LIMIT 130""",
            (category, south, north, west, east, lat, lat, lon, lon),
        ).fetchall()
    records = [{"type": kind, "id": osm_id, "tags": {"name": name, key: value, "contact:phone": phone}}
               for kind, osm_id, name, key, value, phone in rows]
    return records, datetime.fromisoformat(date.replace("Z", "+00:00"))
