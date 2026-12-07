# Server side of LERM Mobile

- `lerm_mobile/` is the one real copy of the Odoo mobile module. Edit it here, never inside a lab branch; it is copied unchanged into each live lab's branch of the lab repo.
- `contract_check.py` checks that a lab's server honours the mobile contract, talking HTTP exactly as the phone does.

## Contract check

Standard library only (Python 3.8+). Lab addresses and logins come from the git-ignored `database_copy_info` at the repo root (found by walking up from this folder, or pass `--logins PATH`). Passwords and logins are never printed.

```sh
python3 server/contract_check.py                    # knack17 on this machine (the lab whose url is localhost)
python3 server/contract_check.py --lab Structwel    # a remote lab: only when named explicitly
python3 server/contract_check.py --allow-writes     # also run checks that create or change data (localhost labs only)
python3 -m unittest server/test_contract_check.py   # offline tests of the check's own safety rules
python3 -m unittest server/test_features.py         # offline tests of feature detection (fake registry)
```

## Capabilities

`/mobile/capabilities` answers `{success, contract_version, features}`. The feature map is computed per request by `detect_features` in `lerm_mobile/controllers/features.py` (pure Python, no Odoo import): a feature is on only when the server answers the mobile requests it needs, the lab's models and operations it calls exist in the registry, its libraries import, and (for documents / PDF) it is set up. To add a feature, add one entry to `FEATURES` there, to `FEATURE_REQUESTS` in `contract_check.py`, and to `Feature` in the app's `lib/capabilities.ts`. Bump `CONTRACT_VERSION` (both sides) only for a breaking change.

Output is one `PASS` / `FAIL` / `SKIP` line per request, then a summary; the exit code is 1 if anything failed. Checks that change data are skipped unless `--allow-writes` is given, and `--allow-writes` is refused for any lab not on this machine.

### Adding a check

Add a function decorated with `@check("name")` in `contract_check.py`. Checks run in the order they are defined and share a `ctx` dict (`client`, `lab`, and whatever earlier checks stored, such as `uid`, `apps`, `menu`, `model`, `records`). Use `need(ctx, "key")` to skip when an earlier check didn't provide something, `expect(cond, msg)` to fail, and `ctx["client"].call("/mobile/...", params)` to send a request. Mark checks that create or change data with `@check("name", writes=True)`.

## Running knack17 locally with this module

The lab repo is mounted into the `demo17-web-1` container. After changing the module, copy it into the lab working tree (`lerm_mobile/`), then:

```sh
docker exec demo17-web-1 odoo -d knack1 -u lerm_mobile --stop-after-init --no-http \
  --db_host db --db_port 5432 --db_user odoo --db_password odoo   # after manifest/data changes
docker restart demo17-web-1                                      # after any Python change
python3 server/contract_check.py
```
