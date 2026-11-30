"""Deterministic checks beyond verbatim quotes (used by verify.py).

- numbers:   every number in a claim must appear in the cited quote, or at least in the cited source
- integrity: PubMed retractions and expressions of concern on cited papers
- trials:    phase / status words in a claim must match the single cited NCT record
- codes:     ORPHA, MONDO, OMIM and ICD-11 codes cross-checked against Orphanet (ORDO) and MONDO via EBI OLS
- approvals: FDA approval years cross-checked against openFDA Drugs@FDA (drugs and CDER biologics only)
- links:     URL sources and patient-organization links must resolve

Network results are cached under .cache/ (ols, openfda, links).
"""
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from ltt_common import UA, cache_get, cache_put, http_get, norm

OLS = "https://www.ebi.ac.uk/ols4/api/"
OPENFDA = "https://api.fda.gov/drug/drugsfda.json"

# ---------------------------------------------------------------- claim hash


def claim_hash(c):
    """Stable id of a claim's content: changes when the text or its sources change."""
    srcs = sorted("%s|%s|%s" % (s.get("type"), s.get("id"), s.get("quote", "")) for s in c.get("sources") or [])
    return hashlib.sha1((c.get("text", "") + "\n" + "\n".join(srcs)).encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------- numbers

WORDS = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven",
         "8": "eight", "9": "nine", "10": "ten", "11": "eleven", "12": "twelve", "15": "fifteen", "20": "twenty",
         "30": "thirty", "40": "forty", "50": "fifty", "100": "hundred"}
NUM_RE = re.compile(r"(?<![\w\-/.,])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(?![\w])")
SKIP_BEFORE = re.compile(r"(phase|phases|type|types|stage|grade|chromosome|exon|exons|codon|cln|mps|class|"
                         r"tier|level|step|version|part|wave|cohort|arm|group|figure|table|trial|study|"
                         r"day|days|week|weeks|month|months)\s*(?:[ivx]+/)?$", re.I)
ASOF = re.compile(r"\bas of (?:early |mid-|late |january |february |march |april |may |june |july |august |"
                  r"september |october |november |december )?(\d{4})", re.I)


UNITS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
         "seventeen": 17, "eighteen": 18, "nineteen": 19}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
WORDNUM_RE = re.compile(r"\b(?:(%s)(?:[- ](%s))?|(%s))(?:[- ](hundred|thousand|million))?\b" % (
    "|".join(TENS), "|".join(list(UNITS)[:9]), "|".join(UNITS)), re.I)


def word_numbers(text):
    """Spelled-out numbers ("thirty-three", "fifteen", "hundred thousand") as (value, words) pairs.
    'one' alone is skipped (too common as a pronoun)."""
    out = []
    for m in WORDNUM_RE.finditer(text):
        tens, unit, single, mult = m.group(1), m.group(2), m.group(3), m.group(4)
        v = TENS[tens.lower()] + (UNITS[unit.lower()] if unit else 0) if tens else UNITS[single.lower()]
        if mult:
            v *= {"hundred": 100, "thousand": 1000, "million": 1000000}[mult.lower()]
        if m.group(0).lower() == "one":
            continue
        out.append((str(v), m.group(0).lower()))
    for m in re.finditer(r"\b(?:a |one )?hundred thousand\b", text, re.I):
        out.append(("100000", m.group(0).lower()))
    return out


def claim_numbers(text):
    """Numbers stated in a claim, normalized (no thousands separators). Skips 'phase 3', 'As of 2026', etc."""
    skip_spans = [m.span(1) for m in ASOF.finditer(text)]
    out = []
    for m in NUM_RE.finditer(text):
        if any(a <= m.start() < b for a, b in skip_spans):
            continue
        before = text[max(0, m.start() - 14):m.start()]
        if SKIP_BEFORE.search(before.rstrip()):
            continue
        whole = m.group(1).replace(",", "")
        num = whole + ("." + m.group(2) if m.group(2) else "")
        out.append(num)
    return sorted(set(out))


def _norm_src(text):
    t = norm(text)
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)                       # 1,200 -> 1200
    t = re.sub(r"\b(\d{1,3})[ \u2009\u202f](\d{3})\b", r"\1\2", t)      # 1 200 -> 1200 (not "PBT2 250")
    return t


def number_in(num, text_normed):
    pat = r"(?<![\d.])" + re.escape(num) + r"(?![\d])"
    if num.endswith(".0"):
        pat = r"(?<![\d.])" + re.escape(num[:-2]) + r"(?:\.0+)?(?![\d])"
    if re.search(pat, text_normed):
        return True
    w = WORDS.get(num)
    return bool(w and re.search(r"\b" + w + r"\b", text_normed))


def check_numbers(text, quotes, sources_text):
    """Return (status, detail). status: none | in_quote | in_source | missing."""
    nums = claim_numbers(text)
    words = word_numbers(text)
    if not nums and not words:
        return "none", []
    q = _norm_src(" ".join(quotes))
    s = _norm_src(sources_text)
    missing, outside = [], []
    for n in nums:
        if number_in(n, q):
            continue
        if number_in(n, s):
            outside.append(n)
        else:
            missing.append(n)
    # spelled-out numbers must appear in the source as words or as digits (written as words is no loophole)
    for v, w in words:
        alt = [w, w.replace("-", " "), w.replace(" ", "-")]
        if any(re.search(r"\b" + re.escape(x) + r"\b", q) for x in alt) or number_in(v, q):
            continue
        if any(re.search(r"\b" + re.escape(x) + r"\b", s) for x in alt) or number_in(v, s) \
                or (v == "100000" and re.search(r"10\s*/?\s*10\s*5|10\^?5|1,?00,?000|100 ?000", s)):
            outside.append(w)
        else:
            missing.append(w)
    if missing:
        return "missing", missing
    if outside:
        return "in_source", outside
    return "in_quote", []


# ---------------------------------------------------------------- integrity


def paper_flags(rec):
    flags = []
    if not rec:
        return flags
    if any("Retract" in t for t in rec.get("pubtypes", [])) or any(c["type"] == "RetractionIn" for c in rec.get("corrections", [])):
        flags.append("retracted")
    if any(c["type"] == "ExpressionOfConcernIn" for c in rec.get("corrections", [])):
        flags.append("expression_of_concern")
    if any(c["type"] == "ErratumIn" for c in rec.get("corrections", [])):
        flags.append("erratum")
    return flags


# ---------------------------------------------------------------- trials

PHASE_RE = re.compile(r"\bphase\s*(1b|1a|1|2a|2b|2|3|4|i{1,3}b?|iv|ii/iii|i/ii|1/2|2/3)\b", re.I)
ROMAN = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "ib": "1", "iib": "2", "1a": "1", "1b": "1", "2a": "2", "2b": "2"}
STATUS_WORDS = {"terminated": "TERMINATED", "withdrawn": "WITHDRAWN", "suspended": "SUSPENDED",
                "recruiting": "RECRUITING", "completed": "COMPLETED"}


def trial_consistency(text, study):
    """Warnings when a claim's phase/status words disagree with the trial record it cites."""
    issues = []
    if not study:
        return issues
    ps = study.get("protocolSection", {})
    phases = {p.replace("PHASE", "").replace("EARLY_", "") for p in ps.get("designModule", {}).get("phases") or []}
    stated = set()
    for m in PHASE_RE.finditer(text):
        for part in re.split(r"/", m.group(1).lower()):
            stated.add(ROMAN.get(part, part))
    if stated and phases and not (stated & phases) and "NA" not in phases:
        issues.append("claim says phase %s, registry says %s" % ("/".join(sorted(stated)), "/".join(sorted(phases))))
    status = ps.get("statusModule", {}).get("overallStatus", "")
    low = text.lower()
    for w, st in STATUS_WORDS.items():
        if re.search(r"\b" + w + r"\b", low) and w != "completed" and status and status != st and \
                not (w == "recruiting" and status in ("NOT_YET_RECRUITING", "ENROLLING_BY_INVITATION", "ACTIVE_NOT_RECRUITING")):
            issues.append("claim says %s, registry status is %s" % (w, status))
    return issues


# ---------------------------------------------------------------- codes


def _ols(path, params, key):
    c = cache_get("ols", key)
    if c is not None:
        return c
    try:
        raw = http_get(OLS + path, params, retries=3, timeout=25)
    except RuntimeError:
        return None
    data = json.loads(raw) if raw else {}
    cache_put("ols", key, data)
    time.sleep(0.1)
    return data


def ordo_term(orpha):
    d = _ols("ontologies/ordo/terms", {"iri": "http://www.orpha.net/ORDO/Orphanet_%s" % orpha}, "ordo_%s" % orpha)
    terms = (d or {}).get("_embedded", {}).get("terms", [])
    return terms[0] if terms else None


def mondo_term(mondo):
    d = _ols("ontologies/mondo/terms", {"obo_id": mondo}, "mondo_" + mondo.replace(":", "_"))
    terms = (d or {}).get("_embedded", {}).get("terms", [])
    return terms[0] if terms else None


def ols_search(name, ontology):
    d = _ols("search", {"q": name, "ontology": ontology, "rows": 5, "type": "class"},
             "search_%s_%s" % (ontology, hashlib.sha1(name.encode()).hexdigest()[:10]))
    out = []
    for doc in (d or {}).get("response", {}).get("docs", []):
        oid = doc.get("obo_id") or doc.get("short_form", "")
        out.append({"id": oid, "label": doc.get("label")})
    return out


def _xrefs(term):
    a = (term or {}).get("annotation", {})
    return set(a.get("database_cross_reference") or a.get("hasDbXref") or [])


def _tokens(s):
    s = re.sub(r"'s\b", "", (s or "").lower())
    return {t for t in re.findall(r"[a-z0-9]+", s) if t not in {"disease", "syndrome", "the", "of", "type", "and"}}


def label_match(label, names):
    lt = _tokens(label)
    for n in names:
        nt = _tokens(n)
        if not lt or not nt:
            continue
        inter = len(lt & nt)
        if inter / min(len(lt), len(nt)) >= 0.6 or norm(label) in norm(n) or norm(n) in norm(label):
            return True
    return False


def check_codes(d):
    """Return {code: {value, status, note}} with status verified | mismatch | unconfirmed | not_found | missing."""
    codes = (d.get("identity") or {}).get("codes") or {}
    names = [d.get("name", "")] + list(d.get("synonyms") or [])
    res = {}
    orpha = str(codes.get("orpha") or "").replace("ORPHA:", "").strip() or None
    mondo = str(codes.get("mondo") or "").strip() or None
    omims = codes.get("omim") or []
    if isinstance(omims, str):
        omims = [omims]
    icd11 = str(codes.get("icd11") or "").strip() or None
    ot = ordo_term(orpha) if orpha else None
    mt = mondo_term(mondo) if mondo else None
    ordo_x, mondo_x = _xrefs(ot), _xrefs(mt)

    if orpha:
        if not ot:
            res["orpha"] = {"value": orpha, "status": "not_found", "note": "no Orphanet entry with this code"}
        elif label_match(ot.get("label", ""), names + (ot.get("synonyms") or [])):
            res["orpha"] = {"value": orpha, "status": "verified", "note": "Orphanet: " + ot.get("label", "")}
        else:
            res["orpha"] = {"value": orpha, "status": "mismatch", "note": "Orphanet label is '%s'" % ot.get("label")}
    elif d.get("category") == "common":
        res["orpha"] = {"value": None, "status": "not_applicable", "note": "common disease: no Orphanet entry expected"}
    else:
        sug = ols_search(d.get("name", ""), "ordo")[:3]
        res["orpha"] = {"value": None, "status": "missing",
                        "note": "Orphanet candidates: " + "; ".join("%s %s" % (s["id"], s["label"]) for s in sug)}
    if mondo:
        if not mt:
            res["mondo"] = {"value": mondo, "status": "not_found", "note": "no MONDO term with this id"}
        else:
            ok_label = label_match(mt.get("label", ""), names + (mt.get("synonyms") or []))
            orpha_x = {x.split(":", 1)[1] for x in mondo_x if x.startswith("Orphanet:")}
            linked = ("MONDO:" + mondo.split(":")[-1]) in ordo_x or (orpha and orpha in orpha_x)
            if linked or ok_label:
                res["mondo"] = {"value": mondo, "status": "verified", "note": "MONDO: " + mt.get("label", "")}
            else:
                res["mondo"] = {"value": mondo, "status": "mismatch", "note": "MONDO label is '%s'" % mt.get("label")}
            if orpha and orpha_x and orpha not in orpha_x and not linked:
                res["mondo"]["note"] += "; MONDO maps to Orphanet " + ",".join(sorted(orpha_x))
    else:
        sug = ols_search(d.get("name", ""), "mondo")[:3]
        res["mondo"] = {"value": None, "status": "missing",
                        "note": "MONDO candidates: " + "; ".join("%s %s" % (s["id"], s["label"]) for s in sug)}
    omim_known = {x.split(":", 1)[1].replace("PS", "") for x in ordo_x | mondo_x if x.upper().startswith(("OMIM:", "OMIMPS:"))}
    for o in omims:
        o = str(o).replace("OMIM:", "").strip()
        st = "verified" if o in omim_known else "unconfirmed"
        res.setdefault("omim", []).append({"value": o, "status": st,
                                           "note": "listed by Orphanet/MONDO" if st == "verified" else "not cross-referenced by the Orphanet or MONDO entry"})
    if icd11:
        icd_known = {x.split(":", 1)[1] for x in ordo_x if x.startswith("ICD-11:")}
        st = "verified" if icd11 in icd_known else "unconfirmed"
        res["icd11"] = {"value": icd11, "status": st,
                        "note": "listed by Orphanet" if st == "verified" else
                        ("Orphanet lists " + ", ".join(sorted(icd_known)) if icd_known else "no Orphanet ICD-11 mapping to compare")}
    return res


# ---------------------------------------------------------------- FDA approvals

STOP = {"and", "with", "for", "the", "oral", "intravenous", "subcutaneous", "therapy", "therapies", "inhibitors",
        "inhibitor", "agents", "drugs", "adjunct", "class", "evidence", "synthesis", "radiotherapy", "concomitant",
        "adjuvant", "recurrent", "disease", "agitation", "associated", "dementia", "symptomatic", "treatment",
        "pseudobulbar", "affect", "sod1", "als", "hypotension", "orthostatic", "neurogenic", "infusion", "device",
        "aided", "other", "dopamine", "agonists", "mao", "comt", "non", "motor", "symptoms", "care", "sodium",
        "hydrochloride", "extended", "release", "extended-release", "adenosine", "antagonists", "norepinephrine",
        "precursor", "protocol", "stupp", "decarboxylase", "intestinal", "gene", "aav9", "sgsh", "hopf"}


def _fda_query(name):
    key = "fda_" + re.sub(r"[^a-z0-9]", "_", name.lower())
    c = cache_get("openfda", key)
    if c is not None:
        return c
    q = '(openfda.generic_name:"%s" OR openfda.brand_name:"%s")' % (name, name)
    url = OPENFDA + "?" + urllib.parse.urlencode({"search": q, "limit": 20})
    years, supp = [], []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=25) as r:
            data = json.loads(r.read().decode("utf-8"))
        for res in data.get("results", []):
            for s in res.get("submissions", []):
                if s.get("submission_status") != "AP" or not s.get("submission_status_date"):
                    continue
                y = int(s["submission_status_date"][:4])
                if s.get("submission_type") == "ORIG":
                    years.append(y)
                elif s.get("submission_class_code") == "EFFICACY":
                    supp.append(y)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return {"error": str(e)}
    except Exception as e:  # network
        return {"error": str(e)}
    out = {"first_approval": min(years) if years else None, "orig_years": sorted(set(years)),
           "indication_years": sorted(set(supp))}
    cache_put("openfda", key, out)
    time.sleep(0.25)
    return out


def candidate_names(treatment_name):
    words = re.findall(r"[A-Za-z][A-Za-z\-]{3,}", treatment_name)
    return [w for w in words if w.lower() not in STOP][:6]


def check_approvals(d):
    out = []
    for i, t in enumerate(d.get("current_treatments") or []):
        for a in t.get("approvals") or []:
            if "FDA" not in str(a.get("agency", "")).upper() or not a.get("year"):
                continue
            found, allyears = {}, set()
            for n in candidate_names(t.get("name", "")):
                r = _fda_query(n)
                if r.get("first_approval"):
                    found[n] = r
                    allyears |= set(r.get("orig_years", [])) | set(r.get("indication_years", []))
            claimed = int(a["year"])
            years_in_status = {int(y) for y in re.findall(r"\b(19\d\d|20\d\d)\b", str(a.get("status", "")))} | {claimed}
            desc = ", ".join("%s first approved %d" % (n, r["first_approval"]) for n, r in sorted(found.items()))
            if not found:
                st, note = "unchecked", "not in Drugs@FDA (device, CBER biologic, or class name)"
            elif years_in_status & allyears:
                hit = sorted(years_in_status & allyears)
                st, note = "verified", "Drugs@FDA has an approval in %s (%s)" % (", ".join(map(str, hit)), desc)
            elif claimed < min(r["first_approval"] for r in found.values()):
                st, note = "unconfirmed", "Drugs@FDA records start later (%s)" % desc
            else:
                st, note = "mismatch", "no Drugs@FDA original or new-indication approval in %d (%s)" % (claimed, desc)
            out.append({"path": "$.current_treatments[%d]" % i, "treatment": t.get("name"), "year": claimed,
                        "status": st, "note": note})
    return out


# ---------------------------------------------------------------- links


def check_link(url):
    key = "link_" + hashlib.sha1(url.encode()).hexdigest()[:16]
    c = cache_get("links", key)
    if c is not None and time.time() - c.get("t", 0) < 7 * 86400:
        return c["status"]
    status = "ok"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; " + UA + ")"})
        with urllib.request.urlopen(req, timeout=15) as r:
            code = r.status
        status = "ok" if code < 400 else "dead"
    except urllib.error.HTTPError as e:
        status = "dead" if e.code in (404, 410) else "blocked"
    except Exception:
        status = "unreachable"
    if status == "dead":
        root = re.match(r"https?://[^/]+/", url + "/").group(0)
        if root.rstrip("/") != url.rstrip("/") and check_link(root) != "ok":
            status = "blocked"
        elif root.rstrip("/") == url.rstrip("/"):
            status = "blocked"
    cache_put("links", key, {"url": url, "status": status, "t": time.time()})
    return status


def collect_links(d):
    urls = set()

    def walk(n, skip=False):
        if isinstance(n, dict):
            if n.get("type") == "url" and str(n.get("id", "")).startswith("http"):
                urls.add(n["id"])
            if isinstance(n.get("url"), str) and n["url"].startswith("http") and not skip:
                urls.add(n["url"])
            for k, v in n.items():
                walk(v, skip or k == "clinical_trials")
        elif isinstance(n, list):
            for v in n:
                walk(v, skip)
    walk(d)
    return sorted(urls)
