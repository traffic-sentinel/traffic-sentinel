# Tested on real crashes

We have no crash records from an East African council yet. To test the method on
real records anyway, we used New York City's police collision data: 118,786 injury
crashes at 40,068 junctions, 2017-2019 and 2021-2023.

**This shows that the statistics behave on real crashes. It does not show how the
system performs in Kampala or Nairobi**, where roads, vehicles and reporting differ.

Repeat it: `python -m scripts.validate_open_data` (about a minute). It runs the
product's own functions. All results: [validation.json](validation.json).

## 1. Does the ranking find places that stay dangerous?

We ranked junctions on early years, then looked at later years.

| Ranked on | Checked on | Marked `PRIORITY` | Their share of later crashes | Compared with the average junction |
|---|---|---|---|---|
| 2017-2019 | 2021-2023 | 11% of junctions | 43% | 3.6 times |
| 2017-2018 | 2022-2023 | 10% | 38% | 3.6 times |
| 2018 | 2019 | 6% | 28% | 4.5 times |
| 2022 | 2023 | 6% | 27% | 4.4 times |

Inside one group of similar sites, our order is the same as the order by raw
count. The gain is in the numbers and the label, not the order.

## 2. Are the expected numbers right?

Later crashes at the 500 junctions with the most crashes before, after allowing for
the city-wide trend:

| Ranked on | Happened | Raw count predicted | We predicted |
|---|---|---|---|
| 2017-2019 | 6,821 | 8,296 (22% too high) | 6,886 (1% too high) |
| 2017-2018 | 4,375 | 5,781 (32% too high) | 4,434 (1% too high) |
| 2018 only | 2,436 | 3,510 (44% too high) | 2,237 (8% too low) |
| 2022 only | 2,215 | 3,272 (48% too high) | 1,994 (10% too low) |

**Use two or three years where you can.** With one year, we correct too much.

## 3. Does it claim success where nothing was done?

We pretended that the 1,000 worst junctions were treated. A good method should call
about 2.5% `REDUCED` by chance alone.

| Before → after | We said `REDUCED` | A plain before/after test said so |
|---|---|---|
| 2017-2019 → 2021-2023 | 4.2% | 13.6% |
| 2017-2018 → 2022-2023 | 3.2% | 10.0% |
| 2018 → 2019 | 0.2% | 2.5% |
| 2022 → 2023 | 0.1% | 1.4% |

**A weakness.** For the 100 very worst junctions over the longest gap, we said
`REDUCED` for 7% and `INCREASED` for 9%. New York did rebuild some junctions, and
2020 changed traffic, so part of this may be real. It still means that one verdict
at a very busy site is strong evidence, not proof. Check what else changed there.

## Limits of this test

- Junctions are matched by street name. Names changed format during 2024, so later
  years cannot be used. The script stops if fewer than 95% of crashes match.
- Sites were grouped by borough only. The data does not say which have signals.
- Injury crashes only: damage-only reports fell by half after 2019.
- 2020 is left out because of the pandemic.
- We do not know which junctions the city rebuilt.

## The whole system on real records

We also loaded 19,000 real Bronx records through the normal import. That led to two
changes:

- 801 records (4%) had no location, and one bad row used to block a whole file. A
  council can now choose to save the good rows. The rest are counted, listed and
  written in the audit trail.
- Import, clusters and reports took about 30 seconds each with 500 sites. They now
  take 1 to 4 seconds on the same laptop.

Source: NYPD Motor Vehicle Collisions, NYC Open Data
([h9gi-nx95](https://data.cityofnewyork.us/Public-Safety/Motor-Vehicle-Collisions-Crashes/h9gi-nx95)).
This repository holds only our totals, not the records.
