"""Shared helpers for Left to Treat tools (stdlib only, Python 3.9+)."""
import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, ".cache")
UA = "LeftToTreat/0.1 (open research prototype)"
NCBI = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
CTGOV = "https://clinicaltrials.gov/api/v2/"


def http_get(url, params=None, retries=5, timeout=30):
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params, doseq=True)
    delay = 1.0
    last = None
    for _ in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 404:
                return None
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(delay)
                delay *= 2
                continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = e
            time.sleep(delay)
            delay *= 2
    raise RuntimeError("GET failed after retries: %s (%s)" % (url, last))


def cache_get(kind, key):
    p = os.path.join(CACHE, kind, re.sub(r"[^A-Za-z0-9_.-]", "_", key) + ".json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return None


def cache_put(kind, key, value):
    d = os.path.join(CACHE, kind)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, re.sub(r"[^A-Za-z0-9_.-]", "_", key) + ".json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False)


_TRANS = {
    "‘": "'", "’": "'", "“": '"', "”": '"', "′": "'",
    "–": "-", "—": "-", "−": "-", "‐": "-", "‑": "-",
    " ": " ", " ": " ", " ": " ", "·": ".",
}


def norm(text):
    """Normalise text for verbatim-quote matching."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text)
    t = "".join(_TRANS.get(c, c) for c in t)
    t = t.lower()
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def quote_in(quote, haystack):
    """True if every '...'-separated fragment of quote appears in order in haystack."""
    h = norm(haystack)
    frags = [norm(f).strip(" .,;:") for f in re.split(r"\.\.\.|…|\[\.\.\.\]", quote)]
    frags = [f for f in frags if f]
    if not frags:
        return False
    pos = 0
    for f in frags:
        i = h.find(f, pos)
        if i < 0:
            return False
        pos = i + len(f)
    return True
