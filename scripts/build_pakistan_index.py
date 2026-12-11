"""Build the shipped Pakistan search index from Geofabrik's public OSM extract.

Run with pyosmium installed: python scripts/build_pakistan_index.py INPUT.pbf OUTPUT.gz
"""
import gzip
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import osmium

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.industries import mapped_tags
from core.operating_status import inactive_map_feature
from core.pakistan_index import SCHEMA, city_key

PLACES = {"city": 0, "town": 1, "municipality": 2, "village": 3, "hamlet": 4}


class IndexBuilder(osmium.SimpleHandler):
    def __init__(self, db):
        super().__init__()
        self.db = db
        self.inactive_count = 0

    def feature(self, kind, row, lat, lon):
        name = row.tags.get("name:en") or row.tags.get("name")
        if not name or len(name) > 160:
            return
        tags = dict(row.tags)
        industries = mapped_tags(tags)
        if industries and inactive_map_feature(tags):
            self.inactive_count += 1
            industries = {}
        for category, (key, value) in industries.items():
            self.db.execute("INSERT INTO prospects VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (
                category, lat, lon, kind, row.id, name, key, value, row.tags.get("contact:phone", ""),
            ))
        place = row.tags.get("place")
        if place in PLACES:
            aliases = {city_key(part) for key in ("name", "name:en", "name:ur", "int_name", "alt_name", "alt_name:en")
                       for part in row.tags.get(key, "").split(";") if city_key(part)}
            for alias in aliases:
                self.db.execute("INSERT INTO places VALUES (?, ?, ?, ?, ?)", (alias, PLACES[place], name, lat, lon))

    def node(self, row):
        if (row.tags.get("name") or row.tags.get("name:en")) and row.location.valid():
            self.feature("node", row, row.location.lat, row.location.lon)

    def way(self, row):
        if not (row.tags.get("name") or row.tags.get("name:en")):
            return
        if row.tags.get("place") not in PLACES and not mapped_tags(dict(row.tags)):
            return
        coords = [(node.location.lat, node.location.lon) for node in row.nodes if node.location.valid()]
        if coords:
            lat = sum(point[0] for point in coords) / len(coords)
            lon = sum(point[1] for point in coords) / len(coords)
            self.feature("way", row, lat, lon)


def build(pbf, output):
    with TemporaryDirectory() as work:
        db_path = Path(work) / "pakistan.sqlite"
        with sqlite3.connect(db_path) as db:
            db.executescript(SCHEMA)
            reader = osmium.io.Reader(str(pbf))
            stamp = reader.header().get("osmosis_replication_timestamp")
            reader.close()
            if not stamp:
                stamp = datetime.fromtimestamp(Path(pbf).stat().st_mtime, timezone.utc).isoformat()
            db.execute("INSERT INTO metadata VALUES (?)", (stamp,))
            builder = IndexBuilder(db)
            builder.apply_file(str(pbf), locations=True, idx="sparse_file_array")
            print("Inactive named map features excluded:", builder.inactive_count)
            print("Snapshot", stamp)
            for table in ("places", "prospects"):
                print(table, db.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
            with gzip.open(output, "wt", encoding="utf-8", compresslevel=9) as destination:
                for table in ("metadata", "places", "prospects"):
                    for row in db.execute(f"SELECT * FROM {table}"):
                        fields = [round(value, 5) if isinstance(value, float) else value for value in row]
                        destination.write(json.dumps([table, *fields], ensure_ascii=False, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    build(*sys.argv[1:])
