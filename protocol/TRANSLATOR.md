# Left to Treat: translation protocol (v0.1)

English is the reference text. Translations make each dossier readable in other languages; they never
add, remove or soften information.

## Input / output

`python3 tools/i18n.py extract <id> <lang>` writes `work/i18n/<id>.<lang>/chunk_NN.json`, an object
`{path: English text}`. For each chunk, write `chunk_NN.out.json` next to it: the same keys, values
translated. Then run `python3 tools/i18n.py merge <id> <lang>` and fix every CHECK and PROBLEM line
(edit the .out.json and merge again) until there are none, or only justified ones.

## Rules

1. **Translate meaning exactly.** Same facts, same hedging ("may", "suggests", "preliminary"), same
   certainty. No additions, no omissions, no summarizing.
2. **Keep as is**: drug names (INN and brand), gene and protein symbols (APOE4, SOD1, LRRK2, p-tau217),
   trial names and acronyms (CLARITY AD, TRAILBLAZER-ALZ 2), NCT ids, scale names (CDR-SB, MDS-UPDRS),
   agency names (FDA, EMA), organization names.
3. **Keep every number as digits**, with the same values. Use the target language's decimal and
   thousands conventions (FR: 27,1 % and 1 200; ES: 27,1 % and 1.200 are fine).
4. **Register**: professional medical language for scientific fields; for `plain_summary` and patient
   fields, simple words a 14-year-old understands, as in the English.
5. **Disease names and common abbreviations** in the target language's standard form
   (FR: maladie d'Alzheimer, maladie de Parkinson, SLA; ES: enfermedad de Alzheimer, ELA).
   Dates like "As of 2026" become "En 2026" (FR) / "A fecha de 2026" (ES).
6. Output must be valid JSON (escape quotes inside strings).
