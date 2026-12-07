# 04: Add and edit samples from the phone

Spec: `../spec.md`.

**What to build:** The app's add/edit-sample screen works. The three requests it already calls (wizard data, add sample, update sample) are built in the shared module. They call the lab's own operations (for example the SRF's add-sample operation) and contain no lab-specific process. Their request and response shapes follow what the app's add/edit-sample screen already sends and expects. The add/edit-sample feature is on only at labs whose code provides the operation; elsewhere the app hides the screen.

**Blocked by:** 02

**Status:** ready-for-human

- [x] Wizard data returns the products, parameters and choices the screen needs, from the lab's own models
- [x] Adding a sample from the phone on knack17 localhost creates it through the lab's own add-sample operation, as the web does
- [x] Editing that sample from the phone updates it through the lab's own model
- [x] Errors from the lab's operation (e.g. a validation message) are shown to the user, not swallowed
- [x] The add/edit-sample feature is reported off, and the screen hidden, where the lab's operation is missing
- [x] The contract check reads wizard data; add and update run only when write requests are explicitly enabled
- [ ] Hand test done by the developer on a throwaway SRF on knack17 localhost, then deleted

Agent work merged on branch `one-mobile-contract`; the remaining unticked boxes are phone hand tests for the developer.
