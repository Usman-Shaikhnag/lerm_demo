# 1. One mobile contract for all labs

Date: 2026-12-07
Status: Accepted

## Context

Each lab runs its own branch of `lerm_civil_products` (Odoo 17) because each lab's SRF / sample / ELN process differs slightly. The mobile app is meant to be one app for every lab, but the server side of it drifted with the branches:

- `lerm_mobile/controllers/lerm_mobile.py` existed in five different versions across branches; one live lab (genstru) had no module at all.
- On knack17, structwel and nbml the same `/mobile/*` routes were also defined in `lerm_civil/controllers/lerm_mobile.py`, so which handler answered depended on module load order.
- The app called three routes (`add_sample`, `update_sample`, `sample_wizard_data`) that no branch had ever implemented.

The result: no lab had every feature working.

## Decision

1. **One real copy.** `lerm_mobile` is edited only in this repo, at `server/lerm_mobile/`. A sync script copies it, unchanged, into every live lab branch of `lerm_civil_products` and commits locally; a human reviews and pushes. The script refuses to overwrite a branch whose copy was edited since the last sync.
2. **Thin routes.** A `/mobile/*` route validates input, calls a method on the lab's own model, and returns a fixed shape. Lab-specific process stays in that lab's `lerm_civil`; `lerm_mobile` contains no lab-specific code.
3. **Server-driven app.** `/mobile/capabilities` returns a contract version and the features the lab supports, detected from what the lab's models actually provide. The app shows only supported features, never checks which lab it is talking to, and treats a server without `/mobile/capabilities` as contract version 0 (basic features only).
4. **Additive changes only.** Once contract version 1 ships, routes and response fields may be added but never removed or renamed; a breaking change requires a new contract version.

## Alternatives considered

- **Merge all lab branches into one Odoo codebase with per-lab settings.** Fixes the root cause but means reconciling branches 200–1,700 commits apart while labs keep changing them. Deferred; this decision does not block it.
- **`lerm_mobile` as its own repo, added to each branch as a git submodule.** Cleaner, but changes every lab server's deploy steps. A copy-and-sync script keeps deploys unchanged; we can switch later.
- **Per-lab conditions or builds in the app.** Multiplies app variants and repeats the drift problem on the phone side.

## Consequences

- Never edit `lerm_mobile` inside a `lerm_civil_products` branch; edit it here and sync.
- An app change and the server change it needs land in one commit in this repo.
- A lab whose process lacks a feature (e.g. no `add_sample` method) reports that feature as off rather than failing.
