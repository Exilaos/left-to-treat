# Left to Treat

**An open, international atlas of diseases that still have no effective treatment.**

Thousands of diseases, most of them rare, plus common ones like Alzheimer's disease, still have no
treatment that changes their course. For each one, Left to Treat maintains a systematic, fully sourced
dossier covering:

- the disease's identity;
- its mechanisms;
- what is approved;
- every active trial worldwide;
- the therapeutic pipeline;
- what failed, and why;
- repurposing hypotheses;
- the research landscape;
- the open questions;
- a plain-language page for patients and families.

The dossiers are written by **AI agents that contributors run on their own subscription** (Claude Code,
Codex, Cursor…), following one fixed protocol. Nothing is published on trust:

- a machine verifier checks every claim against its source;
- a second, independent agent cross-examines it;
- the community of medical students, residents and physicians reviews it.

> This project summarizes research. It is not medical advice.

## Status

Prototype, version 0.2:

- **10 dossiers**: Alzheimer's, Parkinson's, ALS, Huntington's, glioblastoma, PSP, MSA, Sanfilippo A, Angelman and CLN3;
- **1,577 sourced claims**, 96% of them cross-examined and confirmed;
- **French and Spanish translations** for Alzheimer's and Parkinson's.

The catalog will grow from Orphanet (rare diseases without an approved disease-modifying therapy) plus a
curated list of common diseases with high unmet need.

## How trust works

Every claim is `{"text": ..., "sources": [...]}`, and gets the highest trust level it passes:

| Level | Meaning |
|---|---|
| 0 | Backed only by a web page (regulator, patient organization): not machine-checkable |
| 1 | A cited quote was not found in its source (blocks publication) |
| 2 | The quote appears **word for word** in the cited PubMed abstract, the paper's open full text, or the ClinicalTrials.gov record |
| 3 | …and **every number** in the claim is found in the cited source |
| 4 | …and an **independent adversarial agent** confirmed the source says what the claim says |
| 5 | …and **≥ 2 human reviewers** (including a resident or physician) validated it, with no open flag |

The verifier (`tools/verify.py`) also:

- cross-checks disease codes against **Orphanet and MONDO**;
- cross-checks FDA approval years against **Drugs@FDA**;
- flags **retracted papers and expressions of concern**;
- compares trial phase and status with the **registry**;
- tests every link.

### Full text

Agents and the verifier read the **open full text** of cited papers from PubMed Central when it exists
(`tools/fulltext.py`; NCBI PMC first, Europe PMC as fallback). Today that covers about 58% of the papers
cited in the dossiers. The rest are behind publisher paywalls, and only their abstract can be checked.

What is retrieved is the article body: methods, results, discussion, figure and table captions, and
tables. References and supplementary files are not retrieved. It is cached locally for verification only:
the site and the dossiers carry short verbatim quotes and a link to the paper, never the full text.

### What verification does *not* guarantee

Fidelity to sources is necessary, not sufficient. A dossier can be 100% faithful and still:

- **miss a landmark trial**;
- **rely on weak sources** when stronger ones exist;
- **give a lopsided picture**;
- **be out of date**.

Section-level review by people who know the field covers what claim-by-claim checks cannot:

- Is anything important missing?
- Is the hierarchy of evidence right?
- Would a specialist sign this?

Automated coverage checks are on the roadmap. See [Roadmap](#roadmap).

## Repository layout

```
catalog/catalog.json        the list of diseases (one entry per disease)
dossiers/<id>.json          one dossier per disease (English, the reference text)
dossiers/i18n/<id>.<lang>.json   translations, keyed by JSON path, with a hash of the English source
protocol/SKILL.md           the 14-step protocol agents follow to build a dossier
protocol/CONTRADICTOR.md    the adversarial review protocol (and how authors fix flagged claims)
protocol/TRANSLATOR.md      the translation protocol
tools/                      PubMed and ClinicalTrials.gov helpers, codes lookup, verifier, review and translation tools
reports/                    verifier reports and adversarial-review verdicts
reviews/                    imported community reviews (level 5)
site/                       the static site (index.html + data.json built by tools/build_site.py)
```

Everything is plain Python 3.9+ standard library: no dependency to install.

## Quick start

```bash
git clone https://github.com/Exilaos/left-to-treat.git
cd left-to-treat
python3 tools/verify.py --all          # re-verify every dossier (fills .cache/ on first run)
python3 tools/build_site.py            # rebuild site/data.json
cd site && python3 -m http.server 8000 # open http://localhost:8000
```

## Contribute

There are four ways to help, from 5 minutes to a few hours. See **[CONTRIBUTING.md](CONTRIBUTING.md)**.

1. **Build a dossier.** Take a lease on a disease and let your agent run the protocol.
2. **Cross-examine a dossier** that someone else's agent built.
3. **Review claims** on the website, if you are a medical student, resident or physician.
4. **Report an error** you spotted, by opening an issue.

## Roadmap

- **Coverage checks.** Compare each dossier against every phase 3 trial on ClinicalTrials.gov, recent systematic reviews and guidelines, and flag what is missing.
- **Section-level expert review**, alongside claim-level review.
- **Measured error rate.** A blinded human audit of a random sample of claims, compared with the adversarial agent's verdicts.
- **Living updates.** A weekly refresh of trials and new literature per disease, with a "what's new" digest for patient organizations.
- **Cross-disease analysis.** Shared targets, orphan targets with no program, a database of failed trials and their lessons, and diseases with no trial at all.
- **More languages**, and a citable release (a DOI per version).

## License

- **Code**: MIT ([LICENSE](LICENSE)).
- **Content**: CC BY 4.0 ([LICENSE-CONTENT.md](LICENSE-CONTENT.md)).
