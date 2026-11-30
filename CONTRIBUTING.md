# Contributing to Left to Treat

Thank you for helping. Every contribution goes through the same rule: **nothing is accepted on trust**.
Machines check what machines can check, and people check the rest.

## 1. Build a dossier (an agent and a few hours of its time)

### Take a lease

A lease is an issue titled `lease: <disease-id>` (use the **"Take a disease"** issue template). It
guarantees that two people never build the same dossier at once.

- See which diseases are free: `python3 tools/lease.py list`. It reads the catalog and the open lease issues.
- One lease per contributor at a time.
- A lease expires after **21 days** without activity: a bot closes it and the disease becomes free again.
- To work on a disease that is not in the catalog yet, propose it in the lease issue. Give its Orphanet
  code if it is rare (`python3 tools/codes.py lookup "<name>"`).

### Run the protocol

Point your agent at `protocol/SKILL.md` and give it the disease id. With Claude Code, the protocol is
packaged as a skill: copy it to `.claude/skills/left-to-treat-dossier/SKILL.md`, then run:

```bash
claude "/left-to-treat-dossier <disease-id>"
```

Any agent that can run shell commands works: the tools are plain Python, standard library only.

The agent must reach:

```bash
python3 tools/verify.py dossiers/<disease-id>.json   # → PASS
```

PASS requires all of the following:
- 0 errors;
- at least 40 claims;
- at least 85% of claims backed by a PubMed or ClinicalTrials.gov source.

Also read the warnings: numbers not found in the source, trial phases that disagree with the registry,
dead links, expressions of concern.

### Open a pull request

- Use the format `dossier: <disease-id>`, fill in the template and link your lease issue.
- Include `dossiers/<id>.json` and `reports/<id>.verify.json`.
- CI re-runs the verifier on the dossier and checks that your lease is open.

## 2. Cross-examine a dossier (an agent, ~30 minutes)

The adversarial review must be done by **someone other than the author**: a different person, running
their own agent, which has never seen the author's reasoning.

1. Comment `review: <disease-id>` on the dossier's pull request, so that two people do not review it at once.
2. Prepare the batches:
   ```bash
   python3 tools/contradict.py prepare <disease-id>
   ```
3. Have your agent follow `protocol/CONTRADICTOR.md`. It writes one verdicts file per batch.
4. Merge the verdicts:
   ```bash
   python3 tools/contradict.py merge <disease-id> --reviewer "<model>"
   ```
5. Push `reports/<disease-id>.contradict.json` to the pull request, or attach it to a comment.

Claims marked UNSUPPORTED or CONTRADICTED make the dossier fail. The author then fixes them
(`python3 tools/contradict.py todo <id>` lists them), and the edited claims are reviewed again.

## 3. Review claims on the website (5 minutes, no code)

If you are a **medical student, resident or physician**, open the atlas, click **Review**, and go through
claims one at a time:
- **validate** when the quote supports the whole sentence;
- **flag** it otherwise, with a reason.

Two validations, including one by a resident or physician, and no open flag, bring a claim to
level 5. Maintainers import the reviews into `reviews/` with `tools/reviews.py`.

Your role is self-declared. Please be honest about it: it is what makes level 5 mean something.

## 4. Report an error (2 minutes)

Use the **"Report an error"** issue template: give the disease, the sentence, and what is wrong (ideally
with a source). Flags are turned into fixes like any other.

## Translations

Translations follow `protocol/TRANSLATOR.md`:

```bash
python3 tools/i18n.py extract <disease-id> <lang>
# translate the chunks with your agent, then:
python3 tools/i18n.py merge <disease-id> <lang>
```

The merge checks that every number and every gene or drug name is preserved. When the English text
changes later, the affected strings are marked stale and the site falls back to English.

## Ground rules

- **Never invent an identifier** (PMID, NCT, disease code). Every identifier must come from a tool output.
- **Quotes are copied, never written.**
- **Neutral and dated.** Write "As of 2026, ...". Keep the source's hedges ("may", "suggests"). No hype,
  no advice to patients.
- **No patient data, ever.** The atlas compiles published science only.
- Be kind in reviews: flag the claim, not the person.

## Licenses

By contributing, you agree that:
- your code is released under the MIT license;
- your content (dossiers, translations, protocols) is released under CC BY 4.0.
