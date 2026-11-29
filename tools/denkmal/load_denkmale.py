"""Denkmalkarte Berlin (Landesdenkmalamt, WFS gdi.berlin.de/services/wfs/denkmale, Lizenz dl-de/zero-2.0) laden und
den Gebäuden zuordnen.

  core_bldg.monument           eine Zeile je Denkmalfläche: gisid, obj_nr, typ, link, geom (25833)
  core_bldg.building_monument  je Gebäude die Denkmale, die mindestens MIN_SHARE seiner Grundfläche überdecken:
                               uuid, types (z. B. "Baudenkmal, Ensemble"), obj_nrs, links, share

Typen der Liste: Baudenkmal, Gesamtanlage, Ensemble, Gartendenkmal, Bodendenkmal. Gesamtanlage und Ensemble sind
Flächen, die mehrere Gebäude umfassen: ein Gebäude darin steht als Teil davon unter Schutz, ist aber nicht
unbedingt selbst Baudenkmal. Die Liste enthält keine Namen; der Link führt zur Denkmaldatenbank.

Aufruf: python load_denkmale.py [--file denkmale.json]   (ohne --file wird der WFS abgefragt)
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "kaelte"))
from kaelte_ist_schaetzung import dsn_from_env_file  # noqa: E402

WFS = ("https://gdi.berlin.de/services/wfs/denkmale?SERVICE=WFS&REQUEST=GetFeature&VERSION=2.0.0"
       "&TYPENAMES=denkmale:denkmale&OUTPUTFORMAT=application/json&SRSNAME=EPSG:25833")
MIN_SHARE = 0.5  # Anteil der Gebäudegrundfläche innerhalb der Denkmalfläche
TYPE_ORDER = ["Baudenkmal", "Gesamtanlage", "Ensemble", "Gartendenkmal", "Bodendenkmal"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file")
    ap.add_argument("--dsn")
    a = ap.parse_args()
    if a.file:
        data = json.loads(Path(a.file).read_text(encoding="utf8"))
    else:
        with urllib.request.urlopen(WFS, timeout=600) as r:
            data = json.load(r)
    feats = data["features"]
    print(f"{len(feats)} Denkmalflächen")
    with psycopg.connect(a.dsn or dsn_from_env_file()) as con, con.cursor() as cur:
        cur.execute("""
            DROP TABLE IF EXISTS core_bldg.building_monument;
            DROP TABLE IF EXISTS core_bldg.monument;
            CREATE TABLE core_bldg.monument (
                gisid text PRIMARY KEY, obj_nr text, typ text, link text,
                geom geometry(MultiPolygon, 25833));""")
        with cur.copy("COPY core_bldg.monument (gisid, obj_nr, typ, link) FROM STDIN") as cp:
            for f in feats:
                p = f["properties"]
                cp.write_row((p["gisid"], p.get("id"), p.get("typ"), p.get("link")))
        # Geometrien getrennt setzen (COPY kann kein ST_GeomFromGeoJSON)
        cur.execute("CREATE TEMP TABLE g (gisid text, gj text)")
        with cur.copy("COPY g FROM STDIN") as cp:
            for f in feats:
                cp.write_row((f["properties"]["gisid"], json.dumps(f["geometry"])))
        cur.execute("""
            UPDATE core_bldg.monument m SET geom = ST_Multi(ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(g.gj), 25833)))
            FROM g WHERE g.gisid = m.gisid;
            CREATE INDEX ON core_bldg.monument USING gist (geom);
            ANALYZE core_bldg.monument;""")
        cur.execute(f"""
            CREATE TABLE core_bldg.building_monument AS
            WITH hit AS (
                SELECT b.uuid, m.typ, m.obj_nr, m.link,
                       ST_Area(ST_Intersection(b.geom, m.geom)) / NULLIF(ST_Area(b.geom), 0) AS share
                FROM emc.building b JOIN core_bldg.monument m ON ST_Intersects(b.geom, m.geom)
            )
            SELECT uuid,
                   string_agg(DISTINCT typ, ', ') AS types,
                   string_agg(DISTINCT obj_nr, ', ') AS obj_nrs,
                   string_agg(DISTINCT link, ' ') AS links,
                   bool_or(typ = 'Baudenkmal') AS is_baudenkmal,
                   round(max(share)::numeric, 2) AS share
            FROM hit WHERE share >= {MIN_SHARE}
            GROUP BY uuid;
            ALTER TABLE core_bldg.building_monument ADD PRIMARY KEY (uuid);
            COMMENT ON TABLE core_bldg.monument IS 'Denkmalkarte Berlin (Landesdenkmalamt, WFS denkmale, dl-de/zero-2.0), tools/denkmal/load_denkmale.py';
            COMMENT ON TABLE core_bldg.building_monument IS 'Gebäude mit >= {int(MIN_SHARE * 100)} % Grundfläche in einer Denkmalfläche, tools/denkmal/load_denkmale.py';""")
        cur.execute("SELECT count(*), count(*) FILTER (WHERE is_baudenkmal) FROM core_bldg.building_monument")
        n, nb = cur.fetchone()
        cur.execute("""SELECT t, count(*) FROM core_bldg.building_monument, unnest(string_to_array(types, ', ')) t
                       GROUP BY t ORDER BY 2 DESC""")
        print(f"{n} Gebäude in Denkmalflächen, davon {nb} in einem Baudenkmal;", cur.fetchall())
        con.commit()


if __name__ == "__main__":
    main()
