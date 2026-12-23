# Status

Last updated 23 December 2026. ✅ done · ⏳ next · ✋ needs a person

## Done

- ✅ Prototype audited and archived; reasons in `archive/README.md`
- ✅ Statistics tested against the Highway Safety Manual's worked example
- ✅ Multi-council API: roles, isolation, audit trail, crash import, screening,
  clusters, project evaluation, reports, GIS export
- ✅ Hazard reports by web and USSD (USSD tested locally only)
- ✅ Live sync: 5 sources, 26 cities, 6 countries, with visible freshness
- ✅ Public portal in 3 languages; council console
- ✅ Camera counter (logic tested; accuracy on real video unknown)
- ✅ Government pack, privacy and security documents

## Needs a person

1. ✋ **Crash data.** Ask KCCA and the police traffic directorate for a
   data-sharing agreement. Everything else depends on this.
2. ✋ **Survey file in Git history.** The 2020 survey KML with informants' details
   is gone from the current files but remains in the public history. Removing it
   means rewriting history, which affects every clone. The team decides.
3. ✋ **Survey licence.** Open the HDX page and record the licence.
4. ✋ **Turn on the live portal.** Two settings, in `docs/OPERATIONS.md`.
5. ✋ **Hosting** for the full service, with the country decided first.
6. ✋ Review of the French and Swahili text by native speakers.
7. ✋ Company and ownership agreement: `docs/government/PROCUREMENT.md`.

## Leads

- Jinja City officials visited KCCA in October 2026 to learn about road design,
  speed management and traffic control
  ([allAfrica](https://allafrica.com/stories/202610300038.html)). Jinja is a
  natural first council to approach.

## Next to build

1. ⏳ Traffic volume in the ranking, once counts exist for most sites
2. ⏳ Measure the camera counter against human counts
3. ⏳ Personal logins (single sign-on) in place of shared keys
4. ⏳ Weather source that allows commercial use
5. ⏳ Offline crash-entry form for officers
6. ⏳ Amharic, Kinyarwanda, Luganda and Runyankole, with native speakers

## Tried and rejected

- **Risk score from vehicle count and hour.** Never checked against crashes.
- **Addis Ababa dataset for Uganda.** Wrong country, no locations.
- **Placing KCCA's spots on the map.** The report gives no coordinates.
- **One news request per country.** GDELT refused them; one combined request now.
