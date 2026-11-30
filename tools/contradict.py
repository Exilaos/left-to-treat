#!/usr/bin/env python3
"""Adversarial review ("contradictor") of a dossier's claims, done by a second, independent agent.

  python3 tools/contradict.py prepare <id> [--batch 25] [--only-pending]   # writes work/contradict/<id>/batch_NN.json
  python3 tools/contradict.py merge <id> --reviewer "<model>"             # reads batch_NN.verdicts.json -> reports/<id>.contradict.json
  python3 tools/contradict.py status <id>
  python3 tools/contradict.py todo <id>                                   # claims the author must fix (JSON)

The reviewer follows protocol/CONTRADICTOR.md. Verdicts are keyed by a hash of the claim (text + sources),
so any later edit of a claim automatically invalidates its verdict and puts it back in the queue.
"""
import argparse
import datetime
import glob
import json
import os
import sys

from deep_checks import claim_hash
from fulltext import fetch_fulltexts, passage
from ltt_common import ROOT, cache_get, norm, quote_in
from verify import collect_claims

VERDICTS = {"SUPPORTED", "PARTIAL", "UNSUPPORTED", "CONTRADICTED"}
ISSUES = {"number", "overstatement", "causal_language", "population", "phase_or_stage", "date_or_status",
          "drug_or_target", "extrapolation", "outdated", "scope", "wrong_source", "other"}


def wd(did):
    return os.path.join(ROOT, "work", "contradict", did)


def report_path(did):
    return os.path.join(ROOT, "reports", did + ".contradict.json")


def load_report(did):
    p = report_path(did)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return {"id": did, "verdicts": {}}


def trial_summary(nct):
    st = cache_get("ctgov", nct)
    if not st:
        return None
    ps = st.get("protocolSection", {})
    g = lambda m, k, dflt="": ps.get(m, {}).get(k, dflt)
    out = {
        "title": g("identificationModule", "officialTitle") or g("identificationModule", "briefTitle"),
        "status": g("statusModule", "overallStatus"), "why_stopped": g("statusModule", "whyStopped"),
        "start": g("statusModule", "startDateStruct", {}).get("date"),
        "primary_completion": g("statusModule", "primaryCompletionDateStruct", {}).get("date"),
        "phases": g("designModule", "phases", []), "enrollment": g("designModule", "enrollmentInfo", {}).get("count"),
        "conditions": g("conditionsModule", "conditions", []),
        "interventions": [i.get("name") for i in g("armsInterventionsModule", "interventions", [])],
        "sponsor": g("sponsorCollaboratorsModule", "leadSponsor", {}).get("name"),
        "primary_outcomes": [o.get("measure") for o in g("outcomesModule", "primaryOutcomes", [])],
        "summary": g("descriptionModule", "briefSummary")[:1500],
        "has_results": bool(st.get("hasResults")),
    }
    return json.dumps(out, ensure_ascii=False)


def prepare(did, batch, only_pending):
    with open(os.path.join(ROOT, "dossiers", did + ".json"), encoding="utf-8") as f:
        d = json.load(f)
    rep = load_report(did)
    claims = []
    collect_claims(d, "$", claims)
    items = []
    for path, c in claims:
        srcs = [s for s in c.get("sources") or [] if s.get("type") in ("pmid", "nct")]
        if not srcs:
            continue
        h = claim_hash(c)
        if only_pending and h in rep["verdicts"]:
            continue
        items.append((path, c, h, srcs))
    # keep claims that share a first source together
    items.sort(key=lambda x: (x[3][0].get("type"), str(x[3][0].get("id"))))
    out = wd(did)
    os.makedirs(out, exist_ok=True)
    for old in glob.glob(os.path.join(out, "batch_*.json")):
        os.remove(old)
    n = 0
    for k in range(0, len(items), batch):
        chunk = items[k:k + batch]
        texts = {}
        rows = []
        fts = fetch_fulltexts(sorted({str(s.get("id")) for _, _, _, srcs in chunk for s in srcs if s["type"] == "pmid"}))
        for path, c, h, srcs in chunk:
            row = {"key": h, "path": path, "claim": c.get("text"), "sources": []}
            for s in srcs:
                sid = str(s.get("id"))
                ref = "%s:%s" % (s["type"], sid)
                row["sources"].append({"ref": ref, "quote": s.get("quote", "")})
                if s["type"] == "pmid":
                    ab = cache_get("pubmed", sid) or {}
                    q = s.get("quote", "")
                    if q and not quote_in(q, ab.get("title", "") + "\n" + ab.get("abstract", "")):
                        # quote taken from the open full text: give the reviewer the surrounding passage
                        row["sources"][-1]["fulltext_passage"] = passage(fts.get(sid), q)
                if ref not in texts:
                    if s["type"] == "pmid":
                        r = cache_get("pubmed", sid) or {}
                        texts[ref] = "TITLE: %s\n%s\n(%s %s; publication types: %s)" % (
                            r.get("title", ""), r.get("abstract", ""), r.get("journal", ""), r.get("year", ""),
                            ", ".join(r.get("pubtypes", [])))
                    else:
                        texts[ref] = trial_summary(sid) or "(trial record not cached)"
            rows.append(row)
        n += 1
        with open(os.path.join(out, "batch_%02d.json" % n), "w", encoding="utf-8") as f:
            json.dump({"dossier": did, "disease": d.get("name"), "batch": n, "claims": rows, "source_texts": texts},
                      f, ensure_ascii=False, indent=1)
    print("%s: %d claims to review in %d batches -> %s" % (did, len(items), n, out))


def merge(did, reviewer):
    rep = load_report(did)
    now = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    problems, added = [], 0
    for bp in sorted(glob.glob(os.path.join(wd(did), "batch_*.json"))):
        if bp.endswith(".verdicts.json"):
            continue
        with open(bp, encoding="utf-8") as f:
            batch = json.load(f)
        vp = bp.replace(".json", ".verdicts.json")
        if not os.path.exists(vp):
            problems.append("missing verdict file for %s" % os.path.basename(bp))
            continue
        with open(vp, encoding="utf-8") as f:
            verdicts = {v.get("key"): v for v in json.load(f)}
        for row in batch["claims"]:
            v = verdicts.get(row["key"])
            if not v:
                problems.append("%s: no verdict for %s" % (os.path.basename(vp), row["key"]))
                continue
            if v.get("verdict") not in VERDICTS:
                problems.append("%s: bad verdict %r" % (row["key"], v.get("verdict")))
                continue
            issues = [i for i in v.get("issues", []) if i in ISSUES]
            rep["verdicts"][row["key"]] = {"verdict": v["verdict"], "issues": issues, "note": v.get("note", ""),
                                           "suggested_fix": v.get("suggested_fix", ""), "path": row["path"],
                                           "claim": row["claim"], "reviewer": reviewer, "reviewed_at": now}
            added += 1
    rep["updated_at"] = now
    os.makedirs(os.path.join(ROOT, "reports"), exist_ok=True)
    with open(report_path(did), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    print("merged %d verdicts into %s" % (added, report_path(did)))
    for p in problems:
        print("  PROBLEM " + p)
    status(did)
    return 1 if problems else 0


def status(did):
    rep = load_report(did)
    counts = {}
    for v in rep["verdicts"].values():
        counts[v["verdict"]] = counts.get(v["verdict"], 0) + 1
    print("%s verdicts: %s" % (did, counts))
    for k, v in rep["verdicts"].items():
        if v["verdict"] in ("UNSUPPORTED", "CONTRADICTED"):
            print("  %s %s %s: %s" % (v["verdict"], k, v["path"], v["note"][:160]))


def todo(did, include_partial=True):
    """Claims the author must fix: current claims whose latest verdict is not SUPPORTED."""
    with open(os.path.join(ROOT, "dossiers", did + ".json"), encoding="utf-8") as f:
        d = json.load(f)
    rep = load_report(did)
    claims = []
    collect_claims(d, "$", claims)
    out = []
    for path, c in claims:
        v = rep["verdicts"].get(claim_hash(c))
        if v and (v["verdict"] in ("UNSUPPORTED", "CONTRADICTED") or (include_partial and v["verdict"] == "PARTIAL")):
            out.append({"path": path, "verdict": v["verdict"], "claim": c.get("text"), "sources": c.get("sources"),
                        "note": v.get("note"), "suggested_fix": v.get("suggested_fix", "")})
    print(json.dumps(out, ensure_ascii=False, indent=1))
    print("# %d claims to fix" % len(out), file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("id")
    p.add_argument("--batch", type=int, default=25)
    p.add_argument("--only-pending", action="store_true")
    m = sub.add_parser("merge")
    m.add_argument("id")
    m.add_argument("--reviewer", required=True)
    sub.add_parser("status").add_argument("id")
    sub.add_parser("todo").add_argument("id")
    a = ap.parse_args()
    if a.cmd == "prepare":
        prepare(a.id, a.batch, a.only_pending)
    elif a.cmd == "merge":
        return merge(a.id, a.reviewer)
    elif a.cmd == "todo":
        todo(a.id)
    else:
        status(a.id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
