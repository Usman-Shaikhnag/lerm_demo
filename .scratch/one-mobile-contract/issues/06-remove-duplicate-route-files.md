# 06: Remove the duplicate route files

Spec: `../spec.md`.

**What to build:** On knack17_lerm, lerm_structwel and lerm_nbml, the second copy of the mobile request handlers inside the lab's core module is deleted, so every mobile request is answered by exactly one handler, the shared module's. Every request in the deleted copy already exists in the shared module (checked during planning; recheck before deleting). This is the only change allowed outside the mobile module, approved by the developer. Each deletion is a local commit; nothing is pushed.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Before deleting, confirmed that every request handled by the duplicate copy is handled by the shared module
- [ ] The duplicate handler file and its registration are removed on the three branches, and nothing else in the core module changes
- [ ] knack17 localhost still starts and the contract check passes, with each request answered by the shared module
- [ ] Local commits only; nothing pushed
