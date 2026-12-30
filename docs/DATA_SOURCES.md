# Data sources

Checked on 23 December 2026 by calling each source from the development machine,
unless marked *not verified*.

## Live

| Source | What | Licence | Limits |
|---|---|---|---|
| [Open-Meteo](https://open-meteo.com/) | Rain, visibility, gusts, 6-hour outlook | CC BY 4.0 | **The free service is non-commercial.** Buy a plan, or switch to a source that allows it, before the first paying council |
| [MET Norway](https://api.met.no/doc/TermsOfService) (optional, `TS_WEATHER_SOURCE=met-norway`) | Rain now and for 6 hours | CC BY 4.0, commercial use allowed | Needs an identifying User-Agent; no visibility for this region |
| [GDELT](https://www.gdeltproject.org/) | News headlines and links | Free with attribution | One request per 5 seconds; often answers 429. Few stories outside Kenya and Uganda: 2 in a month for the other four countries together (checked 30 December 2026). Media attention, not a crash count |
| [OpenStreetMap](https://www.openstreetmap.org/copyright) via Overpass | Signals, crossings, calming, schools within 8 km | ODbL 1.0 | Volunteer mapping has gaps. Shared server: one city at a time, daily |
| [WHO GHO](https://www.who.int/data/gho) | `RS_196`, `RS_198`: deaths and rate, with range | *Not verified*; the code assumes CC BY-NC-SA 3.0 IGO | Modelled. Newest year 2023 for the rate, 2021 for the count. **Confirm commercial use** |
| [World Bank](https://data.worldbank.org/) | Population | CC BY 4.0 | Yearly. The API sometimes returns errors; the sync retries |

Map tiles come from openstreetmap.org, which suits light use only. A busy
deployment needs its own tile provider.

## Reference (published once, kept in `data/reference/`)

**Kampala high-risk spots, 2022-2024.** Table 3 of the
[Kampala Road Safety Report 2024](https://www.kcca.go.ug/media/docs/Kampala%20Annual%20Road%20Safety%20Report%202024.pdf)
by KCCA. Names and death counts as published. The report gives no coordinates, so
we show a list and do not guess positions.

**Ugandan highway hotspots, June 2020.** 234 places from the
[Rapid Assessment for Road Accidents and Safety](https://data.humdata.org/dataset/rapid-assessment-for-road-accidents-and-safety)
by the Uganda Red Cross Society, Ministry of Health and Uganda Police. Residents'
answers, not counts. **Licence not verified**: the page refuses automated reading,
so a person must check it.
The raw file also held informants' age, sex, occupation, education, village and
phone device ID. `scripts/build_survey_hotspots.py` drops all of that and rounds
positions to about 100 m.

## Used once, to test the method

**New York City collisions**, [h9gi-nx95](https://data.cityofnewyork.us/Public-Safety/Motor-Vehicle-Collisions-Crashes/h9gi-nx95).
Published openly by the city; the pages we read state no licence. We keep only our own
totals. Results: [VALIDATION.md](VALIDATION.md).

## Corrected from the prototype

- `RTA Dataset.csv` and `cleaned.csv` were described as Ugandan. They are from
  **Addis Ababa, Ethiopia**, 2017-2020
  ([Bedane, CC BY 4.0](https://data.mendeley.com/datasets/xytv86278f)). They have
  no coordinates. Kept in the project's history: [Addis Ababa dataset](https://github.com/traffic-sentinel/traffic-sentinel/tree/b5fe30f3b1982f04a6e472abb7fc5496333e084f/archive/addis_ababa_rta).
- The risk scores shown for named Kampala junctions were typed in by hand.
  Removed.

## Still missing

There is **no open, current, located crash feed** for any of the six countries
that we know of. The World Bank has published
[30,000 crash reports from Nairobi](https://blogs.worldbank.org/en/opendata/newly-released-dataset-maps-30-000-road-crashes-in-nairobi-using),
found through crowdsourcing
([catalogue](https://microdata.worldbank.org/catalog/6249), 2012-2023). It has places and
times but no reliable injuries. The library labels it licensed: a person must apply, it is
for research only, and it may not be passed on. Police-grade data sits with the police and city authorities. KCCA
reports that 98% of 2024 records in the Kampala police system have GPS, so a
data-sharing agreement is the most valuable next step for this project.
