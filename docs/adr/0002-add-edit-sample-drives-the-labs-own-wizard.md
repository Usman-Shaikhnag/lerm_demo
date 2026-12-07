# 2. Add/edit sample drives the lab's own wizard

Date: 2026-12-07
Status: Accepted

## Context

ADR-0001 says a `/mobile/*` route is thin: validate input, call one method on the lab's model, return a fixed shape. Adding or editing a sample does not fit that. Every lab adds samples through its own wizard (`create.srf.sample.wizard`, opened by the SRF's "New Sample" button and the sample's "Edit" button), and the lab's rules live in that wizard's onchanges, view domains and required/readonly modifiers, not in one callable method. The wizard's `add_sample` reads its own fields and returns only "close window", so there is no single method the route could call with the phone's input.

## Decision

`server/lerm_mobile/controllers/sample_wizard.py` drives the lab's wizard the way the web form does: it opens the wizard through the lab's own button, sets fields one at a time in the web form's order running the lab's `onchange()` after each, evaluates the lab's view domains and modifiers (with `safe_eval`, as the web client does) to list choices and refuse missing required fields, then presses the lab's own button. The mapping from the phone's screen to wizard fields is pure Python in `sample_form.py` and tested offline.

This is a deliberate exception to "thin routes": the driver is generic web-form behaviour, not lab process. It names no lab and contains no lab rule; each lab's differences keep coming from its own wizard. The feature is on only when the lab provides the wizard and its four operations (one check, `features.lab_provides`, shared by the feature map and the routes).

## Alternatives considered

- **Re-implement add/edit sample in `lerm_mobile`** (create the sample records directly). Thin and simple, but copies each lab's rules into the shared module and drifts from them: the problem ADR-0001 exists to stop.
- **Add a `mobile_add_sample(data)` method to every lab's `lerm_civil`.** Thin on the route side, but means per-lab code changes and review on every live lab branch, and still duplicates the wizard's onchange logic per lab.

## Consequences

- `sample_wizard.py` is about 300 lines of form-driving code and must track Odoo's form behaviour (onchange spec format, view modifier syntax) across Odoo upgrades.
- A lab that changes its wizard (new required field, new onchange) works on the phone without a `lerm_mobile` change; new required fields the screen doesn't collect are sent to the app as `required_fields`.
- The created samples are not returned by the lab's button, so the route finds them by SRF, user, transaction and id (see `added_samples_domain`).
