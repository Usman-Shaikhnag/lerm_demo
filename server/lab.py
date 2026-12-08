#!/usr/bin/env python3
"""Read-only look at a lab's records, signed in as the lab's login from the logins file.

    python3 server/lab.py read lerm.eln 1622 [--fields state,start_date]
    python3 server/lab.py find lerm.eln --domain '[["state","=","1-draft"]]' [--fields ...] [--limit 20]
    add --lab <Name> for a lab other than the one on this machine

Only reading requests are sent; anything else is refused before it leaves this machine.
The password is never printed.
"""

import argparse
import json
import os
import sys

READ_ONLY_REQUESTS = {"/mobile/record_read", "/mobile/records"}


class NotReadOnly(Exception):
    pass


class ReadOnlyClient:
    """Passes on only requests that read; refuses the rest without sending them."""

    def __init__(self, client):
        self._client = client

    def call(self, route, params=None):
        if route not in READ_ONLY_REQUESTS:
            raise NotReadOnly("%s could change data; lab.py only reads" % route)
        return self._client.call(route, params)


def _ok(result, what):
    if not (isinstance(result, dict) and result.get("success")):
        raise SystemExit("%s failed: %s" % (what, (result or {}).get("error") if isinstance(result, dict) else result))
    return result


def _only(record, fields):
    return {k: v for k, v in record.items() if k == "id" or k in fields} if fields else record


def read(client, model, record_id, fields=None):
    data = _ok(client.call("/mobile/record_read", {"model": model, "id": record_id}),
               "reading %s #%s" % (model, record_id))["data"]
    return _only(data, fields)


def find(client, model, domain, limit=20, fields=None):
    """Records matching `domain`, filtered by the server (`action_domain` is what /mobile/records honours)."""
    result = _ok(client.call("/mobile/records", {"model": model, "limit": limit, "offset": 0, "search": "",
                                                  "search_field": "", "group_by": "", "action_domain": domain}),
                 "listing %s" % model)
    return [_only(r, fields) for r in result.get("records") or []]


def main(argv=None):
    import contract_check as cc
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lab", help="lab name from the logins file (default: the one on this machine)")
    parser.add_argument("--logins", help="path to the logins file")
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("read", help="one record")
    r.add_argument("model")
    r.add_argument("id", type=int)
    f = sub.add_parser("find", help="records matching a domain")
    f.add_argument("model")
    f.add_argument("--domain", default="[]", help='JSON domain, e.g. \'[["state","=","1-draft"]]\'')
    f.add_argument("--limit", type=int, default=20)
    for p in (r, f):
        p.add_argument("--fields", help="comma-separated fields to show (default: all)")
    args = parser.parse_args(argv)

    path = args.logins or cc.find_logins_file()
    if not path or not os.path.isfile(path):
        raise SystemExit("Logins file %s not found; pass --logins." % cc.LOGINS_FILENAME)
    with open(path) as fh:
        lab = cc.choose_lab(cc.parse_labs(fh.read()), args.lab)
    mobile = cc.MobileClient(lab["url"])
    mobile.authenticate(lab["db"], lab["login"], lab["password"])
    client = ReadOnlyClient(mobile)
    fields = [x.strip() for x in args.fields.split(",")] if args.fields else None
    if args.command == "read":
        out = read(client, args.model, args.id, fields)
    else:
        out = find(client, args.model, json.loads(args.domain), args.limit, fields)
    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    sys.exit(main())
