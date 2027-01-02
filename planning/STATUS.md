# Status

Last updated 2 January 2027. ✅ done · ⏳ next · ✋ needs a person

## Done

- ✅ Prototype audited and replaced: [the files and the reasons](https://github.com/traffic-sentinel/traffic-sentinel/tree/b5fe30f3b1982f04a6e472abb7fc5496333e084f/archive)
- ✅ Statistics tested against the Highway Safety Manual's worked example
- ✅ Method tested on 118,786 real injury crashes from New York, limits included
  (`docs/VALIDATION.md`)
- ✅ Whole system loaded with 18,199 real records; slow steps and bad-row handling fixed
- ✅ Multi-council API: roles, isolation, audit trail, crash import, screening,
  clusters, project evaluation, reports, GIS export
- ✅ Hazard reports by web and USSD (USSD tested locally only)
- ✅ Live sync: 5 sources, 26 cities, 6 countries, with visible freshness
- ✅ Public portal in 3 languages; council console
- ✅ Camera counter (tested on a generated video file; accuracy on real traffic unknown)
- ✅ Crash form for officers that works offline
- ✅ Fingerprint on every report, so a rewritten audit trail can be detected
- ✅ Weather source that allows commercial use, as a setting
- ✅ Government pack, privacy and security documents
- ✅ Merged to `main`. The public portal is live and publishes itself:
  <https://traffic-sentinel.github.io/traffic-sentinel/>
- ✅ Personal logins, so the audit trail names the person and not a shared key
- ✅ Icon of its own, and the portal and crash form can be installed on a phone (checked in Chrome
  on a computer; not yet on a real phone)
- ✅ Portal leads with the ranked danger spots; the console numbers sites on the map and in the
  list, shows who crashes involve, and works on a phone screen

## Needs a person

1. ✋ **Crash data.** Ask KCCA and the police traffic directorate for a
   data-sharing agreement. Everything else depends on this.
2. ✋ **Survey file in Git history.** The 2020 survey KML with informants' details
   is gone from the current files but remains in the public history. Removing it
   means rewriting history, which affects every clone. The team decides.
3. ✋ **Survey licence.** Open the HDX page and record the licence.
4. ✋ **Hosting** for the full service, with the country decided first.
5. ✋ Review of the French and Swahili text by native speakers.
6. ✋ **Nairobi crash data for research.** Apply at
   <https://microdata.worldbank.org/catalog/6249>. Read the terms: research only, no
   passing on. It would test the ranking on an East African city.
7. ✋ Company and ownership agreement: `docs/government/PROCUREMENT.md`.

## Leads

- Jinja City officials visited KCCA in October 2026 to learn about road design,
  speed management and traffic control
  ([allAfrica](https://allafrica.com/stories/202610300038.html)). Jinja is a
  natural first council to approach.

## Next to build

1. ⏳ Traffic volume inside the ranking, once counts exist for most sites. Crashes per
   million vehicles are already shown beside it
2. ⏳ Measure the camera counter against human counts
3. ⏳ A second step at sign-in, and single sign-on for councils that have it
4. ⏳ Amharic, Kinyarwanda, Luganda and Runyankole, with native speakers

## Tried and rejected

- **Risk score from vehicle count and hour.** Never checked against crashes.
- **Addis Ababa dataset for Uganda.** Wrong country, no locations.
- **Placing KCCA's spots on the map.** The report gives no coordinates.
- **One news request per country.** GDELT refused them; one combined request now.
