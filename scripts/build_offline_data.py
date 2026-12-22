#!/usr/bin/env python3
"""Build offline geocoding and station indexes from public gazetteers.

This script is intended to be run once (or whenever the CSV changes). Request
handling never geocodes fuel stations and never downloads gazetteer files.

Inputs (downloaded separately, not required at runtime):
  - Census 2024 National Places Gazetteer
  - GeoNames US dump (feature class P)
  - data/fuel-prices-for-be-assessment.csv

Outputs:
  - data/us_places.json.gz
  - data/stations.json
"""

from __future__ import annotations

import csv
import gzip
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CSV_PATH = DATA / "fuel-prices-for-be-assessment.csv"

US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI",
    "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN",
    "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH",
    "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA",
    "WV", "WI", "WY", "PR",
}

PLACE_SUFFIX = re.compile(
    r"\s+(city and borough|city|town|village|borough|municipality|cdp|"
    r"comunidad|zona urbana|urbana)$",
    re.I,
)

ALIASES = {
    ("bronx", "NY"): ("new york", "NY"),
    ("brooklyn", "NY"): ("new york", "NY"),
    ("hot springs national park", "AR"): ("hot springs", "AR"),
    ("pueblo of acoma", "NM"): ("acoma", "NM"),
    ("s coffeyville", "OK"): ("south coffeyville", "OK"),
    ("bois d arc", "MO"): ("bois d'arc", "MO"),
    ("canon city", "CO"): ("canon city", "CO"),
    ("sault sainte marie", "MI"): ("sault ste marie", "MI"),
    ("derby", "VT"): ("derby center", "VT"),
    ("dundee", "IL"): ("west dundee", "IL"),
    ("willington", "CT"): ("willington hill", "CT"),
    ("jacumba", "CA"): ("jacumba hot springs", "CA"),
}

# Towns that are missing from the populated-place indexes but appear in the CSV.
FALLBACK_COORDS = {
    ("baileyville", "ME"): (45.15433, -67.40858, "Baileyville"),
    ("corinth", "ME"): (45.00257, -69.02365, "Corinth"),
    ("crescent", "PA"): (40.55607, -80.22110, "Crescent"),
    ("east lyme", "CT"): (41.36843, -72.22175, "East Lyme"),
    ("willow beach", "AZ"): (35.87026, -114.65942, "Willow Beach"),
}


def normalize_city(name: str) -> str:
    s = (name or "").strip().lower()
    s = s.replace("&", " and ")
    s = s.replace(".", " ").replace("'", "").replace("'", "").replace("`", "")
    s = s.replace("-", " ")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = PLACE_SUFFIX.sub("", s).strip()
    s = re.sub(r"\bsaint\b", "st", s)
    s = re.sub(r"\bsainte\b", "ste", s)
    s = re.sub(r"\bmc\s+", "mc", s)
    s = re.sub(r"\bmac\s+", "mac", s)
    s = re.sub(r"\s+", "", s)
    return s


def place_key(city: str, state: str) -> str:
    city_n, state_n = city, state
    alias = ALIASES.get((city.strip().lower(), state.strip().upper()))
    if alias:
        city_n, state_n = alias
    return f"{normalize_city(city_n)}|{state_n.strip().upper()}"


def consider(index: dict, key: str, lat: float, lon: float, name: str, population: int, source: str) -> None:
    current = index.get(key)
    candidate = {
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "name": name,
        "population": int(population or 0),
        "source": source,
    }
    if current is None:
        index[key] = candidate
        return
    if candidate["population"] > current["population"]:
        index[key] = candidate
        return
    if candidate["population"] == current["population"] and current["source"] != "census" and source == "census":
        index[key] = candidate


def load_census(path: Path, index: dict) -> int:
    count = 0
    with path.open(newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        reader.fieldnames = [name.strip() for name in (reader.fieldnames or [])]
        for row in reader:
            row = { (k or "").strip(): (v or "").strip() for k, v in row.items() }
            state = (row.get("USPS") or "").strip().upper()
            name = (row.get("NAME") or "").strip()
            if state not in US_STATES or not name:
                continue
            try:
                lat = float(row["INTPTLAT"])
                lon = float(row["INTPTLONG"])
            except (KeyError, TypeError, ValueError):
                continue
            consider(index, f"{normalize_city(name)}|{state}", lat, lon, PLACE_SUFFIX.sub("", name).strip(), 0, "census")
            count += 1
    return count


def load_geonames(path: Path, index: dict) -> int:
    count = 0
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 15 or parts[6] != "P":
                continue
            name = parts[1].strip()
            state = parts[10].strip().upper()
            if state not in US_STATES or not name:
                continue
            try:
                lat = float(parts[4])
                lon = float(parts[5])
                population = int(parts[14] or 0)
            except ValueError:
                continue
            consider(index, f"{normalize_city(name)}|{state}", lat, lon, name, population, "geonames")
            ascii_name = parts[2].strip()
            if ascii_name and ascii_name != name:
                consider(index, f"{normalize_city(ascii_name)}|{state}", lat, lon, name, population, "geonames")
            count += 1
    return count


def load_stations(index: dict) -> tuple[list[dict], list[tuple[str, str]]]:
    best: dict[str, dict] = {}
    with CSV_PATH.open(newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            state = (row.get("State") or "").strip().upper()
            if state not in US_STATES:
                continue
            station_id = (row.get("OPIS Truckstop ID") or "").strip()
            try:
                price = float(row.get("Retail Price") or "")
            except ValueError:
                continue
            city = (row.get("City") or "").strip()
            record = {
                "id": station_id,
                "name": (row.get("Truckstop Name") or "").strip(),
                "address": re.sub(r"\s+", " ", (row.get("Address") or "").strip()),
                "city": city,
                "state": state,
                "rack_id": (row.get("Rack ID") or "").strip(),
                "price": round(price, 5),
            }
            previous = best.get(station_id)
            if previous is None or record["price"] < previous["price"]:
                best[station_id] = record

    stations = []
    misses = []
    for record in best.values():
        key = place_key(record["city"], record["state"])
        place = index.get(key)
        if place is None:
            # Retry with collapsed alias-free key.
            place = index.get(f"{normalize_city(record['city'])}|{record['state']}")
        if place is None:
            fallback = FALLBACK_COORDS.get((record["city"].strip().lower(), record["state"]))
            if fallback:
                lat, lon, name = fallback
                place = {"lat": lat, "lon": lon, "name": name}
        if place is None:
            misses.append((record["city"], record["state"]))
            continue
        stations.append(
            {
                **record,
                "lat": place["lat"],
                "lon": place["lon"],
            }
        )
    stations.sort(key=lambda item: (item["state"], item["city"], item["id"]))
    return stations, misses


def main() -> int:
    census_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/gazetteer/2024_Gaz_place_national.txt")
    geonames_path = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("/tmp/gazetteer/US.txt")
    if not census_path.exists() or not geonames_path.exists():
        print("Gazetteer files not found. Pass census and GeoNames paths.", file=sys.stderr)
        return 1

    index: dict[str, dict] = {}
    census_n = load_census(census_path, index)
    geonames_n = load_geonames(geonames_path, index)
    print(f"Loaded {census_n} census places and {geonames_n} GeoNames populated places")
    print(f"Unique place keys: {len(index)}")

    places_path = DATA / "us_places.json.gz"
    with gzip.open(places_path, "wt", encoding="utf-8") as handle:
        json.dump(index, handle, separators=(",", ":"))
    print(f"Wrote {places_path} ({places_path.stat().st_size} bytes)")

    stations, misses = load_stations(index)
    stations_path = DATA / "stations.json"
    stations_path.write_text(json.dumps(stations, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(stations)} geocoded US stations to {stations_path}")
    if misses:
        unique_misses = sorted(set(misses))
        print(f"Unmatched city/state pairs ({len(unique_misses)}):")
        for city, state in unique_misses:
            print(f"  {city}, {state}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
