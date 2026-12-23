# Archive

Kept for history. Nothing here is used, tested or maintained.

## `mvp_2026_06/`

The June 2026 prototype by the team, including the backend first contributed by
Ahereza Nobert. It proved the idea and was shown to the Ministry of ICT showcase.
It was replaced because, for a public body, it had problems that patches could not
fix:

- risk scores for real Kampala junctions were typed in by hand
- the risk formula used the time the program ran, not the time of the video
- it read `high_density_frames`, which the video step never wrote
- there was no sign-in, and opening `/api/clear` deleted all results
- uploaded file names were used as paths without checking
- the Dockerfile was empty

## `addis_ababa_rta/`

12,316 crashes from Addis Ababa, Ethiopia, 2017-2020. Tarikwa Tesfa Bedane,
*Road Traffic Accident Dataset of Addis Ababa City*, CC BY 4.0,
https://doi.org/10.17632/xytv86278f.2. The notebook describes this data; read its
charts as **Addis Ababa, not Uganda**. Good for teaching. No coordinates.
