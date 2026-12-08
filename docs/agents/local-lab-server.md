# Local lab server (knack17 on this machine)

The test bed for `server/lerm_mobile` before anything reaches a live lab.

## Where things are

- **Lab repo**: `/home/usman/Dev/odoo/demo17/demo17-practice-addon17`, a git repo whose top-level folders are Odoo modules (the spec calls it `lerm_civil_products`). Branch `knack17_lerm` is checked out there; `lerm_structwel` is checked out at `/home/usman/Dev/odoo/structwel/addons`.
- **Server**: docker container `demo17-web-1` at `http://localhost:8080` (from the phone emulator: `10.0.2.2:8080`), mounting the lab repo at `/mnt/extra-addons`. Database container `demo17-db-1`.
- **Database**: `knack1` is the test database. `knack` is a second, smaller copy; leave it alone.
- **Login**: the entry whose url is `localhost:8080` in the git-ignored `database_copy_info` at the repo root. Read it with `contract_check.parse_labs`; never print it.
- `structwel-web-1` on port 8081 runs structwel without `lerm_mobile` installed, so every `/mobile/*` request there is a 404. It is not an "old server".

## Deploying the module

No auto-reload. Copy, then restart; upgrade too when `__manifest__.py` or data files changed:

```sh
cp -p server/lerm_mobile/{__init__,__manifest__}.py <lab repo>/lerm_mobile/
cp -p server/lerm_mobile/controllers/*.py <lab repo>/lerm_mobile/controllers/
docker exec demo17-web-1 odoo -d knack1 -u lerm_mobile --stop-after-init --no-http \
    --db_host db --db_port 5432 --db_user odoo --db_password odoo     # only on manifest/data changes
docker restart demo17-web-1                                            # answers again within ~5 s
```

- `--no-http` is required: without it the upgrade clashes with the running server's port.
- The upgrade log's `Some modules are not loaded ... ['Cover_Block']` error predates this work.
- The lab working tree's `lerm_mobile/` then differs from the branch. `server/sync_lerm_mobile.py` refuses a branch with uncommitted changes there; before a real sync run `git checkout -- lerm_mobile && git clean -fd lerm_mobile` in the lab repo.
- Several agents share this one server: wrap copy → restart → check in `flock <scratch>/knack17.lock`.

## Data on `knack1`

Look records up read-only with `server/lab.py`, which signs in for you and sends only reading requests (`--lab <Name>` for another lab):

```sh
python3 server/lab.py read lerm.eln 1622 [--fields state,start_date]
python3 server/lab.py find lerm.eln --domain '[["state","=","1-draft"]]' [--limit 20]   # list-view fields only
```

Treat `knack1` as real data. Every record you create is a **throwaway**, made and deleted only through `server/throwaway.py`:

```sh
python3 server/throwaway.py create-srf [--from SRF_ID]   # draft SRF marked THROWAWAY
python3 server/throwaway.py delete-srf SRF_ID            # refuses anything not marked THROWAWAY
```

Both take a `pg_dump` into `~/lerm-db-snapshots` first (so does `contract_check.py --allow-writes`); restore with
`docker exec -i demo17-db-1 pg_restore -U odoo -d knack1 --clean < ~/lerm-db-snapshots/<dump>`.

## Gotchas

- `/mobile/*` requests without a signed-in session return 404 whenever the server has more than one database. A bare `curl` proves nothing; sign in first (`contract_check.MobileClient`).
- `/mobile/records` filters only by `action_domain` / `group_domain`, and lists linked records by display name, not id. It names any parameter it ignored in `ignored_params`; `MobileClient.call` fails on it.
- From a worktree, git commands against the lab repo must be single plain commands (`git -C <lab repo> status`); the worktree guard refuses compound shell lines that mention git.
