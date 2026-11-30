#!/usr/bin/env python3
"""Left to Treat dossier verifier: the "proof checker".

  python3 tools/verify.py dossiers/huntingtons-disease.json      # one dossier
  python3 tools/verify.py --all                                   # every dossier

Checks, in order:
 1. Structure: required sections and fields, allowed enum values, every claim has >= 1 source.
 2. PubMed sources: the PMID exists and the quote appears verbatim in its title + abstract, or in the
    open-access full text (PubMed Central) when there is one
    ("..." may join fragments that appear in order). Matching ignores case, spacing, quote/dash style.
 3. Trial sources: the NCT id exists on ClinicalTrials.gov; a quote, if given, appears in the record.
 4. Trial list: every listed trial exists.
 5. URL sources are accepted but counted as "not machine-verified"; links must resolve.
 6. Numbers: every number in a claim must appear in the cited quote (or at least the cited source).
 7. Integrity: cited papers must not be retracted; expressions of concern are flagged.
 8. Trials: phase/status words must match the cited registry record.
 9. Codes: ORPHA/MONDO/OMIM/ICD-11 are cross-checked against Orphanet and MONDO (EBI OLS).
10. Approvals: FDA years are cross-checked against openFDA Drugs@FDA.
11. Adversarial review: verdicts of the contradictor agent (reports/<id>.contradict.json) are applied;
    CONTRADICTED or UNSUPPORTED claims are errors.

Each claim gets a trust level (0 to 5, see LEVELS); the distribution is in the report.

A dossier PASSES when it has 0 errors and >= 85% of claims carry at least one
machine-verified source. Report is written to reports/<id>.verify.json.
"""
import argparse
import datetime
import glob
import json
import os
import re
import sys
import time

import deep_checks as dc
from ltt_common import ROOT, quote_in
from fulltext import fetch_fulltexts, passage
from pubmed import fetch_abstracts
from trials import get_study

LEVELS = {0: "not machine-verifiable (web source only)", 1: "source exists, quote failed",
          2: "verbatim quote", 3: "numbers checked", 4: "adversarial review: supported", 5: "community validated (>= 2 reviewers incl. a resident or physician, no open flag)"}

ENUMS = {
    "category": {"rare", "common"},
    "evidence": {"established", "strong", "emerging", "hypothetical"},
    "treatment_category": {"disease-modifying", "symptomatic", "supportive"},
    "confidence": {"low", "medium", "high"},
    "source_type": {"pmid", "nct", "url"},
}
TOP = ["schema_version", "id", "name", "category", "therapeutic_area", "last_updated", "overview", "identity",
       "mechanisms", "current_treatments", "pipeline", "clinical_trials", "failures", "repurposing",
       "research_landscape", "open_questions", "for_patients", "quality"]
MIN_ITEMS = {"mechanisms": 3, "current_treatments": 1, "pipeline": 3, "failures": 1, "open_questions": 3}
PASS_RATIO = 0.85


class Report:
    def __init__(self):
        self.errors, self.warnings = [], []

    def err(self, path, msg):
        self.errors.append({"path": path, "msg": msg})

    def warn(self, path, msg):
        self.warnings.append({"path": path, "msg": msg})


def need(obj, key, path, rep, typ=None):
    if not isinstance(obj, dict) or key not in obj or obj[key] in (None, "", []):
        rep.err(path + "." + key, "missing or empty")
        return None
    if typ and not isinstance(obj[key], typ):
        rep.err(path + "." + key, "expected %s" % typ.__name__)
        return None
    return obj[key]


def check_enum(val, enum, path, rep):
    if val not in ENUMS[enum]:
        rep.err(path, "value %r not in %s" % (val, sorted(ENUMS[enum])))


def collect_claims(node, path, out):
    """Find every claim ({text, sources}) anywhere in the dossier."""
    if isinstance(node, dict):
        if "text" in node and "sources" in node:
            out.append((path, node))
        for k, v in node.items():
            if k != "sources":
                collect_claims(v, path + "." + k, out)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            collect_claims(v, "%s[%d]" % (path, i), out)


def structure(d, rep):
    for k in TOP:
        need(d, k, "$", rep)
    if d.get("category"):
        check_enum(d["category"], "category", "$.category", rep)
    if d.get("last_updated") and not re.match(r"^\d{4}-\d{2}-\d{2}$", str(d["last_updated"])):
        rep.err("$.last_updated", "use YYYY-MM-DD")
    ov = d.get("overview") or {}
    need(ov, "summary", "$.overview", rep, str)
    need(ov, "status_line", "$.overview", rep, str)
    idn = d.get("identity") or {}
    codes = need(idn, "codes", "$.identity", rep, dict) or {}
    if not any(codes.get(k) for k in ("orpha", "omim", "icd11", "mondo")):
        rep.err("$.identity.codes", "give at least one disease code (orpha, omim, icd11, mondo)")
    for k in ("epidemiology", "genetics", "clinical_course", "diagnosis", "unmet_need"):
        need(idn, k, "$.identity", rep, list)
    for sec, n in MIN_ITEMS.items():
        items = d.get(sec)
        if isinstance(items, list) and len(items) < n:
            rep.err("$." + sec, "needs at least %d items (has %d)" % (n, len(items)))
    for i, m in enumerate(d.get("mechanisms") or []):
        p = "$.mechanisms[%d]" % i
        need(m, "name", p, rep)
        need(m, "description", p, rep)
        if need(m, "evidence", p, rep):
            check_enum(m["evidence"], "evidence", p + ".evidence", rep)
    for i, t in enumerate(d.get("current_treatments") or []):
        p = "$.current_treatments[%d]" % i
        need(t, "name", p, rep)
        need(t, "summary", p, rep)
        if need(t, "category", p, rep):
            check_enum(t["category"], "treatment_category", p + ".category", rep)
    for i, t in enumerate(d.get("pipeline") or []):
        p = "$.pipeline[%d]" % i
        for k in ("approach", "modality", "rationale"):
            need(t, k, p, rep)
        if not isinstance(t.get("candidates"), list):
            rep.err(p + ".candidates", "missing list (may be empty for purely preclinical avenues)")
    for i, t in enumerate(d.get("failures") or []):
        p = "$.failures[%d]" % i
        for k in ("intervention", "phase", "outcome", "lesson"):
            need(t, k, p, rep)
    for i, t in enumerate(d.get("repurposing") or []):
        p = "$.repurposing[%d]" % i
        for k in ("drug", "approved_for", "rationale", "evidence_stage"):
            need(t, k, p, rep)
    rl = d.get("research_landscape") or {}
    for k in ("biomarkers", "models", "cohorts_registries", "consortia_funders"):
        need(rl, k, "$.research_landscape", rep, list)
    for i, q in enumerate(d.get("open_questions") or []):
        need(q, "question", "$.open_questions[%d]" % i, rep)
        need(q, "why_it_matters", "$.open_questions[%d]" % i, rep)
    fp = d.get("for_patients") or {}
    need(fp, "plain_summary", "$.for_patients", rep, str)
    need(fp, "organizations", "$.for_patients", rep, list)
    need(fp, "finding_trials", "$.for_patients", rep, str)
    q = d.get("quality") or {}
    need(q, "literature_searched_until", "$.quality", rep)
    need(q, "queries", "$.quality", rep, list)
    if need(q, "confidence", "$.quality", rep):
        check_enum(q["confidence"], "confidence", "$.quality.confidence", rep)
    ct = d.get("clinical_trials") or {}
    need(ct, "trials", "$.clinical_trials", rep, list)
    need(ct, "retrieved", "$.clinical_trials", rep)


def load_json(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {}


def flat(obj):
    return json.dumps(obj, ensure_ascii=False)


def verify(path):
    rep = Report()
    with open(path, encoding="utf-8") as f:
        try:
            d = json.load(f)
        except json.JSONDecodeError as e:
            rep.err("$", "invalid JSON: %s" % e)
            return None, rep, {}, {}
    structure(d, rep)

    claims = []
    collect_claims(d, "$", claims)
    pmids, ncts = set(), set()
    for cpath, c in claims:
        if not str(c.get("text", "")).strip():
            rep.err(cpath, "claim without text")
        srcs = c.get("sources")
        if not isinstance(srcs, list) or not srcs:
            rep.err(cpath, "claim without source: %r" % str(c.get("text", ""))[:80])
            continue
        for s in srcs:
            t = s.get("type")
            if t not in ENUMS["source_type"]:
                rep.err(cpath, "unknown source type %r" % t)
                continue
            sid = str(s.get("id", "")).strip()
            if t == "pmid":
                if not re.match(r"^\d{5,9}$", sid):
                    rep.err(cpath, "bad PMID %r" % sid)
                    continue
                pmids.add(sid)
                if not str(s.get("quote", "")).strip():
                    rep.err(cpath, "PMID %s has no quote" % sid)
            elif t == "nct":
                if not re.match(r"^NCT\d{8}$", sid):
                    rep.err(cpath, "bad NCT id %r" % sid)
                    continue
                ncts.add(sid)
    for t in (d.get("clinical_trials") or {}).get("trials", []) or []:
        rid = str(t.get("registry_id", ""))
        if re.match(r"^NCT\d{8}$", rid):
            ncts.add(rid)

    abstracts = fetch_abstracts(sorted(pmids), need_meta=True) if pmids else {}
    fulltexts = fetch_fulltexts(sorted(pmids)) if pmids else {}
    studies = {}
    for n in sorted(ncts):
        studies[n] = get_study(n)
        time.sleep(0.05)

    did = d.get("id") or ""
    review = load_json(os.path.join(ROOT, "reports", did + ".contradict.json")).get("verdicts", {})
    human = load_json(os.path.join(ROOT, "reviews", did + ".json")).get("claims", {})

    verified_claims = 0
    stats = {"pmid_ok": 0, "pmid_bad_quote": 0, "pmid_not_found": 0, "nct_ok": 0, "nct_not_found": 0,
             "nct_bad_quote": 0, "url_unverified": 0, "numbers_missing": 0, "numbers_outside_quote": 0,
             "trial_inconsistent": 0, "papers_retracted": 0, "papers_concern": 0,
             "review_supported": 0, "review_partial": 0, "review_unsupported": 0, "review_contradicted": 0,
             "review_pending": 0, "quotes_from_fulltext": 0,
             "papers_with_fulltext": sum(1 for v in fulltexts.values() if v)}
    claim_levels = {}
    flagged_papers = {}
    for cpath, c in claims:
        ok_any = False
        quotes, src_text, flags = [], [], []
        for s in c.get("sources") or []:
            t, sid, qt = s.get("type"), str(s.get("id", "")).strip(), str(s.get("quote", "") or "")
            if t == "pmid" and sid in abstracts:
                rec = abstracts[sid]
                if rec is None:
                    stats["pmid_not_found"] += 1
                    rep.err(cpath, "PMID %s not found on PubMed" % sid)
                    continue
                pf = dc.paper_flags(rec)
                if "retracted" in pf:
                    rep.err(cpath, "PMID %s is RETRACTED" % sid)
                    flags.append("retracted:%s" % sid)
                if "expression_of_concern" in pf:
                    rep.warn(cpath, "PMID %s has an expression of concern" % sid)
                    flags.append("concern:%s" % sid)
                if pf:
                    flagged_papers[sid] = pf
                ft = fulltexts.get(sid)
                ab_text = rec["title"] + "\n" + rec["abstract"] + "\n(published %s)" % rec.get("year", "")
                if qt and quote_in(qt, rec["title"] + "\n" + rec["abstract"]):
                    stats["pmid_ok"] += 1
                    ok_any = True
                    quotes.append(qt)
                    src_text.append(ab_text)
                elif qt and ft and quote_in(qt, ft["text"]):
                    stats["pmid_ok"] += 1
                    stats["quotes_from_fulltext"] += 1
                    ok_any = True
                    quotes.append(qt)
                    # numbers are checked against the abstract and the passage around the quote, not the whole paper
                    src_text.append(ab_text + "\n" + passage(ft, qt, width=3000))
                    flags.append("fulltext:" + sid)
                elif qt:
                    stats["pmid_bad_quote"] += 1
                    rep.err(cpath, "quote not found in PMID %s %s: %r" % (
                        sid, "abstract or open full text" if ft else "abstract (no open full text)", qt[:120]))
            elif t == "nct" and sid in studies:
                st = studies[sid]
                if st is None:
                    stats["nct_not_found"] += 1
                    rep.err(cpath, "%s not found on ClinicalTrials.gov" % sid)
                elif qt and not quote_in(qt, flat(st)):
                    stats["nct_bad_quote"] += 1
                    rep.err(cpath, "quote not found in %s record: %r" % (sid, qt[:120]))
                else:
                    stats["nct_ok"] += 1
                    ok_any = True
                    if qt:
                        quotes.append(qt)
                    src_text.append(flat(st))
            elif t == "url":
                stats["url_unverified"] += 1
                if not str(s.get("id", "")).startswith("http"):
                    rep.err(cpath, "url source must start with http")
        text = str(c.get("text", ""))
        ncts_cited = [str(s.get("id")) for s in c.get("sources") or [] if s.get("type") == "nct"]
        if len(ncts_cited) == 1 and studies.get(ncts_cited[0]):
            for issue in dc.trial_consistency(text, studies[ncts_cited[0]]):
                stats["trial_inconsistent"] += 1
                rep.warn(cpath, "%s: %s" % (ncts_cited[0], issue))
                flags.append("trial:" + issue)
        h = dc.claim_hash(c)
        if not ok_any:
            level = 1 if any(s.get("type") in ("pmid", "nct") for s in c.get("sources") or []) else 0
        else:
            verified_claims += 1
            level = 2
            nstat, nums = dc.check_numbers(text, quotes, "\n".join(src_text))
            if nstat == "missing":
                stats["numbers_missing"] += 1
                rep.warn(cpath, "numbers not found in cited sources: %s" % ", ".join(nums))
                flags.append("numbers_missing:" + ",".join(nums))
            else:
                level = 3
                if nstat == "in_source":
                    stats["numbers_outside_quote"] += 1
                    flags.append("numbers_outside_quote:" + ",".join(nums))
        v = review.get(h)
        if ok_any:
            if not v:
                stats["review_pending"] += 1
            else:
                verdict = v.get("verdict")
                stats["review_" + verdict.lower()] = stats.get("review_" + verdict.lower(), 0) + 1
                if verdict in ("CONTRADICTED", "UNSUPPORTED"):
                    rep.err(cpath, "adversarial review %s: %s" % (verdict, v.get("note", "")[:200]))
                    flags.append("review:" + verdict)
                elif verdict == "PARTIAL":
                    rep.warn(cpath, "adversarial review PARTIAL: %s" % v.get("note", "")[:200])
                    flags.append("review:PARTIAL")
                elif verdict == "SUPPORTED" and level >= 3:
                    level = 4
        hv = human.get(h)
        if hv and hv.get("verdict") == "approved" and level >= 3:
            level = 5
        if hv and hv.get("flags"):
            rep.warn(cpath, "community flag: " + "; ".join("%s %s" % (f.get("reason"), f.get("comment", ""))[:160] for f in hv["flags"]))
            flags.append("community_flag")
        if "retracted" in " ".join(flags):
            level = 1
        claim_levels[cpath] = {"h": h, "level": level, "flags": flags}

    for i, t in enumerate((d.get("clinical_trials") or {}).get("trials", []) or []):
        rid = str(t.get("registry_id", ""))
        if rid in studies and studies[rid] is None:
            rep.err("$.clinical_trials.trials[%d]" % i, "%s not found" % rid)

    n = len(claims)
    ratio = (verified_claims / n) if n else 0.0
    if n < 40:
        rep.err("$", "only %d sourced claims; a complete dossier needs at least 40" % n)
    if ratio < PASS_RATIO:
        rep.err("$", "only %.0f%% of claims have a machine-verified source (need %d%%)" % (ratio * 100, PASS_RATIO * 100))
    levels = {str(k): 0 for k in LEVELS}
    for v in claim_levels.values():
        levels[str(v["level"])] += 1

    codes = dc.check_codes(d)
    for k, v in codes.items():
        for item in (v if isinstance(v, list) else [v]):
            if item["status"] in ("not_found", "mismatch"):
                rep.err("$.identity.codes." + k, "%s %s: %s" % (k, item["value"], item["note"]))
            elif item["status"] in ("unconfirmed", "missing", "mismatch_soft"):
                rep.warn("$.identity.codes." + k, "%s %s: %s" % (k, item["value"], item["note"]))
    approvals = dc.check_approvals(d)
    for a in approvals:
        if a["status"] in ("mismatch", "unconfirmed"):
            rep.warn(a["path"] + ".approvals", "FDA %d for %s: %s" % (a["year"], a["treatment"], a["note"]))
    links = {}
    for u in dc.collect_links(d):
        links[u] = dc.check_link(u)
        if links[u] == "dead":
            rep.warn("$", "dead link: " + u)

    summary = dict(stats, claims=n, verified_claims=verified_claims, verified_ratio=round(ratio, 3),
                   trials_listed=len((d.get("clinical_trials") or {}).get("trials", []) or []),
                   pmids=len(pmids), levels=levels,
                   links_ok=sum(1 for v in links.values() if v == "ok"),
                   links_dead=sum(1 for v in links.values() if v == "dead"),
                   links_unchecked=sum(1 for v in links.values() if v in ("blocked", "unreachable")))
    extra = {"claim_levels": claim_levels, "codes": codes, "approvals": approvals, "links": links,
             "flagged_papers": flagged_papers}
    return d, rep, summary, extra


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()
    paths = args.paths or []
    if args.all:
        paths = sorted(glob.glob(os.path.join(ROOT, "dossiers", "*.json")))
    if not paths:
        ap.error("give dossier paths or --all")
    os.makedirs(os.path.join(ROOT, "reports"), exist_ok=True)
    worst = 0
    for p in paths:
        d, rep, summary, extra = verify(p)
        did = (d or {}).get("id") or os.path.splitext(os.path.basename(p))[0]
        passed = not rep.errors
        out = {"id": did, "checked_at": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
               "passed": passed, "summary": summary, "errors": rep.errors, "warnings": rep.warnings}
        out.update(extra)
        with open(os.path.join(ROOT, "reports", did + ".verify.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print("%s  %s  claims=%s verified=%.3f levels=%s warnings=%d" % (
            "PASS" if passed else "FAIL", did, summary.get("claims"), summary.get("verified_ratio", 0),
            summary.get("levels"), len(rep.warnings)))
        for e in rep.errors[:40]:
            print("   ERROR %s: %s" % (e["path"], e["msg"]))
        if len(rep.errors) > 40:
            print("   ... %d more errors in reports/%s.verify.json" % (len(rep.errors) - 40, did))
        worst = worst or (0 if passed else 1)
    return worst


if __name__ == "__main__":
    sys.exit(main())
