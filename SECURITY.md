# Security

## Report a problem

Use **Security → Report a vulnerability** on GitHub. Please do not open a public
issue. No council data is needed to show a flaw.

## What is protected, and how

| Threat | Protection |
|---|---|
| One council reading another's data | Every query is scoped to the key's authority; wrong authority gives 404. Tested on every route |
| Stolen or guessed passwords | scrypt, at least 12 characters, chosen by the person with a one-time code; 10 tries per account in 15 minutes; logins end after 12 hours, on sign-out and on any change of access |
| Stolen or guessed keys | 256-bit random keys, stored as SHA-256, with expiry and revocation; repeated failures are limited |
| Too much power | Roles: viewer, editor, admin, platform |
| Quiet changes to records | Hash-chained audit trail. Editing or removing an entry breaks the chain |
| Personal data arriving by mistake | Import and API refuse unknown and personal fields |
| Flooding | Limits per address and on request size; 429 replies |
| Fake USSD calls | Secret in the callback address, compared in constant time |
| Script injection | Escaped output, strict Content-Security-Policy, no third-party scripts |
| Spreadsheet formulas in exports | Cells are neutralised |
| Unsafe dependencies | Pinned versions; pip-audit, bandit and secret scanning in CI |

## Known limits

- Rate limits are in memory: one process only, reset on restart.
- Someone with full database access could rewrite the whole audit chain, or cut
  off its newest entries. Every printed report therefore carries a fingerprint of the
  trail. Keep a report outside the system each month, and check it under Admin.
- The USSD secret is in a URL. Keep access logs private, and restrict the route to
  the provider's addresses at the proxy.
- Logins have no second step such as a phone code, and no single sign-on. Both are
  on the roadmap.
- Someone who keeps guessing can keep one account locked. The person's open login
  still works, and an admin's machine key can be used meanwhile.
- No independent security test has been done.

## If a key leaks

1. Revoke it in the console (Admin → Keys), or as the operator.
2. Read the audit trail from the time it leaked.
3. Issue a new key. Change `TS_USSD_TOKEN` if that leaked.

## If data leaks

1. Revoke keys, keep the logs, take a database copy.
2. Tell the council at once. In Uganda, section 23 of the Data Protection and
   Privacy Act requires immediate notice to the Authority.
3. Write down what happened and what changed.
