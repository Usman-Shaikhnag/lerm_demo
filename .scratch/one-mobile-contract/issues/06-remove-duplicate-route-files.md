# 06: Remove the duplicate route files

Spec: `../spec.md`.

**What to build:** On knack17_lerm, lerm_structwel and lerm_nbml, the second copy of the mobile request handlers inside the lab's core module is deleted, so every mobile request is answered by exactly one handler, the shared module's. Every request in the deleted copy already exists in the shared module (checked during planning; recheck before deleting). This is the only change allowed outside the mobile module, approved by the developer. Each deletion is a local commit; nothing is pushed.

**Blocked by:** 01

**Status:** ready-for-agent

- [x] Before deleting, confirmed that every request handled by the duplicate copy is handled by the shared module
- [x] The duplicate handler file and its registration are removed on the three branches, and nothing else in the core module changes
- [x] knack17 localhost still starts and the contract check passes, with each request answered by the shared module
- [x] Local commits only; nothing pushed

## Comments

Done as local commits (not pushed) in the lab repo: knack17_lerm `c271825ba`, lerm_structwel `e7b03497e` (file deleted; it was never imported on these two), lerm_nbml `62442da7f` (file deleted and its import removed from `lerm_civil/controllers/__init__.py`). Every route in the deleted copies exists in `server/lerm_mobile`. Contract check passes on knack17 localhost after restart. Not run on an nbml server (no local instance). geonyms and infra still import an empty copy of the file; left alone (out of scope).
