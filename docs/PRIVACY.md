# Privacy

Written for a council's data protection officer. It is a design description, not
legal advice.

## What is held

| Data | Personal? | Kept |
|---|---|---|
| Crash: place, time, severity, casualty counts, road-user types | Not by itself. A rare crash could be recognised by someone who knows of it | Until the council deletes it |
| Hazard report: type, place, time | No contact details asked for or stored | Free-text place (USSD) is erased when the case closes |
| Traffic counts | No | Until the council deletes them |
| Video | Read on the council's computer, never stored or sent by our tool | Not kept |
| API keys | Stored as hashes | Until deleted |

Never collected: names, phone numbers, number plates, ID numbers, faces.

## How that is enforced

- The import refuses a file with columns that look like names, phones, plates,
  IDs, addresses or emails, and refuses any column it does not know.
- The API rejects unknown fields.
- The USSD handler does not read the caller's number. The telecom provider still
  sees it, under its own contract.
- Exact crash points are visible only to the council. The public sees priority
  sites only if the council publishes them.

## Uganda: Data Protection and Privacy Act, 2019

Read from the [Act on Parliament's site](https://bills.parliament.ug/attachments/Data%20Protection%20and%20Privacy%20Act%202019.pdf).

| Section | What it says | Here |
|---|---|---|
| 7(2)(b)(i) | Consent is not needed where processing is necessary for a public body's proper performance of a public duty | Likely basis for a council; its lawyer confirms |
| 9 | Restricts special personal data, including health status | Injury severity is stored per crash, never per person |
| 14 | Minimality | No field exists for identity |
| 18 | Keep no longer than necessary | Council controls deletion |
| 19 | Data stored outside Uganda needs equivalent protection or consent | **Decide the hosting country before a pilot** |
| 20-21 | Security measures; processor duties | [SECURITY.md](../SECURITY.md); a written contract is needed |
| 23 | Notify the Authority immediately of a breach | Steps in SECURITY.md |

Registration with the Personal Data Protection Office should be settled before a
pilot. Kenya, Tanzania, Rwanda, Ethiopia and DR Congo have their own rules, which
**have not been reviewed yet**. No council data from those countries should be
taken until they have.
