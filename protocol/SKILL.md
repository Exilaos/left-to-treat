---
name: left-to-treat-dossier
description: Build or update one Left to Treat disease dossier, a systematic, fully sourced map of the current science, approved treatments, therapeutic pipeline, active trials, failures, repurposing hypotheses, research landscape, open questions and patient resources for one disease without an effective treatment. Use when asked to "take a disease", "build the dossier for X", "update the Left to Treat page of X", or when an agent takes a lease on a catalog entry.
---

# Left to Treat: disease dossier protocol (v0.2)

Left to Treat is an open, international atlas of diseases that still have no effective treatment.
Each disease is one entry in the catalog (`catalog/catalog.json`). Contributors' agents take an entry,
follow this protocol, and submit one JSON dossier. A verifier (`tools/verify.py`) decides whether
the dossier is accepted: **every factual claim must carry a source, and PubMed quotes must appear
verbatim in the cited abstract.** Humans (physicians, residents, students) then review accepted dossiers.

You are writing for three audiences at once: researchers (precision, completeness), physicians
(clinical relevance), and patients and families (a clear plain-language layer). Language: **English**.

## Hard rules

1. **No claim without a source.** A claim is one factual statement: `{"text": ..., "sources": [...]}`.
2. **Quotes are copied, never written.** For a `pmid` source, `quote` is a verbatim passage from the
   PubMed title or abstract (`python3 tools/pubmed.py abstract <PMID>`) or from the paper's open full
   text (`python3 tools/fulltext.py show <PMID>`). Prefer the full text for precise results (numbers,
   subgroups, adverse events, limitations): the verifier checks quotes against both.
   You may join two fragments of the same abstract with `...`. Never paraphrase inside `quote`.
3. **Never invent identifiers.** Every PMID and NCT id must come from a tool output you actually saw.
4. **Prefer recent high-level evidence**: reviews and trials from the last 5 years, landmark papers
   for established facts, primary trial publications for trial results.
5. **Neutral and dated.** Write "As of 2025, ..." for anything that moves. State uncertainty plainly.
   No hype ("breakthrough", "cure"), no advice to patients. Repurposing items are research hypotheses.
6. **URL sources** (`type: "url"`) are allowed for regulators (FDA, EMA, PMDA), patient organizations,
   reference networks and company announcements, but they count as not machine-verified.
   At least 85% of claims must have a `pmid` or `nct` source.
7. **Stay in scope.** One disease (or the subtype named in the catalog). If a section has no
   content (e.g. no approved treatment), say so in a sourced claim rather than leaving it empty.

## Tools (run from the project root)

```bash
python3 tools/pubmed.py search "<query>" --max 20 [--reviews] [--since 2021]
python3 tools/pubmed.py abstract <PMID> [<PMID> ...]
python3 tools/fulltext.py show <PMID> [--section results]   # open-access full text, by section
python3 tools/fulltext.py find <PMID> "<words>"             # passages of the full text containing these words
python3 tools/trials.py active "<condition>" --max 40 --out /tmp/<id>_trials.json
python3 tools/trials.py show <NCT>
python3 tools/codes.py lookup "<disease name>"     # ORPHA / MONDO codes (never guess a code)
python3 tools/codes.py show <ORPHA>                # ICD-10, ICD-11, OMIM, MONDO cross-references
python3 tools/verify.py dossiers/<id>.json
python3 tools/contradict.py prepare|merge|todo <id>  # adversarial review (protocol/CONTRADICTOR.md)
python3 tools/i18n.py extract|merge <id> <lang>      # translations (protocol/TRANSLATOR.md)
```

PubMed allows about 3 requests per second: work in batches (`abstract` takes many PMIDs at once).
Abstracts and trial records are cached under `.cache/`, which is also what the verifier reads.

## Procedure

### Step 0: Scope
Read the catalog entry. Note the preferred name, synonyms, subtype boundaries and category
(`rare` = prevalence below 5 per 10,000 in the EU; otherwise `common`).

### Step 1: Literature sweep
Run at least these searches (adapt the disease term, use MeSH or [tiab]):
- recent reviews: `"<disease>" --reviews --since <current year - 4>`
- treatment and pipeline: `"<disease>" AND (therapy OR treatment OR clinical trial)` with `--reviews`
- mechanisms: `"<disease>" AND (pathogenesis OR mechanism OR pathophysiology)` with `--reviews`
- epidemiology: `"<disease>" AND (prevalence OR incidence OR epidemiology)`
- failures: `"<disease>" AND (phase 2 OR phase 3) AND (randomized) AND (placebo)`
- biomarkers: `"<disease>" AND biomarker`
- repurposing: `"<disease>" AND (repurposing OR repositioning OR drug screen)`
Fetch abstracts of the 30 to 80 most relevant PMIDs. Record every query in `quality.queries`.
For the key papers (trials, meta-analyses, natural-history studies), also read the open full text when
it exists (`tools/fulltext.py show`): the results, effect sizes, limitations and conflicts of interest are
there, not in the abstract. About 60% of recent cited papers have one.

### Step 2: Identity
`identity.codes` (ORPHA, OMIM, ICD-11, MONDO): take them from `tools/codes.py` (Orphanet lists the
ICD-11 and OMIM cross-references); use null when unknown, never guess. The verifier cross-checks every code. Then
sourced claims for `epidemiology`, `genetics`, `clinical_course` (onset, progression, survival),
`diagnosis` (how it is diagnosed, key tests), and `unmet_need` (why current care is insufficient).

### Step 3: Mechanisms
3 to 8 entries. Each: `name`, `description` (2 to 4 sentences), `evidence`
(`established` | `strong` | `emerging` | `hypothetical`), `claims`.

### Step 4: Current treatments
Everything approved or standard of care, including symptomatic and supportive care.
Each: `name`, `category` (`disease-modifying` | `symptomatic` | `supportive`),
`approvals` (`[{"agency": "FDA", "status": "approved", "year": 2023}]`, empty if none),
`summary` (what it does and how much), `claims`.

### Step 5: Active clinical trials (automatic)
Run `tools/trials.py active "<condition>" --max 40 --out ...` and paste the JSON object into
`clinical_trials`, adding `"retrieved": "<YYYY-MM-DD>"`. Use the condition name as registered on
ClinicalTrials.gov; if the main term misses trials, run a synonym and merge without duplicates.
Do not edit trial fields by hand.

### Step 6: Therapeutic pipeline
The map of avenues being pursued, grouped by approach (e.g. "Anti-tau antibodies", "Huntingtin-lowering
ASOs", "Gene therapy"). 3 to 15 entries. Each: `approach`, `target`, `modality`
(small molecule, antibody, ASO, siRNA, gene therapy, gene editing, cell therapy, vaccine, device, other),
`candidates` (`[{"name", "sponsor", "stage"}]`, stage = preclinical | phase 1 | phase 2 | phase 3 |
filed | approved | discontinued), `rationale`, `latest_result`, `claims`.

### Step 7: Failures
What was tried and did not work, and what was learned. 1 to 12 entries. Each: `intervention`,
`target`, `phase`, `year`, `outcome`, `lesson`, `claims`. Failures are first-class information.

### Step 8: Repurposing hypotheses
Already-approved drugs with a published rationale for this disease. Each: `drug`, `approved_for`,
`rationale`, `evidence_stage` (in silico | preclinical | case reports | observational | clinical trial),
`claims`. Empty list allowed only if a search found nothing; then add a quality gap.

### Step 9: Research landscape
`biomarkers`, `models` (cell, animal, organoid), `cohorts_registries` (natural history studies,
registries, biobanks), `consortia_funders`: each a list of claims.

### Step 10: Open questions
3 to 8 entries: `question`, `why_it_matters`, `claims` (a source showing the question is open).

### Step 11: For patients
`plain_summary` (5 to 8 sentences, reading age ~14, no jargon, what the disease is, what exists today,
what research is trying), `organizations` (`[{"name", "scope", "url"}]`, international first, then
major national ones), `care_networks` (e.g. European Reference Networks, national centers),
`finding_trials` (how to search, with the registry links). Add the disclaimer sentence:
"This page summarizes research and is not medical advice."

### Step 12: Overview and quality
`overview.summary` (3 to 5 sentences for a scientist), `overview.status_line` (one sentence: approved
disease-modifying options, number of active interventional trials, most advanced avenue),
`overview.claims`. `quality`: `literature_searched_until`, `queries`, `known_gaps`, `confidence`.

### Step 13: Verify, fix, repeat
Run `python3 tools/verify.py dossiers/<id>.json`. Fix every error (usually a quote that is not
verbatim: re-copy it from the abstract output). Repeat until PASS. A dossier that does not pass
is not submitted. Also read the warnings: numbers not found in the cited source, trial phase/status
disagreeing with the registry, FDA years that Drugs@FDA does not confirm, dead links, expressions of
concern on cited papers. Fix them unless you can justify them.

Every number in a claim (percentages, sample sizes, hazard ratios, years) must appear in the cited
quote, or at least in the cited abstract. Do not put trial acronyms, countries or "first/largest/pivotal"
in a claim unless the source says so. Keep the source's hedges ("may", "suggests", "associated with").

### Step 14: Adversarial review (by another agent)
A different agent, with no access to your reasoning, follows `protocol/CONTRADICTOR.md`: it judges
each claim against the full source text (SUPPORTED / PARTIAL / UNSUPPORTED / CONTRADICTED). UNSUPPORTED
or CONTRADICTED claims make the dossier fail. The author fixes the flagged claims (`contradict.py todo`),
then the edited claims are reviewed again.

## Trust levels

Each claim gets a level, shown on the site as a colored dot:
0 web source only · 1 quote failed · 2 verbatim quote · 3 numbers checked · 4 cross-examined by a second
agent · 5 validated by the community (>= 2 human reviewers including a resident or physician, no open flag; collected on the site, imported with `tools/reviews.py import`).

## Output skeleton

```json
{
  "schema_version": "0.2",
  "id": "huntingtons-disease",
  "name": "Huntington's disease",
  "synonyms": ["Huntington disease", "Huntington's chorea"],
  "category": "rare",
  "therapeutic_area": "Neurology",
  "last_updated": "2026-11-30",
  "contributors": [{"agent": "claude-code", "model": "<model>", "date": "2026-11-30"}],
  "overview": {"summary": "...", "status_line": "...", "claims": []},
  "identity": {"codes": {"orpha": "399", "omim": ["143100"], "icd11": "8A01.10", "mondo": null},
               "epidemiology": [], "genetics": [], "clinical_course": [], "diagnosis": [], "unmet_need": []},
  "mechanisms": [], "current_treatments": [], "pipeline": [], "clinical_trials": {},
  "failures": [], "repurposing": [],
  "research_landscape": {"biomarkers": [], "models": [], "cohorts_registries": [], "consortia_funders": []},
  "open_questions": [],
  "for_patients": {"plain_summary": "...", "organizations": [], "care_networks": [], "finding_trials": "..."},
  "quality": {"literature_searched_until": "2026-11-30", "queries": [], "known_gaps": [], "confidence": "medium"}
}
```

A claim:

```json
{"text": "HD is caused by a CAG repeat expansion in HTT.",
 "sources": [{"type": "pmid", "id": "12345678", "quote": "caused by an expanded CAG repeat in the huntingtin gene"}]}
```

Target size: 60 to 150 claims for a rare disease, more for a large common disease.
