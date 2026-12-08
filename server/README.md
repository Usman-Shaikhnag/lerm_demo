# Server side of LERM Mobile

- `lerm_mobile/` is the one real copy of the Odoo mobile module. Edit it here, never inside a lab branch; it is copied unchanged into each live lab's branch of the lab repo.
- `sync_lerm_mobile.py` copies `lerm_mobile/` into every live lab branch of the lab repo and commits it there locally.
- `contract_check.py` checks that a lab's server honours the mobile contract, talking HTTP exactly as the phone does.
- `throwaway.py` creates and deletes throwaway SRFs on the local lab, with a database snapshot first.

## Contract check

Standard library only (Python 3.8+). Lab addresses and logins come from the git-ignored `database_copy_info` at the repo root (found by walking up from this folder, or pass `--logins PATH`). Passwords and logins are never printed.

```sh
python3 server/contract_check.py                    # knack17 on this machine (the lab whose url is localhost)
python3 server/contract_check.py --lab Structwel    # a remote lab: only when named explicitly
python3 server/contract_check.py --allow-writes     # also run checks that create or change data (localhost labs only)
npm run test:server                                  # every offline test in server/ (also part of npm run check)
```

## Feature map

`/mobile/capabilities` (the request's name in the contract) answers `{success, contract_version, features}`. The feature map is computed per request by `detect_features` in `lerm_mobile/controllers/features.py` (pure Python, no Odoo import): a feature is on only when the server answers the mobile requests it needs, the lab's models and operations it calls exist in the registry, its libraries import, and (for documents / PDF) it is set up. To add a feature, add one entry to `FEATURES` there, to `FEATURE_REQUESTS` in `contract_check.py`, and to `Feature` in the app's `lib/server-contract.ts`. Request handlers that call the lab check the same entry with `lab_provides(env, feature)`, so a handler and the feature map can't disagree. Bump `CONTRACT_VERSION` (both sides) only for a breaking change.

## Add and edit samples

`/mobile/sample_wizard_data`, `/mobile/add_sample`, `/mobile/update_sample` live in `lerm_mobile/controllers/sample_wizard.py` (request mapping in `sample_form.py`, pure Python). They open the lab's own wizard the way the web's buttons do (`lerm.civil.srf.open_new_sample_add_wizard()` / `lerm.srf.sample.edit_sample()`, with the SRF or sample as `active_id`), whether that returns a pre-filled wizard (`res_id`) or defaults in its context. The app's values are set field by field in web order (discipline, group, material, ...), running the lab's own `onchange()` after each, then the lab's button (`add_sample()` / `edit_current_sample()`) is pressed inside a savepoint. Choices offered are the wizard view's own field domains evaluated on the form, so lab filtering (department scope, parameter tables) applies. The wizard data also lists `required_fields`: fields the lab's wizard requires (model `required` or view `required="1"`) that the screen doesn't collect, e.g. a report due date; the app shows them and sends `extra_values`. Lab errors (`UserError`, `ValidationError`, ...) come back as `{success: false, error}`. The lab's add button returns nothing identifying the new samples, so `add_sample` reports those newer than before the press, on this SRF, created by this user in this transaction (`added_samples_domain`). Why this is a full form driver rather than a thin route: `docs/adr/0002-add-edit-sample-drives-the-labs-own-wizard.md`.

The contract check reads wizard data for an existing sample's SRF (read-only). With `--allow-writes` it creates a throwaway SRF (marked `THROWAWAY mobile contract check`) and updates it (`record_create`, `record_update`), checks a sample without parameters is refused, adds and edits a sample, then deletes it all with `throwaway.delete_throwaway_srf` (registers, samples, range lines, then the SRF; every lookup checked before the first delete); anything it couldn't delete is printed. `--allow-writes` takes a `pg_dump` snapshot first and refuses to run without one.

Output is one `PASS` / `FAIL` / `SKIP` line per check, then one per contract request (`CONTRACT_REQUESTS`): the outcome of the checks that sent it, `SKIP` with the reason for requests not exercised on purpose (`NOT_EXERCISED`: allotment, PDF rendering, FTP), and `FAIL` for a read-only request no check sent. The exit code is 1 if anything failed. Read-only by default: requests that can change data (`WRITE_REQUESTS`) are never sent, not even with empty params, unless `--allow-writes` is given, and `--allow-writes` is refused for any lab not on this machine. Read-only checks also cover `name_search`, `model_fields` and `onchange` (without `methods_to_call`, so nothing is saved).

### Adding a check

Add a function decorated with `@check("name")` in `contract_check.py`. Checks run in the order they are defined and share a `ctx` dict (`client`, `lab`, and whatever earlier checks stored, such as `uid`, `apps`, `menu`, `model`, `records`). Use `need(ctx, "key")` to skip when an earlier check didn't provide something, `expect(cond, msg)` to fail, and `ctx["client"].call("/mobile/...", params)` to send a request. Mark checks that create or change data with `@check("name", writes=True)`.

## Running knack17 locally with this module

Deploying, the test database, and creating or deleting records there: `docs/agents/local-lab-server.md`.

## Syncing the module into the lab branches

Standard library only. Copies `server/lerm_mobile/` (as committed at the app repo's `HEAD`) unchanged into `lerm_mobile/` on each live lab branch of the lab repo: `knack17_lerm`, `lerm_structwel`, `lerm_nbml`, `lerm_geonyms`, `lerm_genstru`, `lerm_infra`. It fetches `origin` first and builds on what others pushed there. Each branch that changes gets one commit, then every branch is checked against `origin`. It pushes only with `--push`, and only when every branch checks out.

```sh
python3 server/sync_lerm_mobile.py --lab-repo ~/Dev/odoo/demo17/demo17-practice-addon17 --dry-run   # report only
python3 server/sync_lerm_mobile.py --lab-repo ~/Dev/odoo/demo17/demo17-practice-addon17             # all live labs
python3 server/sync_lerm_mobile.py --lab-repo ... --branch lerm_nbml                             # just one (repeatable)
python3 server/sync_lerm_mobile.py --lab-repo ... --overwrite lerm_nbml                          # approve replacing a differing copy
python3 server/sync_lerm_mobile.py --lab-repo ... --push                                         # sync, check, then push
```

What it does per branch, and what it refuses:

- **Catching up with `origin` first.** A branch behind `origin/<branch>` is fast-forwarded to it (with its checked-out tree, if any). Earlier sync commits not yet on `origin` are dropped and redone on top, so a push that lost a race just needs a re-run. Any other commit of yours not on `origin` refuses the branch: rebase it onto `origin/<branch>` yourself, then re-run.
- **The check against `origin`**, printed for every branch after syncing: how many commits it is ahead, that every commit on `origin` is still in it, that `lerm_mobile` is identical to the shared module, and any file it would delete or change outside `lerm_mobile/` when pushed. A branch missing `origin`'s commits or holding a different module is a `PROBLEM`, and the exit code is 1.
- **`--push`** pushes, plainly and never forced, the branches that are ahead of `origin`. A failed or refused branch, or any `PROBLEM`, means nothing is pushed.
- **Only `lerm_mobile/` changes.** The commit is built with git plumbing (`mktree` + `commit-tree` + `update-ref`), replacing just the top-level `lerm_mobile` entry of the branch's tree. Junk in the old copy (`__pycache__`, `.pyc`, `.DS_Store`) is dropped; a copy holding only junk (genstru) counts as no module, so the module is simply added.
- **Up to date → no commit.** If the branch's `lerm_mobile` already equals the shared module, nothing happens; running twice makes no new commits.
- **Branch only on the remote** (`origin/lerm_geonyms` etc.): a local branch tracking it is created first (`--remote` picks another remote). The commit goes on the local branch only.
- **Checked-out branches.** If the branch is checked out in a working tree (`knack17_lerm` in the lab repo itself, `lerm_structwel` in its worktree), that tree's `lerm_mobile/` is updated along with the branch (`git read-tree -m -u old new`, the same fast-forward a branch switch does); other files, staged work and untracked files there are left alone. If that tree has uncommitted changes under `lerm_mobile/` (untracked `__pycache__` aside), the branch is refused with the list of files.
- **Last synced.** Each sync commit carries trailers `Lerm-Mobile-Tree: <tree hash of the synced copy>` and `Lerm-Mobile-Source: <app commit>`; the latest such commit on the branch is what was last synced. A branch's copy is safe to replace when it matches that, or any committed version of `server/lerm_mobile/` in this repo's history (file modes ignored), or holds no module. Otherwise the branch is **refused**, the difference is printed (edits made on the branch since the last sync, or for a first sync what the sync would change), and the other branches still sync. The exit code is 1 if any branch was refused or skipped.
- **Approving a differing copy (first sync or lab-side edits).** Read the printed diff, move anything worth keeping into `server/lerm_mobile/` here, commit, then re-run with `--overwrite BRANCH` for that branch. On the first real sync this is expected for `lerm_nbml`, `lerm_geonyms` and `lerm_infra`, which carry their own older editions; `knack17_lerm` and `lerm_structwel` already hold the shared module's first version and need no approval (their commit only drops the executable bit the files had there).
- **Uncommitted changes in `server/lerm_mobile/`** stop the whole run: every lab copy must match an app commit.
- Only the six live lab branches can be named; dead labs and `main` are never touched.

`--dry-run` changes no branch or working tree (it may add unreferenced git objects to the lab repo).
