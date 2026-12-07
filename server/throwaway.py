#!/usr/bin/env python3
"""Throwaway SRFs for testing on a lab on this machine, and the only sanctioned way to delete them.

    python3 server/throwaway.py create-srf [--from SRF_ID]   # copy the parties of an existing SRF
    python3 server/throwaway.py delete-srf SRF_ID            # the SRF, its samples, registers and ranges

Both snapshot the database first (pg_dump into ~/lerm-db-snapshots) and work only against
the lab on localhost. delete-srf refuses an SRF whose client reference doesn't start with
THROWAWAY, and stops before deleting anything if a lookup returns a row of another record.
"""

import argparse
import datetime
import json
import os
import subprocess
import sys

SRF_MODEL = "lerm.civil.srf"
SAMPLE_MODEL = "lerm.srf.sample"
REGISTER_MODEL = "lerm.sample.register"
RANGE_MODEL = "sample.range.line"
THROWAWAY_MARK = "THROWAWAY - safe to delete"
SNAPSHOT_DIR = os.path.expanduser("~/lerm-db-snapshots")


class NotThrowaway(Exception):
    pass


class UnsafeDelete(Exception):
    pass


class NoSnapshot(Exception):
    pass


def _id(value):
    if isinstance(value, (list, tuple)):
        return value[0] if value else None
    if isinstance(value, dict):
        return value.get("id")
    return value


def _ids(values):
    return [_id(v) for v in values or []]


def _ok(result, what):
    if not (isinstance(result, dict) and result.get("success")):
        raise UnsafeDelete("%s failed: %r" % (what, result))
    return result


# --------------------------------------------------------------------------
# Create / delete
# --------------------------------------------------------------------------

def create_throwaway_srf(client, template_srf_id, mark=THROWAWAY_MARK):
    """A draft SRF with the parties of an existing one and `mark` as its client reference."""
    template = _ok(client.call("/mobile/record_read", {"model": SRF_MODEL, "id": template_srf_id}),
                   "reading SRF #%s" % template_srf_id)["data"]
    values = {f: _id(template.get(f)) for f in
              ("customer", "billing_customer", "contact_person", "name_work", "contractor") if template.get(f)}
    values["client_refrence"] = mark
    return _ok(client.call("/mobile/record_create", {"model": SRF_MODEL, "values": values}),
               "creating the SRF")["id"]


def _registers_of(client, sample_id):
    found = client.call("/mobile/records", {"model": REGISTER_MODEL, "limit": 50, "offset": 0,
                                            "search": "", "search_field": "", "group_by": "",
                                            "action_domain": [["sample", "=", sample_id]]})
    rows = _ok(found, "looking up registers of sample #%s" % sample_id).get("records") or []
    # The list shows linked records by name only, so read each row to confirm whose it is.
    strays = [r["id"] for r in rows
              if _id(_ok(client.call("/mobile/record_read", {"model": REGISTER_MODEL, "id": r["id"]}),
                         "reading register #%s" % r["id"])["data"].get("sample")) != sample_id]
    if strays:
        raise UnsafeDelete("register lookup for sample #%s returned rows of other samples (%s); "
                           "nothing was deleted" % (sample_id, ", ".join(map(str, strays))))
    return [r["id"] for r in rows]


def delete_throwaway_srf(client, srf_id):
    """Delete a THROWAWAY SRF and everything under it. Every lookup is made and checked
    before the first delete. Returns the records that could not be deleted."""
    srf = _ok(client.call("/mobile/record_read", {"model": SRF_MODEL, "id": srf_id}),
              "reading SRF #%s" % srf_id)["data"]
    if not str(srf.get("client_refrence") or "").startswith("THROWAWAY"):
        raise NotThrowaway("SRF #%s is not a throwaway (client reference %r); nothing was deleted"
                           % (srf_id, srf.get("client_refrence")))
    sample_ids = _ids(srf.get("samples"))
    registers, ranges = [], []
    for sid in sample_ids:
        registers += _registers_of(client, sid)
        sample = _ok(client.call("/mobile/record_read", {"model": SAMPLE_MODEL, "id": sid}),
                     "reading sample #%s" % sid)["data"]
        if _id(sample.get("sample_range_id")):
            ranges.append(_id(sample["sample_range_id"]))

    left = []
    for model, ids in ((REGISTER_MODEL, registers), (SAMPLE_MODEL, sample_ids),
                       (RANGE_MODEL, sorted(set(ranges))), (SRF_MODEL, [srf_id])):
        for rec_id in ids:
            try:
                result = client.call("/mobile/call_button", {"model": model, "id": rec_id, "method": "unlink"})
            except Exception:
                result = None
            if not (isinstance(result, dict) and result.get("success")):
                left.append("%s #%s" % (model, rec_id))
    return left


# --------------------------------------------------------------------------
# Snapshot
# --------------------------------------------------------------------------

def _run(cmd, binary=False):
    return subprocess.run(cmd, check=True, capture_output=True, text=not binary).stdout


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def _db_container(lab, run):
    """The database container of the docker compose project whose web container serves the lab's port."""
    port = lab["url"].rstrip("/").rsplit(":", 1)[-1]
    containers = [json.loads(line) for line in run(["docker", "ps", "--format", "{{json .}}"]).splitlines()
                  if line.strip()]

    def labels(c):
        return dict(kv.split("=", 1) for kv in (c.get("Labels") or "").split(",") if "=" in kv)

    web = [c for c in containers if ":%s->" % port in (c.get("Ports") or "")]
    if not web:
        return None
    project = labels(web[0]).get("com.docker.compose.project")
    for c in containers:
        found = labels(c)
        if found.get("com.docker.compose.project") == project and \
                found.get("com.docker.compose.service") in ("db", "postgres", "database"):
            return c["Names"]
    return None


def snapshot_db(lab, directory=SNAPSHOT_DIR, run=None, write=_write, stamp=None):
    """pg_dump the lab's database into `directory` (the newest 10 are kept); returns the dump's path. Restore with
    docker exec -i <db container> pg_restore -U odoo -d <db> --clean < <dump>."""
    run = run or _run
    container = _db_container(lab, run)
    if not container:
        raise NoSnapshot("no database container found for %s; refusing to change data without a snapshot"
                         % lab["url"])
    stamp = stamp or datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(directory, "%s-%s.dump" % (lab["db"], stamp))
    data = run(["docker", "exec", container, "pg_dump", "-U", "odoo", "-Fc", lab["db"]], binary=True)
    write(path, data)
    _keep_newest(directory, lab["db"])
    return path


def _keep_newest(directory, db, keep=10):
    try:
        dumps = sorted(f for f in os.listdir(directory) if f.startswith(db + "-") and f.endswith(".dump"))
    except OSError:
        return
    for old in dumps[:-keep]:
        os.remove(os.path.join(directory, old))


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv=None):
    import contract_check as cc
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--logins", help="path to the logins file")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-srf", help="create a throwaway draft SRF")
    create.add_argument("--from", dest="template", type=int,
                        help="SRF whose parties to copy (default: the newest SRF)")
    delete = sub.add_parser("delete-srf", help="delete a throwaway SRF and everything under it")
    delete.add_argument("srf_id", type=int)
    args = parser.parse_args(argv)

    path = args.logins or cc.find_logins_file()
    if not path or not os.path.isfile(path):
        raise SystemExit("Logins file %s not found; pass --logins." % cc.LOGINS_FILENAME)
    with open(path) as f:
        lab = cc.choose_lab(cc.parse_labs(f.read()))
    if not cc.is_local(lab["url"]):
        raise SystemExit("throwaway records are only made on a lab on this machine.")

    print("snapshot: %s" % snapshot_db(lab))
    client = cc.MobileClient(lab["url"])
    client.authenticate(lab["db"], lab["login"], lab["password"])
    if args.command == "create-srf":
        template = args.template
        if not template:
            newest = client.call("/mobile/records", {"model": SRF_MODEL, "limit": 1, "offset": 0,
                                                     "search": "", "search_field": "", "group_by": ""})
            template = newest["records"][0]["id"]
        print("created throwaway SRF #%s" % create_throwaway_srf(client, template))
        return 0
    try:
        left = delete_throwaway_srf(client, args.srf_id)
    except (NotThrowaway, UnsafeDelete) as e:
        raise SystemExit("refused: %s" % e)
    if left:
        print("could not delete: %s" % ", ".join(left))
        return 1
    print("deleted throwaway SRF #%s and its samples, registers and ranges" % args.srf_id)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    sys.exit(main())
