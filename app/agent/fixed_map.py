"""Map part of the fixed answer condition (map + table) for results that carry no geometry of their own:
values per district as coloured district areas, otherwise the districts or all of Berlin outlined."""
from __future__ import annotations

import json

from sqlalchemy import text
from sqlalchemy.orm import Session


def fixed_map_layer(db: Session, frame: dict | None) -> tuple[str, dict] | None:
    if not frame:
        return None
    fields = frame.get("fields") or []
    names = [f["name"] for f in fields]
    query = frame.get("query") or {}
    if "district" in names and frame.get("rows"):
        value = next((f for f in fields if f["type"] == "quantitative"), None)
        rows = {r["district"]: r.get(value["name"]) if value else None for r in frame["rows"]}
        geoms = db.execute(text("SELECT name, ST_AsGeoJSON(ST_Transform(ST_SimplifyPreserveTopology(geom, 20), 4326), 6) AS g "
                                "FROM emc.district WHERE name = ANY(:n)"), {"n": list(rows)}).all()
        feats = [{"type": "Feature", "geometry": json.loads(g.g), "properties": {"name": g.name, "value": rows[g.name]}}
                 for g in geoms]
        return "cells", {"type": "FeatureCollection", "features": feats,
                         "legend_unit": value.get("unit") if value else None}
    districts = query.get("districts")
    if districts:
        cond = " OR ".join(f"name ILIKE :d{k}" for k in range(len(districts)))
        params = {f"d{k}": f"%{d}%" for k, d in enumerate(districts)}
        geoms = db.execute(text(f"SELECT name, ST_AsGeoJSON(ST_Transform(ST_SimplifyPreserveTopology(geom, 20), 4326), 6) AS g "
                                f"FROM emc.district WHERE {cond}"), params).all()
    elif query.get("scope") == "berlin":
        geoms = db.execute(text("SELECT 'Berlin' AS name, ST_AsGeoJSON(ST_Transform(ST_SimplifyPreserveTopology("
                                "ST_Union(geom), 30), 4326), 6) AS g FROM emc.district")).all()
    else:
        return None  # the visible map section was searched: nothing extra to draw
    return "area", {"type": "FeatureCollection",
                    "features": [{"type": "Feature", "geometry": json.loads(g.g), "properties": {"name": g.name}} for g in geoms]}
