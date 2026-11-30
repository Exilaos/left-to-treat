#!/usr/bin/env python3
"""Assemble site/data.json from the catalog, dossiers, verifier reports and cached reference metadata.

  python3 tools/build_site.py
"""
import copy
import glob
import json
import os
import re

from ltt_common import ROOT, cache_get
from verify import collect_claims


def walk_sources(node, out):
    if isinstance(node, dict):
        for s in node.get("sources", []) if isinstance(node.get("sources"), list) else []:
            if isinstance(s, dict):
                out.add((s.get("type"), str(s.get("id"))))
        for v in node.values():
            walk_sources(v, out)
    elif isinstance(node, list):
        for v in node:
            walk_sources(v, out)


def get_path(d, path):
    """Resolve a '$.a.b[2].c' path to (parent, key)."""
    toks = re.findall(r"\.([A-Za-z_][A-Za-z0-9_]*)|\[(\d+)\]", path[1:])
    node = d
    for i, (k, idx) in enumerate(toks):
        key = k if k else int(idx)
        if i == len(toks) - 1:
            return node, key
        node = node[key]
    return None, None


def annotate(d, r):
    """Attach trust level, flags and review notes to each claim (keys starting with _)."""
    d = copy.deepcopy(d)
    levels = r.get("claim_levels", {})
    review = {}
    rp = os.path.join(ROOT, "reports", d.get("id", "") + ".contradict.json")
    if os.path.exists(rp):
        with open(rp, encoding="utf-8") as f:
            review = json.load(f).get("verdicts", {})
    claims = []
    collect_claims(d, "$", claims)
    for path, c in claims:
        lv = levels.get(path)
        if not lv:
            continue
        c["_lv"] = lv["level"]
        c["_h"] = lv["h"]
        if lv["flags"]:
            c["_fl"] = lv["flags"]
        v = review.get(lv["h"])
        if v and v["verdict"] != "SUPPORTED":
            c["_rv"] = {"verdict": v["verdict"], "note": v.get("note", "")}
    return d


def translations(did):
    out, reps = {}, {}
    for p in glob.glob(os.path.join(ROOT, "dossiers", "i18n", did + ".*.json")):
        lang = p.rsplit(".", 2)[-2]
        rp = os.path.join(ROOT, "reports", "%s.%s.i18n.json" % (did, lang))
        if not os.path.exists(rp):
            continue
        with open(p, encoding="utf-8") as f:
            tr = json.load(f)
        with open(rp, encoding="utf-8") as f:
            rep = json.load(f)
        from i18n import sha, strings
        with open(os.path.join(ROOT, "dossiers", did + ".json"), encoding="utf-8") as f:
            src = strings(json.load(f))
        out[lang] = {k: v["text"] for k, v in tr["strings"].items() if k in src and v["src"] == sha(src[k])}
        reps[lang] = {"coverage": round(len(out[lang]) / max(1, len(src)), 3), "issues": len(rep.get("issues", {})),
                      "checked_at": rep.get("checked_at")}
    return out, reps


def main():
    with open(os.path.join(ROOT, "catalog", "catalog.json"), encoding="utf-8") as f:
        catalog = json.load(f)
    dossiers, reports, refs, i18n = {}, {}, {}, {}
    for p in sorted(glob.glob(os.path.join(ROOT, "dossiers", "*.json"))):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except json.JSONDecodeError:
            print("skip invalid JSON:", p)
            continue
        did = d.get("id") or os.path.splitext(os.path.basename(p))[0]
        rp = os.path.join(ROOT, "reports", did + ".verify.json")
        if not os.path.exists(rp):
            print("skip (not verified yet):", did)
            continue
        with open(rp, encoding="utf-8") as f:
            r = json.load(f)
        dossiers[did] = annotate(d, r)
        reports[did] = {"passed": r["passed"], "summary": r["summary"], "checked_at": r["checked_at"],
                        "n_errors": len(r["errors"]), "n_warnings": len(r["warnings"]),
                        "codes": r.get("codes", {}), "approvals": r.get("approvals", []),
                        "flagged_papers": r.get("flagged_papers", {})}
        tr, trep = translations(did)
        if tr:
            i18n[did] = tr
            reports[did]["i18n"] = trep
        srcs = set()
        walk_sources(d, srcs)
        for typ, sid in srcs:
            if typ == "pmid":
                c = cache_get("pubmed", sid)
                if c:
                    refs["pmid:" + sid] = {"title": c["title"], "journal": c["journal"], "year": c["year"]}
            elif typ == "nct":
                c = cache_get("ctgov", sid)
                if c:
                    idm = c.get("protocolSection", {}).get("identificationModule", {})
                    refs["nct:" + sid] = {"title": idm.get("briefTitle", ""), "journal": "ClinicalTrials.gov", "year": ""}
    out = {"catalog": catalog, "dossiers": dossiers, "reports": reports, "refs": refs, "i18n": i18n}
    # full abstracts (free on PubMed), loaded lazily by the review page so reviewers never need the article
    abstracts = {}
    for key in refs:
        if key.startswith("pmid:"):
            c = cache_get("pubmed", key[5:])
            if c:
                abstracts[key[5:]] = {"t": c["title"], "a": c["abstract"]}
    with open(os.path.join(ROOT, "site", "abstracts.json"), "w", encoding="utf-8") as f:
        json.dump(abstracts, f, ensure_ascii=False, separators=(",", ":"))
    path = os.path.join(ROOT, "site", "data.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print("wrote %s: %d dossiers, %d refs, %.0f KB" % (path, len(dossiers), len(refs), os.path.getsize(path) / 1024))


if __name__ == "__main__":
    main()
