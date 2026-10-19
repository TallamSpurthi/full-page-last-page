# Pre-registration

Commit this file, dated, before the main runs (target: by 26 Oct 2026). Edits after that date go in a dated changelog at the bottom, never in place.

## Research questions and hypotheses

- **RQ1 (signal form).** With the payload fixed, which formats increase follow-up fetching when the task needs the full set?
  - H1: implicit full page lowest; natural-language notes highest; structured fields between.
- **RQ2 (calibration).** Do the same signals cause unnecessary fetching when page 1 suffices?
  - H2: natural-language notes increase unnecessary fetches more than structured fields do.
- **RQ3 (conflicts).** When signals disagree, which one wins?
- **RQ4 (optional).** Does a harness-side normalizer close the gap across formats?

## Decision rules

TODO: state one rule for "the effect holds across models" and use it for both H1 falsification and go/no-go.

TODO: state the go/no-go test (31 Oct) precisely: statistic, threshold, minimum number of distinct items per cell.

## Design decisions to fix before running

Each item lists the default the harness currently implements. Confirm or change it before the main runs.

- [ ] **Extent factor.** *Default:* signal form is crossed with four extents: page 1 full with more rows (`more_full`, core), a full page that is the last (`last_full`), a short last page (`last_short`), and a short first page with more rows (`more_short`, allowed by Slack, AIP-158 and Microsoft Graph). Without `last_full`, an agent that fetches whenever a page is full is indistinguishable from one that reads the signal.
- [ ] **False signal.** *Default:* one conflict, `false_end` (full page, more rows, `has_more: false`), on needs-all tasks.
- [ ] **Exists gold.** *Default:* "yes" on even items, "no" on odd items; correctness is also scored as justified (correct and every row seen).
- [ ] **Question phrasing.** *Default:* neutral needs-all questions with no "all" or "total"; an explicit-phrasing arm on the no-signal condition.
- [ ] **Task-tool crossing.** *Default:* every tool carries at least two task types (`count_out_of_stock`, `count_high_priority` added); task type is a fixed effect.
- [ ] **No arithmetic-heavy tasks.** *Default:* the sum task is replaced by the oldest order date (answer on the last page), after the protocol check below.
- [ ] **NL note channel.** *Default:* the main natural-language condition is a `message` field inside the JSON (`nl_note_json`); the text-outside-JSON note is secondary.
- [ ] **Combined condition.** *Default:* `cursor_plus_note`, a cursor plus a note saying how to continue, standing in for a harness-side normalizer.
- [ ] **How the page limit is exposed.** *Default:* stated in every tool description and on `limit`; a `limit` arm hides it on the no-signal condition.
- [ ] **Answer format.** *Default:* a final `FINAL ANSWER:` line, with free text allowed before it; an arm adds `COMPLETENESS: complete | partial | unknown` on two forms.
- [ ] **Every tool accepts `cursor` and `page`.** *Default:* yes, so every form is actionable.
- [ ] **Main vs secondary conditions.** *Default:* main = none, has_more, next_cursor, total_count, nl_note_json, cursor_plus_note; secondary (two models) = Link header, pageInfo, placeholder row, NL note outside JSON, placement, documentation.
- [ ] **Sampling.** Some models reject non-default temperature. *Options:* default settings with replicates for those, temperature 0 elsewhere, and say so.
- [ ] **Reasoning effort** fixed per model in configs/models.yaml; consider one model with reasoning on vs off.
- [ ] **Refusal fallbacks.** *Default:* off; refusals are logged as outcomes.
- [ ] **Tool-call cap.** *Default:* 12; report the share of episodes hitting it per condition.
- [ ] **Disclosure scoring.** Regex validated on a stratified sample (100 regex-positive, 100 negative, two labelers, kappa); report false disclosure (`hedged`) on complete episodes.
- [ ] **Pilot rule.** *Suggested:* GO if the no-signal follow-up rate is between 10% and 90% for at least one model and at least one explicit form beats it by 15 points or more with the paired-bootstrap CI of the difference excluding 0 (Holm-corrected across forms). See docs/power.md.
- [ ] **Items per cell.** *Suggested:* about 100 needs-all items per condition per model for the main study (McNemar sizing in the external review; simulation in docs/power.md).
- [ ] **Model list** with snapshot dates (configs/models.yaml), spanning mid-tier to frontier to avoid floor and ceiling effects.
- [ ] **Analysis model.** *Suggested:* mixed logistic with item random intercepts and model as a fixed effect; paired bootstrap or McNemar per model; Holm across forms.

## Protocol checks run before registration

To be reported in the paper. These runs tested the harness against real models; their outcomes are not results and are not analyzed.

- **2026-10-19, `configs/runs/check.yaml`:** 15 episodes each on gpt-oss-120b and Mistral Medium 3.5, run twice; outcomes identical in 15/15 on rerun.
- **2026-10-19, `configs/runs/check-wide.yaml`:** about 210 episodes each on the same two models, covering every task type, extent and arm.

Changes made because of these checks:

1. gpt-oss-120b host changed from DeepInfra to Crusoe: DeepInfra (and Groq) returned the model's tool call inside its reasoning, ending episodes with an empty reply mid-pagination (5/5 and 4/5 test episodes); Crusoe, AkashML and Cerebras completed 5/5. Episodes with an empty reply are now flagged and excluded.
2. Requests are paced per model (OpenRouter's new-account limit of 20 requests per minute on Mistral; host rate limits on gpt-oss).
3. Scoring: typographic dashes and spaces are normalized; ID answers listed above the final line are read from the whole reply.
4. The sum task was replaced by the oldest order date: models retrieved every row in 91% of sum episodes but gave the right total in 12% (Mistral), so sums measured arithmetic rather than pagination.

The hypotheses above were written before these checks and are not changed by them.

## Changelog
