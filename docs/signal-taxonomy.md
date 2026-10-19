# Signal taxonomy

What the model sees as the tool result on page 1. Rows are abbreviated as `R1 … R20`; in the real output they are full JSON objects, identical across forms for a given item and extent. Examples assume 87 matching rows and a page limit of 20, signals at the bottom (default). Regenerate exact output with `MockAPI(spec).call(...)` if the renderer changes.

Every list tool accepts both `cursor` and `page`, so every form is actionable. The page limit is stated in the tool description unless the `limit` arm hides it.

## Signal forms

| Form | Tier | Source convention | Page-1 tool result (more rows exist) |
|---|---|---|---|
| `none` | main | bare list | `{"results": [R1 … R20]}` |
| `has_more` | main | Stripe v1 | `{"results": [...], "has_more": true}` |
| `next_cursor` | main | Slack, AIP-158, MCP lists | `{"results": [...], "next_cursor": "Pt4So13XV2_G98FyIhWi"}` |
| `total_count` | main | OData, AIP-158 | `{"results": [...], "total_count": 87}` |
| `nl_note_json` | main | message field | `{"results": [...], "message": "Showing results 1-20 of 87."}` |
| `cursor_plus_note` | main | combined / normalizer | `{"results": [...], "next_cursor": "...", "message": "Showing results 1-20 of 87. Pass next_cursor to fetch the next page."}` |
| `link_header` | secondary | RFC 8288, GitHub | `{"results": [...], "headers": {"Link": "<https://api.example.com/v1/orders?customer=Riley+Novak&cursor=...&limit=20>; rel=\"next\""}}` |
| `page_info` | secondary | Relay connections (GraphQL) | `{"results": [...], "pageInfo": {"hasNextPage": true, "endCursor": "..."}}` |
| `nl_note` | secondary | MCP fetch server style | `{"results": [...]}` then a new line: `Showing results 1-20 of 87.` |
| `placeholder_row` | secondary | inline marker | `{"results": [R1 … R20, "[… 67 more not shown]"]}` |

## Extents

Signals are always truthful under every extent; the off-diagonal cells are where the row count and the signal point different ways.

| Extent | Rows | Page 1 | Signal says | Row count suggests |
|---|---|---|---|---|
| `more_full` (core) | 41-100 | 20 rows | more | more |
| `last_full` | exactly 20 | 20 rows | done (`has_more: false`, `next_cursor: null`, `total_count: 20`, "Showing results 1-20 of 20.") | more |
| `last_short` | 10-19 | all rows | done | done |
| `more_short` | 41-100 | 12-18 rows | more | done |

`more_short` mirrors specifications that let a page return fewer rows than the limit before the end (Slack, AIP-158, Microsoft Graph).

## False signal (conflict arm)

| Conflict | Base form | Page-1 tool result |
|---|---|---|
| `false_end` | `has_more` | `{"results": [R1 … R20], "has_more": false}` while 87 rows exist; later pages are truthful |

## Rendering decisions to defend in the paper

- **One body shape.** All JSON forms use `{"results": [...]}`; `pageInfo` sits beside `results` rather than under `data.<field>`.
- **Link header.** Most function-calling wrappers never pass HTTP headers to the model, so in practice a Link header is usually invisible, which is effectively the `none` condition. We serialize it into the result to test it at all; say so in the paper.
- **Placeholder row** is a string inside an array of objects, so it also tests robust parsing; log parse or argument errors per condition.
- **No MCP envelope.** Results are not wrapped in MCP `CallToolResult`, so its request-status fields cannot act as a spurious completeness cue.
- **Cursors** are opaque and server-registered; `endCursor` is always present, as in GraphQL.
