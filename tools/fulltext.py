#!/usr/bin/env python3
"""Full text of open-access papers, for agents and for the verifier.

  python3 tools/fulltext.py show <PMID> [--section results]   # print the full text by section (copy quotes from here)
  python3 tools/fulltext.py find <PMID> "<words>"             # show the passages containing these words
  python3 tools/fulltext.py fetch <PMID> [<PMID> ...]         # fetch and cache (batch)
  python3 tools/fulltext.py coverage dossiers/<id>.json       # how many cited papers have a full text

What is retrieved: the BODY of the article (introduction, methods, results, discussion, figure and table
captions, table cells) as published in PubMed Central's open-access and author-manuscript collections.
References, supplementary files and images are not retrieved. The text is cached locally under
.cache/fulltext/ for verification only: Left to Treat never republishes it. Dossiers and the site only carry
short verbatim quotes with a link to the paper.

Sources, in order: NCBI PMC (fast), then Europe PMC (fallback). Papers whose publisher does not allow
XML download, or that are not in PMC, have no full text: their abstract remains the only checkable text.
"""
import argparse
import json
import re
import sys
import time
import xml.etree.ElementTree as ET

from ltt_common import NCBI, cache_get, cache_put, http_get, norm

BASE = {"tool": "left-to-treat"}
IDCONV = "https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/"
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/"
MISSING = {"status": "none"}


def pmcids(pmids):
    """PMID -> PMCID (or None), cached."""
    out, todo = {}, []
    for p in pmids:
        c = cache_get("pmcid", p)
        if c is not None:
            out[p] = c.get("pmcid")
        else:
            todo.append(p)
    for k in range(0, len(todo), 150):
        chunk = todo[k:k + 150]
        found = {}
        try:
            raw = http_get(IDCONV, dict(BASE, ids=",".join(chunk), idtype="pmid", format="json"), timeout=40)
            for r in json.loads(raw or "{}").get("records", []):
                if r.get("pmcid"):
                    found[str(r.get("pmid"))] = r["pmcid"]
        except (RuntimeError, ValueError):
            # fall back on Europe PMC search metadata
            for p in chunk:
                e = cache_get("epmc", p)
                if e and e.get("pmcid"):
                    found[p] = e["pmcid"]
        for p in chunk:
            out[p] = found.get(p)
            cache_put("pmcid", p, {"pmcid": found.get(p)})
        time.sleep(0.35)
    return out


def _clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def parse_jats(article):
    """Return {sections: [{title, text}], license} from a JATS <article> element, or None without a body."""
    body = article.find("body")
    if body is None:
        return None
    lic = article.find(".//permissions/license")
    license_txt = ""
    if lic is not None:
        href = lic.get("{http://www.w3.org/1999/xlink}href") or ""
        license_txt = href or _clean("".join(lic.itertext()))[:200]
    sections = []

    def add(title, el):
        txt = _clean(" ".join(el.itertext()))
        if txt:
            sections.append({"title": _clean(title) or "Text", "text": txt})
    loose = [c for c in body if c.tag != "sec"]
    if loose:
        wrapper = ET.Element("x")
        wrapper.extend(loose)
        add("Text", wrapper)
    for sec in body.findall("sec"):
        t = sec.findtext("title") or ""
        add(t, sec)
    for fg in article.findall(".//floats-group/*"):
        add("Figures and tables", fg)
    return {"sections": sections, "license": license_txt} if sections else None


def _from_ncbi(pmcid_list):
    """Return ({pmcid: parsed}, set of pmcids NCBI answered for, with or without a body)."""
    out, answered = {}, set()
    for k in range(0, len(pmcid_list), 20):
        chunk = pmcid_list[k:k + 20]
        try:
            xml = http_get(NCBI + "efetch.fcgi", dict(BASE, db="pmc", id=",".join(c.replace("PMC", "") for c in chunk),
                                                      retmode="xml"), timeout=60)
        except RuntimeError:
            continue
        try:
            root = ET.fromstring(xml)
        except ET.ParseError:
            continue
        for art in root.iter("article"):
            ids = {a.get("pub-id-type"): (a.text or "") for a in art.findall("./front/article-meta/article-id")}
            pmc = ids.get("pmcid") or ("PMC" + ids.get("pmc", "")) if (ids.get("pmcid") or ids.get("pmc")) else None
            parsed = parse_jats(art)
            if pmc:
                pmc = pmc if pmc.startswith("PMC") else "PMC" + pmc
                answered.add(pmc)
                if parsed:
                    out[pmc] = parsed
        time.sleep(0.35)
    return out, answered


def _from_epmc(pmcid):
    try:
        xml = http_get(EPMC + pmcid + "/fullTextXML", retries=2, timeout=90)
    except RuntimeError:
        return None
    if not xml:
        return None
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    art = root if root.tag == "article" else root.find(".//article")
    return parse_jats(art) if art is not None else None


def fetch_fulltexts(pmids, use_epmc=True):
    """Return {pmid: record or None}; record = {pmcid, source, license, sections, text}."""
    res, todo = {}, []
    for p in pmids:
        c = cache_get("fulltext", p)
        if c is not None:
            res[p] = None if c.get("status") == "none" else c
        else:
            todo.append(p)
    if not todo:
        return res
    ids = pmcids(todo)
    with_pmc = {p: ids[p] for p in todo if ids.get(p)}
    got, answered = _from_ncbi(sorted(set(with_pmc.values())))
    for p in todo:
        pmc = with_pmc.get(p)
        parsed = got.get(pmc) if pmc else None
        src = "PMC (NCBI)"
        # Europe PMC only when NCBI could not be reached for this paper (a publisher refusal holds for both)
        if pmc and not parsed and use_epmc and pmc not in answered:
            parsed = _from_epmc(pmc)
            src = "Europe PMC"
        if parsed:
            rec = {"pmcid": pmc, "source": src, "license": parsed["license"], "sections": parsed["sections"],
                   "text": "\n".join(s["title"] + ": " + s["text"] for s in parsed["sections"])}
            cache_put("fulltext", p, rec)
            res[p] = rec
        else:
            cache_put("fulltext", p, dict(MISSING, pmcid=pmc))
            res[p] = None
    return res


def passage(rec, quote, width=700):
    """The stretch of full text around a (normalized) quote, for reviewers."""
    if not rec:
        return ""
    frags = [norm(f).strip(" .,;:") for f in re.split(r"\.\.\.|…", quote) if norm(f).strip(" .,;:")]
    if not frags:
        return ""
    for s in rec["sections"]:
        t = s["text"]
        nt = norm(t)
        i = nt.find(frags[0])
        if i >= 0:
            a, b = max(0, i - width // 2), min(len(t), i + len(frags[-1]) + width // 2)
            return "[%s] …%s…" % (s["title"], t[a:b])
    return ""


def cited_pmids(dossier):
    out = set()

    def walk(n):
        if isinstance(n, dict):
            for s in n.get("sources", []) if isinstance(n.get("sources"), list) else []:
                if isinstance(s, dict) and s.get("type") == "pmid":
                    out.add(str(s.get("id")))
            for k, v in n.items():
                if k != "sources":
                    walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)
    walk(dossier)
    return sorted(out)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("show")
    s.add_argument("pmid")
    s.add_argument("--section")
    f = sub.add_parser("find")
    f.add_argument("pmid")
    f.add_argument("words")
    g = sub.add_parser("fetch")
    g.add_argument("pmids", nargs="+")
    c = sub.add_parser("coverage")
    c.add_argument("dossier")
    a = ap.parse_args()
    if a.cmd in ("show", "find"):
        rec = fetch_fulltexts([a.pmid]).get(a.pmid)
        if not rec:
            print("PMID %s: no open full text (use the abstract: tools/pubmed.py abstract %s)" % (a.pmid, a.pmid))
            return 1
        print("PMID %s | %s | %s | license: %s" % (a.pmid, rec["pmcid"], rec["source"], rec["license"] or "?"))
        for sec in rec["sections"]:
            if a.cmd == "show":
                if a.section and a.section.lower() not in sec["title"].lower():
                    continue
                print("\n## " + sec["title"] + "\n" + sec["text"])
            else:
                for m in re.finditer(re.escape(a.words.lower()), sec["text"].lower()):
                    print("\n[%s] …%s…" % (sec["title"], sec["text"][max(0, m.start() - 300):m.end() + 300]))
    elif a.cmd == "fetch":
        r = fetch_fulltexts(a.pmids)
        print("%d/%d with full text" % (sum(1 for v in r.values() if v), len(r)))
    else:
        with open(a.dossier, encoding="utf-8") as fh:
            d = json.load(fh)
        ps = cited_pmids(d)
        r = fetch_fulltexts(ps)
        n = sum(1 for v in r.values() if v)
        print("%s: %d/%d cited papers have an open full text (%.0f%%)" % (d.get("id"), n, len(ps), 100.0 * n / max(1, len(ps))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
