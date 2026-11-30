#!/usr/bin/env python3
"""Import community reviews (from the published atlas's database) into reviews/<id>.json.

  python3 tools/reviews.py import <dump.json>     # dump = the `reviews` and `moderation` collections
  python3 tools/reviews.py flags                  # open community flags, to hand to a fixer agent

dump.json: {"reviews": [{"id": <uid>, "data": {...}}, ...], "moderation": [{"id": <key>, "data": {...}}, ...]}
Rule (same as the site): a claim reaches level 5 with >= 2 validations including >= 1 by a resident or
physician, and no open flag. Reviewer ids are opaque; no names are stored.
"""
import datetime
import json
import os
import sys
from collections import defaultdict

from ltt_common import ROOT

PRO = {"resident", "physician"}


def load_dump(p):
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    rows = lambda k: [(r.get("id"), r.get("data") or {}) for r in d.get(k, [])]
    return rows("reviews"), dict(rows("moderation"))


def aggregate(reviews, moderation):
    agg = defaultdict(lambda: {"ok": 0, "ok_pro": 0, "flags": [], "path": None})
    for uid, doc in reviews:
        role = doc.get("role")
        for key, it in (doc.get("items") or {}).items():
            a = agg[key]
            a["path"] = it.get("p") or a["path"]
            if it.get("v") == "ok":
                a["ok"] += 1
                a["ok_pro"] += role in PRO
            elif it.get("v") == "flag":
                m = moderation.get(key) or {}
                if m.get("status") == "resolved" and (m.get("t") or "") >= (it.get("t") or ""):
                    continue
                a["flags"].append({"reason": it.get("r"), "comment": it.get("c", ""), "role": role, "at": it.get("t"),
                                   "lang": it.get("lang")})
    return agg


def cmd_import(path):
    reviews, moderation = load_dump(path)
    agg = aggregate(reviews, moderation)
    per = defaultdict(dict)
    for key, a in agg.items():
        did, h = key.split("~", 1)
        verdict = "approved" if a["ok"] >= 2 and a["ok_pro"] >= 1 and not a["flags"] else ("flagged" if a["flags"] else "in_review")
        per[did][h] = dict(a, verdict=verdict)
    os.makedirs(os.path.join(ROOT, "reviews"), exist_ok=True)
    now = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    for did, claims in per.items():
        with open(os.path.join(ROOT, "reviews", did + ".json"), "w", encoding="utf-8") as f:
            json.dump({"id": did, "imported_at": now, "reviewers": len(reviews), "claims": claims}, f, ensure_ascii=False, indent=1)
        n = lambda v: sum(1 for c in claims.values() if c["verdict"] == v)
        print("%s: %d approved, %d flagged, %d in review" % (did, n("approved"), n("flagged"), n("in_review")))


def cmd_flags():
    out = []
    d = os.path.join(ROOT, "reviews")
    for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        with open(os.path.join(d, fn), encoding="utf-8") as f:
            r = json.load(f)
        for h, c in r["claims"].items():
            if c["flags"]:
                out.append({"dossier": r["id"], "hash": h, "path": c["path"], "flags": c["flags"]})
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "import":
        cmd_import(sys.argv[2])
    elif len(sys.argv) >= 2 and sys.argv[1] == "flags":
        cmd_flags()
    else:
        print(__doc__)
        sys.exit(2)
