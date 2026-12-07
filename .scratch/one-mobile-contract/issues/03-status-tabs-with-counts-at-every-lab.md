# 03: Status tabs with counts work at every lab

Spec: `../spec.md`.

**What to build:** Record lists for SRFs, samples and ELNs show status tabs with counts computed over the whole search, and tapping a tab loads that stage's records from the server rather than filtering only what's already loaded. The server-side part (per-group titles, counts and filters, plus an optional group filter on the records request) is taken from the infra/geonyms edition of `lerm_mobile` into the shared module. The app-side part is the change currently uncommitted in the records screen, which is committed with it.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] The records request returns groups (title, count, filter) when a group field is given
- [ ] Sending a group filter narrows the records and the total count to that group
- [ ] SRF, sample and ELN lists show status tabs with counts on knack17 localhost
- [ ] Tapping a tab shows every record in that stage, including ones not yet loaded
- [ ] A server that doesn't return groups still shows a working list (tabs fall back to loaded records)
- [ ] The contract check covers groups and the group filter
