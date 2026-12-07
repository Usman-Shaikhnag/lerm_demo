# 07: Roll out to all six live labs

Spec: `../spec.md`. Glossary: Live lab.

**What to build:** The finished shared module reaches every live lab and is verified there. The sync script runs with the final module. A one-page deploy checklist per lab says how to update the server code, restart, and upgrade the module on `test_db_copy` only. After the developer pushes and deploys each lab, the contract check runs against that lab's `test_db_copy`, read-only, only after the developer approves that server, and reports pass/fail. The module is upgraded on the production database only after the lab passes. A quick tour of the app against each lab confirms visible features match its capabilities.

**Blocked by:** 02, 03, 04, 05, 06

**Status:** ready-for-human

- [ ] Sync run with the final module; local commits reviewed and pushed by the developer
- [ ] Deploy checklist written for each of knack17, structwel, nbml, geonyms, genstru, Makeinfra
- [ ] Contract check passes against each lab's `test_db_copy` (each run approved by the developer)
- [ ] App tour done against each lab
- [ ] Module upgraded on each lab's production database only after that lab passes
- [ ] Developer confirmed the shared test login cannot reach any production database
