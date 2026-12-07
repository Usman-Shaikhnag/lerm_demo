# 05: Sync script for the live labs

Spec: `../spec.md`. ADR: `docs/adr/0001-one-mobile-contract-for-all-labs.md`. Glossary: Live lab.

**What to build:** A script copies the shared `lerm_mobile` unchanged into each live lab's branch of `lerm_civil_products` (knack17_lerm, lerm_structwel, lerm_nbml, lerm_geonyms, lerm_genstru, lerm_infra) at the module's usual place, and commits it locally on that branch. It never pushes. It remembers what it last synced to each branch, and refuses to overwrite a branch whose copy changed since, showing the difference instead. It adds the module to genstru, which doesn't have it yet. Dead labs are never touched.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Running the script leaves each live lab branch with an identical copy of the shared module, as one local commit per branch
- [ ] Nothing is pushed
- [ ] A branch whose copy was edited since the last sync is skipped, with the difference shown, and the others still sync
- [ ] genstru gains the module
- [ ] Running it twice with no changes produces no new commits
- [ ] The script touches only the module's folder on each branch
- [ ] Dead lab branches and `main` are never touched
