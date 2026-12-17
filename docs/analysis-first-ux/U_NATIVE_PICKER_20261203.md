# U — 2026-12-03
Base auto-calib-local f4977e70dd1d326872447d696f24fad61f85a723 (descendant PR108, PR113 merged). PR106 still open; launcher on base uses browser, not pywebview. Avoid editing launcher concurrently. Adapter source/local_native_picker.py, test source/tests/test_local_native_picker.py, test commit 0a1fd7b4dc2e91b4d957e325999bb3197640cfa4. Portable mock tests executed locally: python -m unittest -v, 3 passed in 0.001s. Output contract list of confirmed paths, cancellation empty. No native OS dialog executed. Consumer I: wire adapter into trusted local window bridge after PR106, submit once on confirmed selection, keep fallback; drag/drop and partial retry remain open. No real Q1, no milestone credit. No merge/deploy.

## Follow-up — duplicate selection
Synthetic portable unittest reproduced duplicate Q2 in [Q2,Q1,Q2] (AssertionError, 1 failure); after stable deduplication, 1/1 passed. Source commit fadd52b86e3b4be4723927eb4d9cf8abce68f19d; regression commit 2fb4d20fccc0f298711d728777c55c21d5394396. Output key: ordered unique confirmed paths (lexical equality only). Consumer I: use this contract for native bridge; no OS dialog or real import validated. PR120 remains draft; no launcher edits.


## 2026-12-05 — native drop contract
Source a4ae913610dc3d8e50971f4eeac19a7b831c23a5; regression fa548572c1ef98d60f26e79c4180f014705ed3b6. Portable local copy: python -m unittest -v, 3/3 passed (synthetic Linux paths). Output: ordered unique absolute paths; missing native path raises actionable error. Consumer I: wire only trusted local DOM drop events, after PR106; no launcher changes. Real Windows/macOS drop, automatic submission, partial retry and Q1 not validated. No milestone credit.


## 2026-12-07 — absolute path regression handoff
PR120 HEAD 51a38fdfa1b263257bbaa5b5e2a7684ce81dc255; source ebad5f6a95749e543c326024e2cf09aca2928a1b. Mixed relative/absolute batch rejected atomically; valid order retained. Prior local synthetic run reported 2/2; not rerun in this cycle. GitHub Actions lookup on exact HEAD returned zero runs for both pull_request and push. PR106 remains open and non-mergeable, head c5cdba4c98fe6e6f7c8cef436b6b5b1e5184d4b3. Consumer I: resolve launcher integration with Claude Code, run adapter tests in CI, wire trusted native selection and drop to automatic submission; per-file retry and real Q1 remain unverified. No milestone credit, merge or deployment.


## 2026-12-09 — drop structure handoff
PR120 tested HEAD 6a8debbf353e5a70907f056addbb0e0a53378e19. Local portable copy of fetched adapter and regression: python -m unittest -v test_drop_structure, 3/3 passed, including six malformed payload subcases, ordered valid paths and empty selection. Synthetic Linux only; no OS dialog or Q1. Actions queries pull_request and push both returned zero runs; combined status empty. Consumer I: arrange existing CI coverage for this branch and coordinate trusted bridge wiring with PR106; automatic submit, per-file progress and retry remain unvalidated. No milestone credit, merge or deployment.


## 2026-12-09 — picker response structure
Source 98f348c32c9445fafcd02f974e9cf7e72bd55f60; regression c915b9c303c1632e3641d62040b1d77612b9d73e. Local reconstructed copy of selection function and test: python -m unittest -v, 2/2 passed in 0.003s. Synthetic Linux mock only. Output: ordered confirmed paths or empty cancellation; malformed scalar/mapping raises actionable ValueError. Consumer I: coordinate PR106 trusted bridge and automatic submission; no OS dialog, progress/retry or Q1 validated. No milestone credit, merge or deployment.


## 2026-12-11 — NUL regression handoff
PR120 code HEAD 723289ba9c75e204eb5fa089bf1893c6957d2d55. Prior cycle reported 2/2 portable synthetic tests, not rerun here. Output: ordered confirmed paths; reject entire batch containing NUL. Actions lookup: push 0, pull_request 0 runs. PR106 state open, mergeable false, head c5cdba4c98fe6e6f7c8cef436b6b5b1e5184d4b3. Consumer I: coordinate trusted bridge wiring with Claude Code and CI coverage; automatic submit, per-file progress/retry, native OS and Q1 remain unvalidated. No milestone credit, merge or deployment.

## 2026-12-13 — missing drop payload handoff
Code HEAD 26418eea1d9b534c592a63421a4d3871cc791047; source blob a1f9ab99df2a890800a225caa1dff8482a2c1524. Previous cycle executed 3/3 portable synthetic regression tests (missing transfer/files, empty selection, stable order/deduplication); not rerun in this handoff. Output: actionable ValueError for missing payload, [] only for explicit empty files. Current Actions lookup on exact SHA: zero push and pull_request runs. PR106 remains open/non-mergeable at c5cdba4c98fe6e6f7c8cef436b6b5b1e5184d4b3. Consumer I: resolve launcher conflict with Claude Code, arrange CI and wire trusted bridge; no competing launcher edits. Automatic submission, per-file progress/retry, native OS and Q1 remain unvalidated. No milestone credit or merge/deploy.


## 2026-12-17 — OS error handoff
Source commit 4192523d3292101f87777e73fa729d9d4d5863a2; regression commit 11732ca52c54809261ff3e1c5a2229bf06507e5a. Native OSError now maps to actionable ValueError with original cause; retry preserves ordered paths. Previous local synthetic test reported pass; new committed test not executed in this cycle. Consumer I: run regression CI and coordinate trusted bridge with PR106; no launcher edits, real Q1 or OS dialog validation. No milestone credit or merge/deploy.


## 2026-12-17 — exact regression execution
Tested PR120 HEAD 49750671b993b2f66b77cca81dd999104f9ef718: reconstructed source and committed test from PR diff, verified Git blob prefixes 9afdca764 and e20bca48b. Python unittest -v test_native_oserror: 1/1 passed in 0.001s, checks original cause and ordered retry. Synthetic mock, not native OS. Direct git ls-remote failed: Could not resolve host: github.com; connector read succeeded. Actions push and pull_request: zero runs. Consumer I: arrange CI and trusted bridge integration; no launcher edits, Q1 or milestone credit.
