"""Reduce the 2020 highway hotspot survey to place-level facts, without the people.

    python -m scripts.build_survey_hotspots raw.kml > data/reference/uganda_highway_hotspots_2020.json

The raw KML holds each informant's age, sex, occupation, education, village and
phone device ID next to a GPS fix. None of that is copied. Positions are rounded
to 3 decimals (about 100 m): enough for a highway stretch, not for a doorstep.
"""

import json
import sys

from defusedxml.ElementTree import parse

NS = "{http://www.opengis.net/kml/2.2}"


def build(path: str) -> dict:
    places = []
    for mark in parse(path).iter(NS + "Placemark"):
        d = {s.get("name"): (s.text or "").strip() for s in mark.iter(NS + "SimpleData")}
        places.append({
            "lat": round(float(d["_Record your current location:_latitude"]), 3),
            "lon": round(float(d["_Record your current location:_longitude"]), 3),
            "highway": d["joinHighway"], "district": d["D"].title(),
            "crash_frequency": d["Frequency"].lower(),
            "minutes_to_help": int(d["ResponseTime_Code"]),
        })
    places.sort(key=lambda p: (p["highway"], p["lat"], p["lon"]))
    return {
        "title": "Accident hotspots on Ugandan highways, June 2020",
        "source": "Rapid Assessment for Road Accidents and Safety: Uganda Red Cross Society, "
                  "Ministry of Health and Uganda Police",
        "link": "https://data.humdata.org/dataset/rapid-assessment-for-road-accidents-and-safety",
        "note": "What people living nearby told surveyors in June 2020. Not crash counts, and not current. "
                "Help times are the survey's answer bands, not measurements.",
        "places": places,
    }


if __name__ == "__main__":
    json.dump(build(sys.argv[1]), sys.stdout, indent=1, ensure_ascii=False)
