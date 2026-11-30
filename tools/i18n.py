#!/usr/bin/env python3
"""Translations of dossier content (FR, ES, ...). English stays the reference; quotes and sources never change.

  python3 tools/i18n.py extract <id> <lang> [--chunk 60]   # work/i18n/<id>.<lang>/chunk_NN.json (only missing or stale strings)
  python3 tools/i18n.py merge <id> <lang>                  # reads chunk_NN.out.json -> dossiers/i18n/<id>.<lang>.json
  python3 tools/i18n.py status <id> <lang>

Each translated string stores a hash of its English source: when the English text changes, the
translation is marked stale and the site falls back to English until it is re-translated.
merge runs automatic checks: every digit sequence and every gene/variant token (APOE4, SOD1, p-tau217,
NCT ids) must be preserved, and the length must stay plausible.
"""
import argparse
import datetime
import glob
import hashlib
import json
import os
import re
import sys

from ltt_common import ROOT

KEYS = {"text", "summary", "status_line", "description", "approach", "target", "modality", "rationale",
        "latest_result", "intervention", "outcome", "lesson", "phase", "approved_for", "question",
        "why_it_matters", "plain_summary", "finding_trials", "therapeutic_area", "evidence_stage"}
NAME_PARENTS = {"$", "mechanisms", "current_treatments"}
SKIP = {"sources", "clinical_trials", "contributors", "codes", "queries", "candidates", "synonyms"}


def sha(s):
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:10]


def strings(d):
    out = {}

    def walk(n, path, parent):
        if isinstance(n, dict):
            for k, v in n.items():
                if k in SKIP:
                    continue
                p = path + "." + k
                if isinstance(v, str) and v.strip():
                    if k in KEYS or (k == "name" and parent in NAME_PARENTS) or (k == "scope" and parent == "organizations") \
                            or (k == "status" and parent == "approvals"):
                        out[p] = v
                elif k == "known_gaps" and isinstance(v, list):
                    for i, s in enumerate(v):
                        if isinstance(s, str):
                            out["%s[%d]" % (p, i)] = s
                else:
                    walk(v, p, k)
        elif isinstance(n, list):
            for i, v in enumerate(n):
                walk(v, "%s[%d]" % (path, i), parent)
    if d.get("name"):
        out["$.name"] = d["name"]
    walk(d, "$", "$")
    return out


def paths(did, lang):
    return (os.path.join(ROOT, "work", "i18n", "%s.%s" % (did, lang)),
            os.path.join(ROOT, "dossiers", "i18n", "%s.%s.json" % (did, lang)),
            os.path.join(ROOT, "reports", "%s.%s.i18n.json" % (did, lang)))


def load(p, default):
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return default


def dossier(did):
    with open(os.path.join(ROOT, "dossiers", did + ".json"), encoding="utf-8") as f:
        return json.load(f)


def pending(did, lang):
    src = strings(dossier(did))
    tr = load(paths(did, lang)[1], {"strings": {}})["strings"]
    return src, {p: s for p, s in src.items() if p not in tr or tr[p]["src"] != sha(s)}


DIGITS = re.compile(r"\d+(?:[.,    ]\d+)*")
TOKEN = re.compile(r"\b(?:[A-Za-z][A-Za-z\-]*\d[A-Za-z0-9\-]*|NCT\d{8})\b")


def digit_bag(s):
    return sorted(re.sub(r"\D", "", m) for m in DIGITS.findall(s))


def check(en, tr):
    issues = []
    if digit_bag(en) != digit_bag(tr):
        issues.append("numbers differ: EN %s vs %s" % (digit_bag(en), digit_bag(tr)))
    miss = sorted(set(TOKEN.findall(en)) - set(TOKEN.findall(tr)))
    if miss:
        issues.append("tokens missing: " + ", ".join(miss))
    r = len(tr) / max(1, len(en))
    if len(en) > 40 and not 0.6 <= r <= 1.9:
        issues.append("length ratio %.2f" % r)
    return issues


def extract(did, lang, chunk):
    wdir = paths(did, lang)[0]
    os.makedirs(wdir, exist_ok=True)
    for old in glob.glob(os.path.join(wdir, "chunk_*.json")):
        os.remove(old)
    _, todo = pending(did, lang)
    items = list(todo.items())
    n = 0
    for k in range(0, len(items), chunk):
        n += 1
        with open(os.path.join(wdir, "chunk_%02d.json" % n), "w", encoding="utf-8") as f:
            json.dump(dict(items[k:k + chunk]), f, ensure_ascii=False, indent=1)
    print("%s %s: %d strings to translate in %d chunks -> %s" % (did, lang, len(items), n, wdir))


def merge(did, lang):
    wdir, out_p, rep_p = paths(did, lang)
    src = strings(dossier(did))
    tr = load(out_p, {"id": did, "lang": lang, "strings": {}})
    problems = []
    for cp in sorted(glob.glob(os.path.join(wdir, "chunk_*.json"))):
        if cp.endswith(".out.json"):
            continue
        op = cp.replace(".json", ".out.json")
        with open(cp, encoding="utf-8") as f:
            ask = json.load(f)
        if not os.path.exists(op):
            problems.append("missing " + os.path.basename(op))
            continue
        with open(op, encoding="utf-8") as f:
            got = json.load(f)
        for p in ask:
            if p not in got or not str(got[p]).strip():
                problems.append("%s: no translation for %s" % (os.path.basename(op), p))
            elif p in src:
                tr["strings"][p] = {"src": sha(src[p]), "text": got[p]}
    issues, stale, done = {}, 0, 0
    for p, s in src.items():
        e = tr["strings"].get(p)
        if not e:
            continue
        if e["src"] != sha(s):
            stale += 1
            continue
        done += 1
        iss = check(s, e["text"])
        if iss:
            issues[p] = iss
    tr["updated_at"] = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    os.makedirs(os.path.dirname(out_p), exist_ok=True)
    with open(out_p, "w", encoding="utf-8") as f:
        json.dump(tr, f, ensure_ascii=False, indent=1)
    rep = {"id": did, "lang": lang, "checked_at": tr["updated_at"], "strings": len(src), "translated": done,
           "stale": stale, "coverage": round(done / max(1, len(src)), 3), "issues": issues}
    with open(rep_p, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    print("%s %s: %d/%d translated (%.0f%%), %d stale, %d with check issues" % (
        did, lang, done, len(src), rep["coverage"] * 100, stale, len(issues)))
    for p, iss in list(issues.items())[:30]:
        print("  CHECK %s: %s" % (p, "; ".join(iss)))
    for p in problems[:30]:
        print("  PROBLEM " + p)
    return 1 if problems else 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("id")
    e.add_argument("lang")
    e.add_argument("--chunk", type=int, default=60)
    m = sub.add_parser("merge")
    m.add_argument("id")
    m.add_argument("lang")
    s = sub.add_parser("status")
    s.add_argument("id")
    s.add_argument("lang")
    a = ap.parse_args()
    if a.cmd == "extract":
        extract(a.id, a.lang, a.chunk)
    elif a.cmd == "merge":
        return merge(a.id, a.lang)
    else:
        src, todo = pending(a.id, a.lang)
        print("%s %s: %d strings, %d missing or stale" % (a.id, a.lang, len(src), len(todo)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
