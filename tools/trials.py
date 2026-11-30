#!/usr/bin/env python3
"""ClinicalTrials.gov helper for Left to Treat agents.

  python3 tools/trials.py active "Huntington Disease" --max 40 --out /tmp/hd_trials.json
  python3 tools/trials.py show NCT04120493

`active` lists ongoing interventional trials (recruiting, not yet recruiting, active, by invitation)
worldwide, sorted by phase, plus counts. Its JSON output can be pasted as-is into the
dossier's `clinical_trials` section.
"""
import argparse
import json
import sys

from ltt_common import CTGOV, cache_get, cache_put, http_get

ACTIVE = ["RECRUITING", "NOT_YET_RECRUITING", "ACTIVE_NOT_RECRUITING", "ENROLLING_BY_INVITATION"]
PHASE_RANK = {"PHASE4": 5, "PHASE3": 4, "PHASE2": 3, "PHASE1": 2, "EARLY_PHASE1": 1, "NA": 0}


def get_study(nct):
    c = cache_get("ctgov", nct)
    if c is not None:
        return c
    raw = http_get(CTGOV + "studies/" + nct)
    data = json.loads(raw) if raw else None
    if data is not None:
        cache_put("ctgov", nct, data)
    return data


def summarize(study):
    ps = study.get("protocolSection", {})
    idm, st = ps.get("identificationModule", {}), ps.get("statusModule", {})
    des, arms = ps.get("designModule", {}), ps.get("armsInterventionsModule", {})
    spon, loc = ps.get("sponsorCollaboratorsModule", {}), ps.get("contactsLocationsModule", {})
    outc = ps.get("outcomesModule", {})
    countries = sorted({l.get("country") for l in loc.get("locations", []) if l.get("country")})
    phases = des.get("phases", []) or ["NA"]
    return {
        "registry_id": idm.get("nctId"),
        "registry": "ClinicalTrials.gov",
        "title": idm.get("briefTitle"),
        "phase": "/".join(p.replace("PHASE", "Phase ").replace("EARLY_Phase ", "Early phase ").replace("NA", "N/A") for p in phases),
        "status": st.get("overallStatus"),
        "interventions": [{"name": i.get("name"), "type": i.get("type")} for i in arms.get("interventions", [])][:6],
        "sponsor": (spon.get("leadSponsor") or {}).get("name"),
        "countries": countries,
        "enrollment": (des.get("enrollmentInfo") or {}).get("count"),
        "primary_endpoint": ((outc.get("primaryOutcomes") or [{}])[0]).get("measure"),
        "start_date": (st.get("startDateStruct") or {}).get("date"),
        "primary_completion": (st.get("primaryCompletionDateStruct") or {}).get("date"),
        "url": "https://clinicaltrials.gov/study/%s" % idm.get("nctId"),
        "_rank": max(PHASE_RANK.get(p, 0) for p in phases),
    }


def active_trials(condition, maxn=40):
    studies, token, total = [], None, None
    while True:
        params = {"query.cond": condition, "filter.overallStatus": ",".join(ACTIVE),
                  "query.term": "AREA[StudyType]INTERVENTIONAL", "pageSize": 100, "countTotal": "true"}
        if token:
            params["pageToken"] = token
        data = json.loads(http_get(CTGOV + "studies", params))
        if total is None:
            total = data.get("totalCount", 0)
        studies.extend(data.get("studies", []))
        token = data.get("nextPageToken")
        if not token or len(studies) >= 1000:
            break
    rows = [summarize(s) for s in studies]
    by_phase = {}
    for r in rows:
        by_phase[r["phase"]] = by_phase.get(r["phase"], 0) + 1
    rows.sort(key=lambda r: (-r["_rank"], -(r["enrollment"] or 0)))
    for r in rows:
        r.pop("_rank", None)
    return {"query": condition, "total_active_interventional": total, "by_phase": by_phase,
            "source": "ClinicalTrials.gov API v2", "trials": rows[:maxn]}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("active")
    a.add_argument("condition")
    a.add_argument("--max", type=int, default=40)
    a.add_argument("--out")
    s = sub.add_parser("show")
    s.add_argument("nct")
    args = ap.parse_args()
    if args.cmd == "active":
        res = active_trials(args.condition, args.max)
        txt = json.dumps(res, ensure_ascii=False, indent=2)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(txt)
            print("wrote %s: %d active interventional trials, kept %d" % (args.out, res["total_active_interventional"], len(res["trials"])))
            print("by phase:", res["by_phase"])
        else:
            print(txt)
    else:
        s = get_study(args.nct)
        if not s:
            print("NOT FOUND")
            return 1
        print(json.dumps(summarize(s), ensure_ascii=False, indent=2))
        bs = s.get("protocolSection", {}).get("descriptionModule", {}).get("briefSummary", "")
        print("BRIEF SUMMARY:", bs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
