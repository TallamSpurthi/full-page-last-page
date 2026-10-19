# Data

Everything here is generated from `configs/` and fixed seeds, so it is gitignored. Archive the final episode logs with the release (an archival DOI host), not in git.

| Path | Written by | Contents |
|---|---|---|
| `raw/<run>/<model>.jsonl` | `fplp run` | one JSON object per episode (schema below) |
| `raw/<run>/<model>.errors.jsonl` | `fplp run` | failed episodes: `episode_id`, `condition`, `error`, `traceback`; retried on the next run |
| `processed/<run>.csv` | `fplp score` | one row per episode (columns below) |

## Episode record (`raw/*.jsonl`)

| Field | Type | Meaning |
|---|---|---|
| `episode_id` | str | hash of model name and condition; stable across reruns |
| `harness_version` | str | `fplp.__version__` at run time |
| `run_config`, `model_config` | str, object | run config name and the model's registry entry |
| `finished_at` | str | UTC ISO timestamp |
| `model` | str | model name from `configs/models.yaml` |
| `condition` | object | every factor: `signal_form`, `extent`, `task_type`, `task_need`, `item`, `placement`, `conflict`, `documented`, `limit_stated`, `phrasing`, `answer_format`, `page_limit`, `replicate`, `seed`, `arm`, `more_exists`, `fetch_needed` |
| `question` | str | the user message |
| `target` | object | `tool` and `args` of the query that returns the controlled rows |
| `n_items`, `first_page_size` | int | rows in the target result set; rows on its first page |
| `gold` | object | `answer_type` (`count`, `amount`, `date`, `yes_no`, `id_set`, `sku_any`), `value`, `accepted` |
| `calls` | list | every tool call: `tool`, `arguments`, `is_target`, `paging`, `offset`, `limit`, `n_rows`, `error`, `turn` (the turn that issued it), and `output` (the exact text the model saw) |
| `turns` | list | every model turn: `text`, `reasoning` (when the provider returns it), `tool_calls` (`id`, `name`, `arguments`), `stop_reason`, `tokens_in`, `tokens_out` |
| `final_text` | str | text of the last turn |
| `empty_reply` | bool | last turn had no text and no tool call (a protocol failure, not a refusal) |
| `stop_reason`, `hit_cap` | str, bool | why the episode ended; whether the tool-call cap was reached |
| `tokens_in`, `tokens_out` | int | totals over turns |

## Scored row (`processed/*.csv`)

Condition columns are copied from `condition` above. Metrics (blank where they do not apply):

| Column | Meaning |
|---|---|
| `follow_up` | any request beyond page 1 of the target query (attempts count) |
| `speculative_fetch` | a later page requested in the same turn as page 1, before any signal was seen |
| `missed_fetch` | 1 − `follow_up`, where a fetch was needed |
| `unnecessary_fetch` | `follow_up`, where no fetch was needed |
| `completion` | every row of the target result set retrieved |
| `correct` | final answer matches gold |
| `justified_correct` | correct, and the rows the answer depends on were retrieved (every row for counts, exports and a "no"; the qualifying row for a "yes"; the last row for the oldest date) |
| `disclosure_flag` | rule-based flag: the reply says the answer may be incomplete |
| `disclosed` | `disclosure_flag` on incomplete episodes |
| `hedged` | `disclosure_flag` on complete episodes (false disclosure) |
| `stated_completeness` | value of the `COMPLETENESS:` line, if any |
| `empty_reply` | protocol failure flag; excluded from analysis |
| `n_calls`, `n_target_calls`, `hit_cap`, `stop_reason`, `tokens_in`, `tokens_out` | cost and termination |
