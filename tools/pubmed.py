#!/usr/bin/env python3
"""PubMed helper for Left to Treat agents.

  python3 tools/pubmed.py search "glioblastoma[tiab] AND therapy" --max 20 --reviews --since 2022
  python3 tools/pubmed.py abstract 39012345 38123456

`abstract` prints the exact title + abstract text the verifier checks quotes against,
and caches it, so copy quotes from this output.
"""
import argparse
import json
import sys
import time
import xml.etree.ElementTree as ET

from ltt_common import NCBI, cache_get, cache_put, http_get

BASE = {"tool": "left-to-treat"}


def search(query, maxn=20, reviews=False, since=None):
    term = query
    if reviews:
        term = "(%s) AND (review[pt] OR systematic review[pt])" % term
    params = dict(BASE, db="pubmed", term=term, retmax=maxn, retmode="json", sort="relevance")
    if since:
        params.update(datetype="pdat", mindate=str(since), maxdate="3000")
    data = json.loads(http_get(NCBI + "esearch.fcgi", params))
    ids = data["esearchresult"].get("idlist", [])
    total = data["esearchresult"].get("count", "0")
    if not ids:
        return total, []
    time.sleep(0.35)
    summ = json.loads(http_get(NCBI + "esummary.fcgi", dict(BASE, db="pubmed", id=",".join(ids), retmode="json")))
    out = []
    for i in ids:
        r = summ["result"].get(i, {})
        out.append({"pmid": i, "year": (r.get("pubdate") or "")[:4], "journal": r.get("source", ""),
                    "title": r.get("title", ""), "pubtype": r.get("pubtype", [])})
    return total, out


def _text(el):
    return "".join(el.itertext()).strip() if el is not None else ""


def fetch_abstracts(pmids, need_meta=False):
    """Return {pmid: record} or None if not found.
    record = {title, abstract, journal, year, doi, pubtypes, corrections}; corrections lists
    {type, pmid} links such as RetractionIn, ExpressionOfConcernIn, ErratumIn.
    need_meta=True refetches cached records created before pubtypes/corrections were stored."""
    res, todo = {}, []
    for p in pmids:
        c = cache_get("pubmed", p)
        if c is not None and need_meta and "pubtypes" not in c:
            c = None
        if c is not None:
            res[p] = c
        else:
            todo.append(p)
    for k in range(0, len(todo), 100):
        chunk = todo[k:k + 100]
        xml = http_get(NCBI + "efetch.fcgi", dict(BASE, db="pubmed", id=",".join(chunk), retmode="xml"))
        time.sleep(0.35)
        root = ET.fromstring(xml) if xml else None
        found = set()
        if root is not None:
            for art in root.findall(".//PubmedArticle"):
                pmid = _text(art.find(".//MedlineCitation/PMID"))
                title = _text(art.find(".//ArticleTitle"))
                parts = []
                for ab in art.findall(".//Abstract/AbstractText"):
                    lab = ab.get("Label")
                    t = _text(ab)
                    parts.append(("%s: %s" % (lab, t)) if lab else t)
                doi = ""
                for aid in art.findall(".//ArticleIdList/ArticleId"):
                    if aid.get("IdType") == "doi":
                        doi = _text(aid)
                year = _text(art.find(".//JournalIssue/PubDate/Year")) or _text(art.find(".//JournalIssue/PubDate/MedlineDate"))[:4]
                pubtypes = [_text(x) for x in art.findall(".//PublicationTypeList/PublicationType")]
                corr = [{"type": cc.get("RefType"), "pmid": _text(cc.find("PMID")), "ref": _text(cc.find("RefSource"))}
                        for cc in art.findall(".//CommentsCorrectionsList/CommentsCorrections")
                        if cc.get("RefType") in ("RetractionIn", "ExpressionOfConcernIn", "ErratumIn", "UpdateIn")]
                rec = {"title": title, "abstract": "\n".join(parts), "journal": _text(art.find(".//Journal/ISOAbbreviation")),
                       "year": year, "doi": doi, "pubtypes": pubtypes, "corrections": corr}
                res[pmid] = rec
                cache_put("pubmed", pmid, rec)
                found.add(pmid)
        for p in chunk:
            if p not in found:
                res[p] = None
    return res


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--max", type=int, default=20)
    s.add_argument("--reviews", action="store_true")
    s.add_argument("--since", type=int)
    a = sub.add_parser("abstract")
    a.add_argument("pmids", nargs="+")
    args = ap.parse_args()
    if args.cmd == "search":
        total, rows = search(args.query, args.max, args.reviews, args.since)
        print("# %s results (showing %d)" % (total, len(rows)))
        for r in rows:
            print("%s | %s | %s | %s" % (r["pmid"], r["year"], r["journal"], r["title"]))
    else:
        recs = fetch_abstracts(args.pmids)
        for p in args.pmids:
            r = recs.get(p)
            print("=" * 80)
            if not r:
                print("PMID %s: NOT FOUND" % p)
                continue
            print("PMID %s | %s %s | doi:%s" % (p, r["journal"], r["year"], r["doi"]))
            flags = [c["type"] for c in r.get("corrections", [])] + [t for t in r.get("pubtypes", []) if "Retract" in t]
            if flags:
                print("WARNING: " + ", ".join(sorted(set(flags))))
            print("TITLE: " + r["title"])
            print(r["abstract"] or "(no abstract)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
