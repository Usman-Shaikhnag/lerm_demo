# 01: Bring the shared mobile module into the app repo, with a first contract check

Spec: `../spec.md`. ADR: `docs/adr/0001-one-mobile-contract-for-all-labs.md`.

**What to build:** The one real copy of `lerm_mobile` lives in this repo, next to the app. It starts from the knack17 edition (identical to structwel's; every other edition's requests are a subset of it). A contract check logs in to knack17 running on the developer's machine, exactly as the phone does, and checks the basic mobile contract: login, menus, installed apps, records list, record read. It reports pass/fail per request. Read-only by default. Lab addresses and test logins are read from the developer's git-ignored local file, never committed.

**Blocked by:** None (can start immediately)

**Environment:** knack17 runs on the developer's machine at `http://localhost:8080`. It is not listed in the local logins file; find its database via the database list request and ask the developer for the login if needed.

**Status:** ready-for-agent

- [ ] The shared module in this repo matches the knack17 edition of `lerm_mobile` (no behaviour changes in this ticket)
- [ ] knack17 on the developer's machine runs with the shared module in place of its branch copy
- [ ] The contract check logs in and passes for login, menus, installed apps, records list and record read on knack17 localhost
- [ ] The contract check makes no request that creates or changes data unless explicitly enabled
- [ ] The contract check can target any lab listed in the local logins file, but runs against a remote lab only when explicitly named
- [ ] No password or login appears in any committed file
- [ ] Nothing outside the mobile app and the mobile module is changed
