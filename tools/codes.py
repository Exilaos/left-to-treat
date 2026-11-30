#!/usr/bin/env python3
"""Look up disease codes in Orphanet (ORDO) and MONDO through EBI OLS. Never guess a code: use this.

  python3 tools/codes.py lookup "Angelman syndrome"
  python3 tools/codes.py show 72            # Orphanet code: label + ICD-10/ICD-11/OMIM/MONDO cross-references
"""
import argparse
import sys

from deep_checks import _xrefs, ols_search, ordo_term


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("lookup").add_argument("name")
    sub.add_parser("show").add_argument("orpha")
    a = ap.parse_args()
    if a.cmd == "lookup":
        for ont in ("ordo", "mondo"):
            for r in ols_search(a.name, ont):
                print("%-6s %-16s %s" % (ont, r["id"], r["label"]))
    else:
        t = ordo_term(a.orpha.replace("ORPHA:", ""))
        if not t:
            print("not found")
            return 1
        print("ORPHA:%s %s" % (a.orpha, t.get("label")))
        for x in sorted(_xrefs(t)):
            print("  " + x)
    return 0


if __name__ == "__main__":
    sys.exit(main())
