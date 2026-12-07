# One mobile contract for all live labs

Status: ready-for-agent

See `docs/adr/0001-one-mobile-contract-for-all-labs.md` and `GLOSSARY.md` (Lab, Live lab, Dead lab, Mobile contract, Contract version, Feature).

## Problem Statement

LERM Mobile was meant to be one app that every lab uses, but today it works properly at no lab. Each live lab runs its own branch of the Odoo code, and the server side of the mobile app drifted with those branches:

- The mobile contract exists in five different editions across lab branches; genstru has none at all.
- On knack17, structwel and nbml the same mobile requests are answered by two competing handlers, so which code runs depends on module load order. The same button can behave differently from one restart to the next.
- The app's add-sample and edit-sample screens call three requests that no lab has ever implemented.
- The app's record-list group tabs depend on server behaviour only infra and geonyms have.

From a lab user's perspective: some screens work, some fail with errors, some silently show nothing, and what works differs per lab. Lab staff have stopped using the app. From the developer's perspective: every fix has to be made by hand on several branches, nothing verifies that a lab still honours what the app expects, and the drift keeps getting worse.

## Solution

Every live lab honours the same mobile contract, and the app adapts to what each lab supports instead of assuming.

- There is exactly one real copy of the server-side mobile module, kept in the mobile app's repository next to the app. A sync step copies it unchanged into each live lab's branch. App changes and the server changes they need land together.
- Each lab's own process (how an SRF is confirmed, how a sample is added) stays in that lab's own code. The mobile module only receives the request, calls the lab's own operation, and answers in a fixed shape.
- Each lab's server answers a new "what do you support" request with its contract version and its list of features. Features are detected from what the lab's code actually provides.
- The app asks that once at login, shows only supported features, and tells the user clearly when the app or the server needs updating instead of failing halfway.
- The duplicate handlers are removed, the missing sample requests are built, and the group-tabs behaviour is available at every lab.
- A contract check confirms, lab by lab, that a server honours the contract.

Live labs: knack17, structwel, nbml, geonyms, genstru, Makeinfra.

## User Stories

1. As a lab technician, I want the app to log me in to my lab's server, so that I can work from my phone.
2. As a lab technician, I want to pick my lab's database at login, so that I connect to the right data.
3. As a lab technician, I want the same app from the Play Store to work at my lab whichever lab I belong to, so that I never need a special build.
4. As a lab technician, I want to see only the menus and screens my lab actually supports, so that I never tap something that fails.
5. As a lab technician, I want a clear "please update the app" message when my app is too old for my lab's server, so that I know what to do instead of seeing errors.
6. As a lab technician, I want a clear "the lab's server needs updating" message when the server is older than the app expects, so that I can tell my administrator.
7. As a lab technician, I want the app to still offer the basic screens when it talks to an older server, so that I'm not locked out while the server is being updated.
8. As a lab technician, I want to browse SRFs, samples and ELNs as cards or a list, so that I can find my work.
9. As a lab technician, I want record lists grouped into status tabs with counts, so that I can see how much work is in each stage at a glance.
10. As a lab technician, I want tapping a status tab to show every record in that stage, not just the ones already loaded, so that nothing is hidden from me.
11. As a lab technician, I want status tabs on samples as well as SRFs and ELNs, so that I can track samples by stage.
12. As a lab technician, I want to search records by a field I choose, so that I can find one quickly.
13. As a lab technician, I want to scroll through long lists that load more as I go, so that the app stays fast.
14. As a lab technician, I want to open a record and see its fields, so that I can review it.
15. As a lab technician, I want to edit a record and save it, so that I can update work from the field.
16. As a lab technician, I want to create a record, so that I can start new work from my phone.
17. As a lab technician, I want fields that depend on other fields to update as I type, as they do on the web, so that I enter consistent data.
18. As a lab technician, I want to search and pick related records (customer, product, material) from a list, so that I don't have to type IDs.
19. As a front-desk user, I want to press the same action buttons the web shows (for example Confirm on an SRF), so that I can move work forward from my phone.
20. As a front-desk user, I want an action button to follow my lab's own process, so that the app never bypasses a step my lab requires.
21. As a front-desk user, I want to add samples to an SRF from my phone, so that I can register material where it is received.
22. As a front-desk user, I want the add-sample screen to offer the products, parameters and choices my lab uses, so that I fill it in correctly.
23. As a front-desk user, I want to edit a sample I added, so that I can correct mistakes before it is confirmed.
24. As a front-desk user at a lab whose process has no add-sample step, I want the add-sample option hidden, so that I'm not offered something my lab doesn't do.
25. As a department head, I want to allot samples to technicians from my phone, so that work gets assigned without a desk.
26. As a lab technician, I want to capture a photo or document and attach it to a record, so that evidence is stored with the test.
27. As a lab technician, I want to open documents already attached to a record, so that I can review them on site.
28. As a lab technician at a lab without document storage set up, I want the attachment options hidden, so that I'm not offered a feature that fails.
29. As a lab manager, I want to view a record's report as a PDF on my phone, so that I can check it before it goes out.
30. As a lab manager, I want to download and share a report from my phone, so that I can send it to a customer quickly.
31. As a lab user, I want to see only the records my access rights allow, as on the web, so that the app respects the same permissions.
32. As a lab user, I want my lab's own differences in process to keep working exactly as they do on the web, so that the app and web never disagree.
33. As a lab user, I want the same button to do the same thing every time, so that I can trust the app.
34. As the developer, I want one real copy of the mobile module, so that a fix is made once and reaches every lab.
35. As the developer, I want an app change and the server change it depends on to land in one commit, so that they can't drift apart again.
36. As the developer, I want a sync step that copies the mobile module into every live lab's branch and commits it locally, so that I review and push it myself.
37. As the developer, I want the sync step to refuse to overwrite a lab branch whose copy was edited since the last sync, and show me the difference, so that nobody's change is lost silently.
38. As the developer, I want the sync step to add the mobile module to a live lab that doesn't have it yet (genstru), so that every live lab can use the app.
39. As the developer, I want each mobile request answered by exactly one handler at every lab, so that behaviour doesn't depend on module load order.
40. As the developer, I want lab-specific process to stay in the lab's own code and out of the mobile module, so that the mobile module stays identical everywhere.
41. As the developer, I want a feature to be reported as supported only when the lab's code really provides what it needs, so that I never maintain per-lab feature lists by hand.
42. As the developer, I want a contract check that logs in to a lab and exercises every mobile request, so that I know whether that lab honours the contract.
43. As the developer, I want the contract check to be read-only by default, so that I can safely run it against test databases that share a server with production.
44. As the developer, I want the contract check to report pass or fail per request and per lab, so that I can see exactly what is broken where.
45. As the developer, I want the contract check to run against knack17 on my own machine, so that I can test before anything reaches a lab server.
46. As the developer, I want the contract check to read lab addresses and test logins from my local, uncommitted file, so that passwords never enter the repository.
47. As the developer, I want a short deploy checklist per lab, so that I update each lab's server the same way every time.
48. As the developer, I want the contract version to start at 1 and grow only for breaking changes, so that it's obvious when the app and a server can't work together.
49. As the developer, I want a rule that the contract may gain new requests and fields but never lose or rename existing ones within a version, so that phones already in use keep working after a lab updates.
50. As the developer, I want dead labs left untouched, so that effort goes only where the app is used.

## Implementation Decisions

**Scope boundary (set by the developer).** Only the mobile app and the mobile module (server request handlers) are changed. Nothing else in any lab's Odoo code is touched without asking first. The single exception agreed is deleting the duplicate mobile handler file that lives inside the lab's core module on knack17, structwel and nbml.

**Live labs.** knack17, structwel, nbml, geonyms, genstru, Makeinfra (the `lerm_infra` branch). All run Odoo 17. Dead labs (emtv, experimental, infra_demo, lerm_17, nerlt, smtesting, ssl) and the old `main` branch are out of scope.

**One real copy of the mobile module.**
- The module keeps its existing name, `lerm_mobile`, and its existing location inside each lab branch, so Odoo deploys don't change.
- Its one real copy lives in the mobile app repository. It is never edited inside a lab branch.
- Starting point: the knack17/structwel edition (identical on both, a superset of every other edition's requests), plus the group-tabs behaviour from the infra/geonyms edition.

**Thin handlers.** Each mobile request handler validates input, calls an operation on the lab's own model (for example the SRF's confirm or add-sample operation), and returns a fixed response shape. No lab names, no per-lab conditions inside the mobile module.

**New request: capabilities.**
- Returns the contract version (starting at 1) and a map of feature names to on/off.
- Features include at least: add/edit sample, sample allotment, document upload/download, PDF report render/download, server-side group tabs.
- Each feature is on only when the lab's code provides what it needs (for example, add-sample is on only if the lab's SRF model has an add-sample operation). Detection runs on the server per request.

**Three new requests for the sample wizard.**
- Wizard data: the choices the add/edit-sample screen needs, taken from the lab's own models.
- Add sample: calls the lab's own SRF add-sample operation.
- Update sample: updates an existing sample through the lab's own model.
- Their request and response shapes follow what the app's add/edit-sample screen already sends and expects; the app is the reference.
- At a lab without the underlying operation they report the feature off rather than fail.

**Group tabs.** The records request returns per-group titles, counts and filters computed over the full search, and accepts an optional group filter to load one tab's records from the server. This matches the app change currently uncommitted in the records screen, which also adds status tabs for samples.

**Duplicate handlers removed.** The mobile handler file inside the lab core module is deleted on knack17, structwel and nbml, after confirming every request it answered exists in the shared module (already checked: none are unique to it).

**App behaviour.**
- After login the app requests capabilities once and keeps the answer for the session.
- Screens, menu entries and buttons tied to a feature that is off are hidden.
- Server contract version newer than the app understands: "please update the app". Older: "server needs updating".
- No capabilities request at all (an old server): treated as contract version 0, with only the basic features (login, menus, lists, view, edit, create, action buttons, related-record search, field updates).
- The app never decides behaviour by which lab it is connected to.

**Contract rule.** From contract version 1, requests and response fields may be added but never removed or renamed. A breaking change requires a new contract version, which the app must handle.

**Sync step.**
- Copies the module unchanged into each live lab's branch of `lerm_civil_products` and commits locally on that branch. It never pushes.
- Records what it last synced per branch; refuses and shows the difference if a branch's copy changed since.
- Adds the module to genstru, the one live lab without it.

**Deployment.** Done by the developer, per lab, using a per-lab checklist. Test databases (`test_db_copy`) share a server and code with production; the module upgrade is run only on the test database until that lab passes its contract check.

**Secrets.** Lab addresses and test logins live in an uncommitted local file (already git-ignored). Nothing reads them into committed files.

## Testing Decisions

**What makes a good test here:** it exercises the mobile contract from outside, exactly as the phone does (log in, send a request, check the answer's shape and meaning) and knows nothing about how a handler is written. This is the same boundary where today's bugs live: missing requests, competing handlers, and drift between labs.

**One seam: the mobile contract over HTTP.**
- A contract check logs in to one lab and calls every request in the contract, asserting response shape and key behaviour: capabilities returns contract version 1 and a feature map; records returns groups; a group filter narrows results; record read returns the requested fields; feature-gated requests behave consistently with the feature map.
- Read-only by default: only requests that don't change data. Requests that create or change data are skipped unless explicitly enabled.
- Targets: knack17 on the developer's machine first, then each live lab's test database, each only after the developer approves that server.
- Output: pass/fail per request, per lab.

**Hand tests, not automated:**
- Add sample and edit sample on knack17 running on the developer's machine, from the phone, on a throwaway SRF that the developer deletes afterwards.
- A quick tour of the app against each lab after its deploy, checking that hidden and visible features match that lab's capabilities.

**Not tested automatically:** the app's own logic for showing and hiding features. It's small and covered by the contract check plus hand tests. No app unit-test runner is added.

**Prior art:** none. The repository has no tests; the contract check is the first.

## Out of Scope

- Merging the lab branches into one Odoo codebase or moving lab differences into settings (a possible later project; this work does not block it).
- Any change to a lab's core module, reports, models, views or other modules beyond deleting the duplicate mobile handler file.
- Dead labs and the old `main` branch.
- Moving the mobile module to its own repository or a git submodule.
- Pushing to GitHub or deploying to any lab server: the developer does both.
- Write-request testing on any database other than knack17 on the developer's machine.
- Play Store release mechanics.

## Further Notes

- Since nobody uses the app today, contract version 1 is a clean start; no compatibility with earlier editions is needed beyond the old-server fallback.
- The same test login appears in every lab's entry; worth confirming it can't reach the production databases.
- Order of work agreed: shared module (with capabilities, group tabs and the three sample requests) → app reads capabilities → remove duplicate handlers → sync to the live labs → contract check on knack17 then each lab → per-lab deploy checklist.
