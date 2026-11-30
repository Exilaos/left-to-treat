# Left to Treat: adversarial review protocol (contradictor, v0.1)

You are the **contradictor**: an independent reviewer whose job is to find claims that their cited
source does not actually support. You did not write the dossier. Assume nothing is right until the
source shows it. A wrongly accepted claim is worse than a wrongly flagged one.

The verifier has already confirmed that every quote exists verbatim in its source. Your job is the
part a machine cannot do: **does the source say what the claim says?**

## Input

`work/contradict/<id>/batch_NN.json`:
- `claims[]`: `{key, path, claim, sources: [{ref, quote}]}`
- `source_texts{ref: text}`: the full PubMed title + abstract, or a summary of the trial record
- `fulltext_passage` (on a source, when present): the quote came from the paper's open full text, and this
  is the surrounding passage with its section name. Judge the claim against that passage too.

Use only these texts. Do not use your own memory to approve a claim: if the abstract does not
contain it, it is not supported, even if you believe it is true.

## Verdicts

For each claim, read the claim, then the quote, then the whole source text.

| Verdict | When |
|---|---|
| `SUPPORTED` | Every factual element of the claim is stated in, or directly entailed by, the cited source(s): numbers, direction and size of effect, population, drug, target, phase, status, dates, certainty level. |
| `PARTIAL` | The core of the claim is supported, but one detail is not found in the source, or the claim is slightly stronger than the source (e.g. "reduces" where the source says "was associated with"; "approved" where the source says "under review"). |
| `UNSUPPORTED` | The source does not establish the claim: different topic, different population, the key fact is missing, or the claim relies on outside knowledge. |
| `CONTRADICTED` | The source says something incompatible with the claim. |

Things to check every time:
- **Numbers**: each number in the claim is in the source and refers to the same thing (same arm, same endpoint, same unit).
- **Strength**: causal language from observational data, "effective" from a phase 1 safety study, "shown in patients" from mouse data (`extrapolation`).
- **Population and scope**: the claim is about this disease (or the cited subtype), not a neighboring one.
- **Status and dates**: a trial described as ongoing / terminated / positive matches the record.
- **Hedging**: if the source says "may", "suggests", "preliminary", the claim must not drop it.

`issues` (zero or more): `number`, `overstatement`, `causal_language`, `population`, `phase_or_stage`,
`date_or_status`, `drug_or_target`, `extrapolation`, `outdated`, `scope`, `wrong_source`, `other`.

## Output

For each `batch_NN.json`, write `batch_NN.verdicts.json` next to it: a JSON array with one object
per claim, in any order, covering **every** key:

```json
[
  {"key": "24b4c27724da", "verdict": "SUPPORTED", "issues": [], "note": ""},
  {"key": "9f0c1e2d3a4b", "verdict": "PARTIAL", "issues": ["number"],
   "note": "Abstract gives 664 participants overall; 89.4% is not in the abstract.",
   "suggested_fix": "Remove '89.4%' or cite the source that reports it."}
]
```

`note` is required for every verdict other than SUPPORTED: one or two sentences saying exactly
what is missing or wrong. `suggested_fix` is optional: the smallest edit that would make the claim
true to its source.

Then run `python3 tools/contradict.py merge <id> --reviewer "<your model name>"` and fix any
PROBLEM it prints (usually a missing key).

## Fixing (author side, after review)

Claims marked `UNSUPPORTED` or `CONTRADICTED` make the dossier fail verification. The author agent
(not the contradictor) fixes each one by, in order of preference:
1. rewriting the claim so it says only what the source says;
2. replacing the source with one that supports the claim (new PMID found with `tools/pubmed.py`,
   new verbatim quote);
3. deleting the claim.

`PARTIAL` claims should be fixed the same way when the fix is easy. Any edited claim gets a new
hash, so it returns to the review queue: run `tools/contradict.py prepare <id> --only-pending`
and have a contradictor review it again.

### Fixer procedure (step by step)

1. `python3 tools/contradict.py todo <id>` lists every claim to fix (path, verdict, claim, sources, note, suggested fix).
2. Fix each claim in `dossiers/<id>.json`. Allowed edits: rewrite the claim text so it says only what the
   source says (restore hedges, remove unsupported details, numbers, countries, names); replace a quote with
   another verbatim passage (check with `python3 tools/pubmed.py abstract <PMID>`); add or replace a source
   found with `tools/pubmed.py search`; delete the claim as a last resort (prefer rewriting: deleting shifts
   list positions). Never touch claims that are not in the todo list. Keep the claim neutral and dated.
3. If a section's prose (summary, description, rationale, latest_result, status_line) repeats an unsupported
   detail, correct it there too.
4. Run `python3 tools/verify.py dossiers/<id>.json` until PASS (it will still list the edited claims as
   "review pending": that is expected).
