# 02: Server tells the app what it supports

Spec: `../spec.md`. Glossary: Contract version, Feature.

**What to build:** Each lab's server answers a new capabilities request with contract version 1 and a map of features (at least: add/edit sample, sample allotment, document upload/download, PDF report, group tabs). Each feature is on only when the lab's own code provides what it needs; nothing is listed by hand and the mobile module holds no lab names. The app asks once after login and keeps the answer for the session. It hides menu entries, screens and buttons for features that are off. A server newer than the app shows "please update the app"; an older one shows "server needs updating". A server with no capabilities request at all is treated as contract version 0 and gets only the basic features (login, menus, lists, view, edit, create, action buttons, related-record search, field updates).

**Blocked by:** 01

**Status:** ready-for-human

- [x] Capabilities returns contract version 1 and the feature map on knack17 localhost
- [x] A feature whose underlying lab operation is missing is reported off (verified by the contract check or a demonstrated case)
- [ ] The app hides every screen, menu entry and button tied to a feature that is off
- [ ] The app shows the "please update the app" / "server needs updating" messages on a version mismatch instead of failing
- [ ] Against a server without capabilities, the app shows only the basic features and does not error
- [x] The app never branches on which lab it is connected to
- [x] The contract check covers the capabilities request

Notes (ticket 02 work):
- Server: `/mobile/capabilities` (`server/lerm_mobile/controllers/capabilities.py`), detection in `controllers/features.py` (`detect_features`). On knack17 today: documents, group_tabs, pdf_report, sample_allotment on; add_edit_sample off, because the three sample requests don't exist yet (ticket 04 turns it on by adding them). The "lab operation missing" case is shown offline in `server/test_features.py`.
- App: `lib/server-contract.ts` (renamed from `lib/capabilities.ts`; fetched after sign-in and on start-up with a stored session; mismatch banner on the home screen). The unticked app boxes are implemented and type-check but have not been hand-tested on a phone. Record-list server-side status tabs (ticket 03) are used only when `group_tabs` is on; otherwise the tabs come from the loaded records.

Agent work merged on branch `one-mobile-contract`; the remaining unticked boxes are phone hand tests for the developer.
