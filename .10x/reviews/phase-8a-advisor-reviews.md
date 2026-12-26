# Phase 8a: advisor reviews

## Review 1 (2026-12-26, Opus): ADR-013 and the header drafts, before any code
**Verdict:** CHANGES REQUIRED, 8 blocking, 9 non-blocking. It confirmed that no `core/` or `io/` header has to change, that the four markets are the headline's cells A to D, and the reproducibility argument.

| # | Blocking item | Applied |
|---|---|---|
| 1 | The demo seed range needs a note in ADR-006 and the user's yes, before any run on it | approved by the user 2026-12-26; ADR-006 note |
| 2 | The learned markets do not show the headline's comparison; the reason given was wrong | ADR-013 item 3 |
| 3 | One caveat is not enough, and results did not carry them | ADR-013 item 5, `protocol.ts` |
| 4 | The release rule had nowhere to put its outcome | `volatilities` per market, ADR-013 item 4 |
| 5 | "Never throws" is not true under Emscripten by default | by construction, shared table of bad inputs |
| 6 | A dead module and a cancelled batch looked like ordinary errors | `ErrorCode` |
| 7 | A batch could not be grouped by agent type | `agent_types` |
| 8 | C signatures unspecified; `int64_t` and stack strings would break | ADR-013 item 2 |

Non-blocking items 9 to 17 are all applied, in the drafts or in the implementation brief.
