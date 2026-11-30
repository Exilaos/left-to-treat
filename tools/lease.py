#!/usr/bin/env python3
"""Which diseases are free to take? Reads the catalog and the open `lease: <id>` issues on GitHub.

  python3 tools/lease.py list              # free / leased / done
  python3 tools/lease.py list --repo owner/name

The repository is read from `git remote get-url origin` unless --repo is given. Public API, no token needed.
To take a disease, open an issue with the "Take a disease" template (title `lease: <disease-id>`).
"""
import argparse
import json
import os
import re
import subprocess
import sys

from ltt_common import ROOT, http_get


def repo_slug():
    try:
        url = subprocess.check_output(["git", "remote", "get-url", "origin"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return None
    m = re.search(r"github\.com[:/]([^/]+/[^/.]+)", url)
    return m.group(1) if m else None


def open_leases(repo):
    leases, page = {}, 1
    while True:
        raw = http_get("https://api.github.com/repos/%s/issues" % repo,
                       {"state": "open", "labels": "lease", "per_page": 100, "page": page})
        items = json.loads(raw or "[]")
        for it in items:
            m = re.match(r"\s*lease:\s*([a-z0-9-]+)", it.get("title", ""), re.I)
            if m:
                who = (it.get("assignee") or it.get("user") or {}).get("login", "?")
                leases[m.group(1).lower()] = {"by": who, "issue": it.get("number"), "updated": it.get("updated_at", "")[:10]}
        if len(items) < 100:
            return leases
        page += 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["list"])
    ap.add_argument("--repo")
    a = ap.parse_args()
    repo = a.repo or repo_slug()
    with open(os.path.join(ROOT, "catalog", "catalog.json"), encoding="utf-8") as f:
        cat = json.load(f)["entries"]
    leases = open_leases(repo) if repo else {}
    if not repo:
        print("(no GitHub remote found: showing the catalog without leases)")
    done = {os.path.splitext(f)[0] for f in os.listdir(os.path.join(ROOT, "dossiers")) if f.endswith(".json")}
    for e in cat:
        i = e["id"]
        if i in leases:
            st = "LEASED by @%s (#%s, updated %s)" % (leases[i]["by"], leases[i]["issue"], leases[i]["updated"])
        elif i in done:
            st = "done (updates welcome: take a lease)"
        else:
            st = "FREE"
        print("%-40s %-10s %s" % (i, e.get("category", ""), st))
    return 0


if __name__ == "__main__":
    sys.exit(main())
