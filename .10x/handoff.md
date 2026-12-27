# Current Handoff

> Each session overwrites "Current Handoff". Earlier handoffs are kept in the History section.

## From: Orchestrator (Opus), Phase 8b session → To: next session
**Date:** 2026-12-26
**Phase:** 8b (the demo page) is approved, merged and live at https://jesse-h-wang.vercel.app/play/equilibrium/. All planned phases are built.

### Where things stand
- **Read first:** `.10x/reviews/phase-8b-walkthrough.md`.
- **The page:** `RevisedPortfolioWebsite`, on `main` (merge 7879962). Its own `.10x/handoff.md` has the site's side.
- Checked on the preview and on the live site (portfolio merge 7879962): one policy on every page and file, `wasm-unsafe-eval` only under `/engines/equilibrium/`, `application/wasm`, 404 for missing URLs, and the `.wasm` SHA-256 915d2dbd...4d17. On the live site the learned, selective market and a 200-market batch ran in Chromium at desktop and phone size with no errors.
- **Not tested:** Firefox, Safari, a real phone, a screen reader.
- **These notes:** branch `phase-8b`, approved and merged to `master` on 2026-12-26.

### Next steps, in order
1. No phase is left. Optional: try the page in Firefox, Safari, on a real phone and with a screen reader.
2. The portfolio has one unpushed notes commit (5f716bb, branch `feature/equilibrium-demo`). It goes out with the next site update.

### Rules that still apply
- The headline test and the grid are run once. No rerun, no retuning, no new test seeds.
- A new `.wasm` needs its release check, run once, and the golden test before it is copied.
- Every statement of cell D's result says that its market failed its spread check on 200 seeds and passed one approved repeat on 1,000. The page shows every caveat it receives.

### Confirm with the user before doing
- Any merge to `master`. Any push, merge or deploy in `RevisedPortfolioWebsite`.

## Handoff History

### Orchestrator (Opus), Phase 8a session → To: Phase 8b session (full text, 2026-12-26)
**Date:** 2026-12-26
**Phase:** 8a (demo bindings) is complete on branch `phase-8a-wasm`. It waits for the user's approval and merge.

#### Where things stand
- **Read first:** `.10x/reviews/phase-8a-walkthrough.md` (section 6 is written for 8b), ADR-013, and spec 4.12.
- **What 8b takes:** the files in `web/dist`, made by `npm run dist` after the `web` preset is built. `DemoClient` in `client.js` is the page's whole interface; its types are in `protocol.d.ts`.
- **Not tested yet:** anything in a real browser, including worker loading and the Content-Security-Policy.

#### Next steps, in order
1. User's approval of 8a and the merge to master, if not done.
2. Phase 8b, the page in `RevisedPortfolioWebsite`, only after the user confirms.

#### Rules that still apply
- The headline test and the grid are run once. No rerun, no retuning, no new test seeds.
- The release check is run once per shipped `.wasm`. Demo seeds are 100,000-999,999 and are never used for a reported result.
- Every statement of cell D's result says that its market failed its spread check on 200 seeds and passed one approved repeat on 1,000. The page shows every caveat it receives.
- `web/test/golden_summary.json` changes only with a reason in the commit message.

#### Confirm with the user before doing
- Any merge to `master`. Any change to `RevisedPortfolioWebsite`, and deploying.

### Orchestrator (Opus), Phase 7 session → To: Phase 8 session (full text, 2026-12-26)
**Date:** 2026-12-26
**Phase:** 7 (packaging), approved and merged to master (user, 2026-12-26).

#### Where things stand
- **README, `docs/writeup.md` and the MIT license are complete**, with the Phase 6 results filled in. The advisor checked every number against the reports: no wrong figure, 7 wording items, all applied.
- **CI is green again.** The repo is public since 2026-12-26 (user), and run 51993766149 on `phase-7-docs` passed all 7 jobs, Clang with ASan and WebAssembly included. Its code equals master's, so the run owed since 3724fca is done.
- **Charts:** five are committed in `docs/figures/` (user, 2026-12-26): `seat_swap` (README and write-up), `pnl_hist_A`, `pnl_hist_C`, `spread_n`, `regret` (write-up). They are copies of the files in `phase6_charts`.

#### Next steps, in order
1. Phase 8, the demo.

#### Rules that still apply
- The headline test and the grid are run once. No rerun, no retuning, no new test seeds.
- Every statement of cell D's result says that its market failed its spread check on 200 seeds and passed one approved repeat on 1,000.
- Raw outputs are gitignored in the main checkout's `data/sim_results/`; the 12 charts are in `phase6_charts`.

#### Confirm with the user before doing
- Any later merge to `master`. Any change to `RevisedPortfolioWebsite`, and deploying (Phase 8).

### Orchestrator (Opus), Phase 6 session → To: Phase 7 session (full text, 2026-12-26)
**Date:** 2026-12-26
**Phase:** Phases 5 and 6 are approved and merged to master (user, 2026-12-26), without a CI run.

#### Where things stand
- **Read first:** `.10x/reviews/phase-6-walkthrough.md`. It has the headline result, the grid, the wrong predictions, the limits, and what must be said with each number.
- **Headline test** (once, seeds 1,000,000-1,039,699; report `.10x/sanity/phase-6-headline-report.md`): the adaptive maker earned more than the best fixed width against fixed-spread makers and less against learned dealers, in both markets. Test seeds are spent and closed.
- **Sensitivity grid** (once, seeds 3,900-4,099; report `.10x/sanity/phase-6-grid-report.md`): more in E in all 12 cells. The volatility 2 gap was cleared by the advisor.
- **Reviews:** advisor on the grid and walkthrough, 8 blocking text items, applied. Final reviewer on the branch, no blocking finding; the small ones are fixed except the missing CI run.
- **Raw outputs** (gitignored, main checkout, `data/sim_results/`): `phase6_headline`, `phase6_headline_analysis`, `phase6_grid`, `phase6_charts` (12 PNGs), and the earlier `phase6_*`. The grid's per-seed `summary.csv` files are only on `home`, in `C:\eqb\g6_out\grid`.

#### Checks
- **CI:** no run since 3724fca, because the GitHub Actions minutes are used up. After it only one C++ file changed, `tests/apps/test_seed_manifest.cpp`. Local results on 2026-12-26: GCC release 648 of 648, MSVC 648 of 648, Python 1,995 passed and 3 skipped, plus one chart test added afterwards (that file: 28 passed), ruff clean.
- Clang with ASan and the WebAssembly job run only on CI.

#### Next steps, in order
1. One CI run on master once GitHub Actions minutes are back. Fix what it finds.
2. **Phase 7** on branch `phase-7-docs` (worktree of the same name; merge master into it first): draft README, `docs/writeup.md` and the license exist, with every Phase 6 result marked pending. Fill them from the walkthrough, keep its caveats (cell D's failed check, one learning run, seat 4), and choose which charts to commit.
3. Phase 8, the demo.

#### Rules that still apply
- The headline test and the grid are run once. No rerun, no retuning, no new test seeds.
- Every statement of cell D's result says that its market failed its spread check on 200 seeds and passed one approved repeat on 1,000.
- GitHub Actions minutes: run checks locally, push rarely, mark docs-only commits `[skip ci]`.
- **Long jobs on `home`:** start with `Invoke-CimMethod Win32_Process Create` over SSH, which survives the session. Its `prism` processes belong to the user.
- **Codex on this laptop:** its Windows sandbox cannot open files. Inline the source and pass it on stdin.

#### Confirm with the user before doing
- Any later merge to `master`. Making the repo public (Phase 7). Any change to `RevisedPortfolioWebsite`, and deploying (Phase 8).


### Orchestrator (Opus), Phase 4c session 2 → Phase 5 and 6 sessions (full text, updated until 2026-12-26 01:50)
**Date:** 2026-12-24
**Phase:** 4c is merged to master and Phase 5 is approved. Work is in **Phase 6**, on branch `phase-5` (not merged). Updated 2026-12-26 01:30. **The headline test is run and read** (last entry of decisions.md; report `.10x/sanity/phase-6-headline-report.md`): the adaptive maker earned more than the best fixed width against fixed-spread makers, less against learned dealers, in both markets. The test seeds are spent and closed. **The sensitivity grid runs on the `home` laptop** since 2026-12-26 01:50 (home's clock), detached, code fb3d08f in `C:\eqb\g6`, runner of build 19d4d6c; outputs in `C:\eqb\g6_out` (`progress.log`, `run.log`, `analyze.log`, `report.md`, `report.json`, `grid\reduced`). Its predictions are committed in `.10x/sanity/phase-6-grid-plan.md`. One run only; if it crashed, the unread run is rerun whole. **Next:** check `progress.log` (both exits 0), copy `report.md`, `report.json` and `grid\reduced` to `data/sim_results/phase6_grid`, compare hashes, check the predictions, then final charts, final-reviewer, one green CI run, then ask the user about merging. The older selective-learning status below is history.

#### Where things stand
- **4c:** branch `phase-4c` (= `phase-4c-analysis`). The user approved the merge to master on 2026-12-24. Result: `.10x/reviews/phase-4c-walkthrough.md`, report `.10x/sanity/phase-4c-attempt1-report.md`, reviews `.10x/reviews/phase-4c-advisor-reviews.md` (advisor: PASS stands; final-reviewer: no blocking code finding).
- **Learned mixes:** `configs/phase4c/mixes/{FF,N4,N2,N1}.json`, byte-identical to the learning runs' `final.json`. Hashes (fnv1a64) FF 3938d15abf3647dc, N4 051e60ee13a24f8d, N2 701361ecda627385, N1 8af4c57931470020.
- **Raw outputs** (gitignored, main checkout, `data/sim_results/`): `phase4c_learn`, `phase4c_learning_analysis`, `phase4c_attempt1`, `phase4c_attempt1_analysis`.
- **`phase-5` branch:** Phase 5 (approved); the "selective" informed market (ADR-012); the Phase 6 headline plan `.10x/sanity/phase-6-headline-plan.md` and its tool; `phase6_check` (equilibrium check of the selective N = 4 run); the sensitivity grid's plan, tool and 24 configs (runs only after the headline is read; its predictions come first); the seven charts (`charts.py`).
- **Selective learning** (ADR-012) on the `home` laptop, `C:\eqb\l6` (build 19d4d6c, do not rebuild), outputs `C:\eqb\l6_learn`, log `progress.log` there. **FF done 2026-12-25 00:08:** exit 0, 40,000 episodes, nothing clipped, voided or diverged; copied to `data/sim_results/phase6_learn_selective/FF`, SHA-256 equal on both laptops, `final.json` 1fb98b7a...48b88. Its mixes and payoffs stay unread until N4 is done. **N4 was lost to a Windows crash at about 02:17** (bugcheck 0xEF; its episodes file was empty, nothing was read) and **rerun whole from 02:36** with the same runner and arguments (`C:\eqb\l6\run_learning_N4.cmd`); at episode 31,038 of 40,000 at 13:44, expected about 17:10. The crashed folder is kept as `N4_crash1`. Predictions and hashes: `.10x/sanity/phase-6-light-tuning.md`.
- **CI is down since 6a6ab2f:** the monthly GitHub Actions minutes are used up (user, 2026-12-25). Run checks locally, push rarely, mark docs-only commits `[skip ci]`; one green run is needed before asking to merge. Local Python suite at 98f280d: 1974 passed, 3 skipped. No C++ change since the last green run (3724fca).

#### What 4c hands on
- The dealer in 4c has a sigma half-life of 1,000,000 steps, not 4b's 100. With 100 its volatility estimate feeds on its own quotes and prices run away (walkthrough, section 2). Any later use of the 4b dealer without fixed-spread makers must check for this.
- Every result is conditional on **one learning run** per population. Both CCE items pass only through the concentrated-play rule, added before learning.
- **Seat 4 of N = 4 loses money** (-4,802 per run) and is the compared dealer in the Phase 6 learned field. It was fixed before any mix was read, and it stays. Cell C's sentence must carry both arms' own means.
- The frozen thresholds file is never edited. There is no attempt 2.

#### Seeds
- **Spent:** 1,400-1,499, 1,500-1,599, 1,600-1,699, 1,950-1,999, 60,000-99,999 (4c's normal market; the selective runs reuse the same episodes by design), 51,200-51,399.
- **Released at the merge:** 51,400-51,599. Held: 1,300-1,399, 50,500-50,999. Test seeds from 1,000,000 are for the Phase 6 headline test only.
- Phase 5 and 6 blocks: see `phase-5`'s status and plans.

#### Next steps, in order
1. 4c is merged to master (user, 2026-12-24).
2. Done 2026-12-24: master is merged into `phase-5`. Findings 4 and 7 of the 4c final review were examined and deliberately not applied (decisions.md on `phase-5`).
3. When N4 ends: exit code and `clip.json` first (reset S once if more than 0.1% clipped), copy to `data/sim_results/phase6_learn_selective/N4`, compare hashes, check the predictions. **Step 7 in the frequent regime is done (2026-12-25): the baseline for cell C is 64**, 4,246 per run, close to not quoting. Then the headline plan's order: step 8, step 7 in the selective regime, the selective equilibrium check (`phase6_check`, with `C:/eqb/l6` on `work`, whose `configs/seeds.json` was updated without a rebuild), the power run. A failed step 8 goes to the user. **Ask the user before any test seed.**
4. Phase 5: run, written up and reviewed on 2026-12-24 (`.10x/reviews/phase-5-walkthrough.md`); approved by the user the same day, without the SPY comparison. Not merged: the branch also holds unfinished Phase 6 work.

#### Facts learned
- **Codex on this laptop:** its Windows sandbox cannot open files. Inline the source and pass it on stdin (`codex exec -s read-only -o OUT - < prompt.md`).
- **Long jobs on `home`:** start with `Invoke-CimMethod Win32_Process Create` over SSH, which survives the session. It is about 2.4 times slower than `work`, with identical output. Its `prism` processes belong to the user.
- **The GateGuard hook** refuses the first write to a new path until the facts are stated. State them and retry; never bypass it.
- Commit before any build used for runs. Use absolute paths for the Python run CLIs.

#### Confirm with the user before doing
- Merging to `master`. Making the repo public (Phase 7). Any change to `RevisedPortfolioWebsite`, and deploying (Phase 8).
- Any change to the floor design. Standing rule: "Never tune parameters until the adaptive maker wins; report a null or negative result as it is."

### Orchestrator (Opus), Phase 4c session 1 → Phase 4c session 2 (full text, 2026-12-22, with session 2's progress block)
**Date:** 2026-12-22
**Phase:** 4c design. ADR-011 (the regret learner) is at **draft 8, Proposed, not committed**. No 4c code, no header change, no seed run yet.

### Progress in session 2 (2026-12-22; this block supersedes what follows where they differ)
- **U3 approved** by the user in the ADR-011 s2 wording (decisions.md, 2026-12-22). Open item B3 is closed.
- **ADR-011 is Accepted (draft 9)**: the plumbing-pilot rule plus advisor review 4 (5 blocking items, all applied). See the review record. It also served as the 4c header review.
- Steps 1-3 of "Next steps" are done by the commit that contains this block.
- **Spec 4.11** now lists the modes pilot, evaluate and deviations (user approval, 2026-12-22).
- **Codebase review (step 4):** done 2026-12-23; triage in `.10x/reviews/phase-4c-codex-codebase-review.md`. C++ and Python fixes merged; no recorded result changed.
- **Implementation (step 5):** learner core, seed manifest, 4c configs, `pilot_select`, runner modes and divergence detection are merged on `phase-4c`. The evaluation analysis and the stability module are on `phase-4c-analysis`, which contains `phase-4c` and the newest docs. Advisor review 7 of the analysis: 7 blocking items; B6 applied, the rest in progress (tests first).
- **Run order (step 6), done on 2026-12-23 at build d0446a0** (decisions.md has each entry): dealer half-life 1e6 (user) and new config hashes; REPRO against 6fd9e51 passed; distinctness repeated, all required pairs distinct; the stability test passed every limit; four pilots clean; `pilot_select` chose **pnl_fund** and fixed S per run.
- **Also done on 2026-12-23** (decisions.md): review 7 and 8 fixes, timing, **E = 40,000** (user), check 3b's concentrated-play rule, the frozen thresholds (b20c0ce), and the predictions. Evaluation-analysis commit: d79cb89; `python/` must not change before the attempt.
- **Learning runs on the `home` laptop** (user), started after this commit, in the order FF, N4, N2, N1, about 33 hours: `C:\eqb\l4c` (runner and inputs), outputs in `C:\eqb\l4c_learn`, log `C:\eqb\l4c_learn\progress.log`. The same tree is at `C:\eqb\l4c` on `work`; its runner also runs evaluate and deviations, so all three share one commit. Do not rebuild it. The attempt is `C:\eqb\attempt.sh real <outdir>` on `work` (tested in plumbing mode, seeds 1,600-1,602; it needs the learning outputs in the main checkout's `data/sim_results/phase4c_learn/<P>/`). The walkthrough draft is `.10x/reviews/phase-4c-walkthrough.md`.
- **Done on 2026-12-24:** all four learning runs clean, no S reset; the `learning` analysis; **attempt 1 on 51,200-51,399: PASS**; walkthrough complete. **Left:** advisor review of the result, final-reviewer, the user's approval to merge.
- **Superseded list, kept for the record:** check each run's exit code and `clip.json` (reset S if more than 0.1% clip); copy the four outputs to `data/sim_results/phase4c_learn/` and compare hashes; the `learning` analysis (checks 1 and 2) on all four; REPRO again only if core, io or apps changed since d0446a0; the attempt on 51,200-51,399 (evaluate, deviations frozen and joint); the `attempt` analysis; then exit documents, final-reviewer, and the user's approval to merge.
- **Worktrees:** `.claude/worktrees/4c-analysis` (branch `phase-4c-analysis`), `4c-diverge` (the clean build used for runs) and `repro-6fd9e51` (REPRO reference). REPRO outputs are in `C:\eqb\repro4c`.
- `.10x/sanity/phase-4c-thresholds.md` is frozen. Never edit it.

### Where things stand
- **master 6fd9e51** (the 4b merge): CI run 50196022226 green on all 7 jobs, checked 2026-12-17.
- **Branch `phase-4c`** off 6fd9e51, pushed to origin. One commit, c95b1dd: the floor decision (option E) in decisions.md.
- **Uncommitted on phase-4c**:
  - `.10x/adrs/ADR-011-regret-learner-phase-4c.md`: draft 8, new.
  - `.10x/reviews/phase-4c-advisor-reviews.md`: advisor reviews 1-3 and the Codex plan review, new.
  - `.10x/decisions.md`: the 2026-12-17 "ADR-011 decisions U1-U3" entry.
  - ADR-004, ADR-005, ADR-006: one-line foot notes pointing to ADR-011.
  Commit these only after the user answers U3 and the advisor approves draft 8 (steps 1-3 below).

### Decisions the user has made (decisions.md, 2026-12-17)
- **Floor: option E.** The 4c floor axis is f in {0, 1}, so the grid is placement {Improve, Join, Behind} x s {1, 4} x f {0, 1} = 12 strategies, index k = 4p + 2si + fi. A-NULL is not re-run. Distinctness is re-checked on 1,400-1,499.
- **U1: lambda = 0, so eta = 0.** Frozen mixes are also scored at eta(gamma / quote_qty) = 63.4, reported only. Carry-forward (ii) is a no-op. The entry records that U1 was framed after 4b's numbers were seen.
- **U2: four learning runs.** First the fixed field (4b's D layout, one learner at seat 4), then all-learner runs at N = 4, 2 and 1.
- **U3: the pilot rule picks the payoff estimator (Edge or PnlFund).** **Open item B3:** decisions.md line 848 says "the smaller median sd wins". ADR-011 s2 (after review) says "the pooled median over all (pilot, learner, pair) of population F of log(sd_Edge) - log(sd_PnlFund); below 0 selects Edge, otherwise PnlFund". The two can disagree. The user was asked on 2026-12-17 to approve the ADR wording and has **not answered**. Recommendation: the ADR wording.

### Reviews so far
- **Advisor (Opus 5.5):**
  - Review 1 (draft 1): 7 blocking items, applied.
  - Review 2 (draft 2): 4 blocking and 12 non-blocking, applied in draft 3.
  - Review 3 (draft 7): 4 blocking and 13 non-blocking, applied in draft 8, except B3 (U3 wording, waiting on the user).
  - **No advisor review of draft 8 yet.**
- **Codex plan review** (`/codex-review:plan`, codex-cli 0.178.0, plan text inlined into the prompt): REVISE in rounds 1-4, **APPROVED draft 7 in round 5**. Rounds 1-4 drove these additions:
  - raw and scaled regret reported separately; check 3b, on the joint distribution of play, carries the CCE claim;
  - a tolerance delta with a three-way reading (supports, against, inconclusive);
  - a zero-variance rule that is inconclusive both ways;
  - `--mode deviations`; `Stream::FrozenProfile = 8`; one seed manifest, `configs/seeds.json`;
  - a two-stage pilot with a `pilot_select` aggregator;
  - the clip and reset rule, and the E budget rule.
  Draft 8 then applied advisor review 3 on top of the approved draft: `drawProfile` and `profileConfigs` replace `frozenConfig`, `--plumbing`, `Stream::JointSample = 9`, the void block kept out of the manifest until a void is declared, and several cuts for YAGNI.
- **One small gap in draft 8:** it does not say what a plumbing *pilot* writes. My proposal, not yet in the ADR: pilot mode refuses `--plumbing`, since the pilot already runs on its own pool seeds.
- **Codex review of the whole codebase (`/codex-review:code`): not done.** All four sessions (core; io and apps; Python library; Python gates; tests left out for size) failed with `usage_limit_exceeded`. The Codex Plus weekly limit was at 98%, and it resets **2026-12-22 20:17 local**. The user was asked whether to wait for the reset or run `final-reviewer` instead, and has not answered.

### Next steps, in order
1. Get the user's answer on U3 (B3). If they approve the ADR wording, add a dated line to decisions.md quoting ADR-011 s2 verbatim, then set the decisions.md U3 line to match.
2. Add the plumbing-pilot rule to ADR-011 s8, then send **draft 8 to the advisor** for re-review. Apply its findings; mark ADR-011 **Accepted**.
3. Commit ADR-011, the review record, decisions.md and the ADR-004/005/006 foot notes in one docs commit, and push `phase-4c`.
4. Codebase review: rerun the 4-part Codex code review after the reset, or run `final-reviewer`, whichever the user chooses. Fix real findings on `phase-4c` (implementer, tests first).
5. Implementation, following ADR-011 s8 (interfaces) and s9 (tests), tests first, one implementer task per coherent piece:
   - `RegretLearner` on matrix games;
   - the edge (`edge_fund`, `inventory_fund`) moved into the core, keeping the runner's summation order, with REPRO;
   - `learn/` (`strategy_grid`, `payoff`, `run`, `frozen` with `drawProfile`/`profileConfigs`, `learning_session`);
   - the rng streams 8 and 9;
   - the runner modes learn, pilot, evaluate and deviations, plus `--plumbing`;
   - the `quotes.csv` recorder (composed with `DealerSeatCollector`);
   - `configs/seeds.json` and its three readers (runner, `seeds.py`, `shadow.cpp`);
   - shadow f = 0;
   - `pilot_select`.
   Public headers in `core/include` and `io/include` change only with the orchestrator's approval, after an advisor header review.
6. Then ADR-011 s7's order of steps:
   - distinctness (1,400-1,499);
   - the four pilots (1,500-1,599), then `pilot_select`, which fixes the estimator and S;
   - plumbing timing (1,950-1,999 learn and 1,600-1,699 evaluate), then the user's wall-clock budget, which fixes E (a multiple of 500, at most 40,000; stop if E = 500 doesn't fit);
   - record E, S and the estimator;
   - commit the thresholds file alone (delta, the multiplicity family, minimum eligible seeds);
   - predictions with their premises;
   - REPRO against 6fd9e51 (phase3_f, T, TC_10, D.json, `--log full`);
   - the fixed-field run, then N = 4, 2, 1;
   - evaluation on 51,200-51,399.
7. Final reviewer once before done; merging to master needs the user's confirmation.

### Seeds (4c plan, ADR-011 s7; none run yet)
- 1,400-1,499: distinctness (shadow tool, B10, focal seat 4).
- 1,500-1,599: the pilots.
- 1,600-1,699: evaluation plumbing.
- 1,950-1,999: learning plumbing and timing.
- 60,000 + e: learning episodes (60,000-99,999). One learning seed L per run, fixed and recorded with lambda before the pilot, and never repeated with another L.
- **Attempt: 51,200-51,399** (released by 4b). **51,400-51,599 is the void block**: it stays out of `configs/seeds.json` until a void is declared, in its own commit with the reason in decisions.md.
- 1,300-1,399 stays held (4b LOOK replication, unused). Test seeds 1,000,000 and up and 50,500-50,999 are refused everywhere. The rest is as in the 4b handoff below.

### Facts learned this session
- **Codex CLI on this laptop:**
  - The Windows read-only sandbox cannot start (`orchestrator_helper_exit_nonzero: setup helper exited with status 1`, then `approval request failed`), so Codex cannot open any repo file. Inline everything into the prompt and pass it on stdin (`codex exec -s read-only -o OUT - < prompt.md`); `codex exec resume <session id> - < prompt.md` works for later rounds.
  - Codex is not installed in WSL, and the Codex MCP server is not connected.
  - The model's context is 258k tokens. The source sizes are: core 223k chars, io+apps 118k, python/src without the gates 239k, the four gate modules 288k; tests are another ~1.1 MB.
  - When Codex fails, the error is in `~/.codex/sessions/YYYY/MM/DD/rollout-*-<session id>.jsonl`, not in stdout.
- **The GateGuard hook** blocks the first Bash command of a session and the first write to each new path. It asks for the request in one sentence, what the command or file does, and what the file supersedes. State those facts, then retry.
- There is no `fast-implementer` agent; use `implementer`. The advisor still has no shell.

### Confirm with the user before doing
- Merging to `master`. Making the repo public (Phase 7). Any change to `RevisedPortfolioWebsite`, and deploying (Phase 8).
- Any change to the floor design. Standing rule: "Never tune parameters until the adaptive maker wins; report a null or negative result as it is."

### Orchestrator (Opus), Phase 4b session → Phase 4c session (full text, 2026-12-02)
4c still relies on it: what 4c inherits (D's frozen parameters, the A-NULL finding, carry-forwards), the 4b seed record and the 4b rerun commands.
**Date:** 2026-12-02
**Phase:** 4b exit. **Gate: FAIL on A-NULL (not void). INV-SKEW and INV-BASE pass; every integrity item passes in every arm; LOOK is not flagged.** Walkthrough: `.10x/reviews/phase-4b-walkthrough.md`. Attempt report: `.10x/sanity/phase-4b-attempt1-report.md`.

### Where things stand
- Branch `phase-4b` (off `master` at faba345), see `git log` for the commits (phase-4b HEAD). All code and records are committed, including these three exit documents (status, handoff, walkthrough), committed at 2355606.
- **Final review done; the user has not approved the merge.** CI run 46823434274 is green on 2355606. The final reviewer (Opus, 2026-12-02) found no blocking items and 7 non-blocking ones, fixed in the commit after 2355606 (see git log); it recorded gcc 504/504 and pytest 764 (after the post-hoc module). Check CI on the phase-4b HEAD before merge.
- **Gate attempt 1** ran once on 51,000-51,199 (n = 200) at build and analysis 183fd6f, with the REAL settings. REPRO had passed against faba345 at da77e26 (cc06ab0), and the core, apps and io are unchanged since da77e26.
  - Integrity: every item passes in D, D0, B10, D-off and B12. LOOK: all four CIs (Bonferroni k = 4, 98.75%) contain 0. Not void.
  - **INV-SKEW: PASS.** D minus D0 in mean_sq_inventory = -198,208 shares^2; one-sided upper bound -173,890 (threshold: below 0).
  - **INV-BASE: PASS.** D minus B10 = -271,428; bound -215,600. Neither confound applies: D's volume share 0.8677 [0.8632, 0.8721] is above B10's 0.7826 [0.7800, 0.7852], and D's limit_binding_share is 0. B10's share of steps with |q| > 990 is 0.0717 (reported).
  - **A-NULL: FAIL.** D-off estimate 2.24023 ticks, one-sided upper bound 2.27251, against the 0.25 bound (0.5 / f_max, f_max = 2). floor_binding_share 0.4666 in D-off and 0.3027 in D. Achieved half-width 0.03229 (expected about 0.021; below 0.125, so adequately powered). The raw sign is positive in 100% of seeds. D's own raw statistic is 3.478 [3.427, 3.531], and D-off over D is 0.644.
  - POP-D passes in D and D0 (ANCHOR D 0.000332 [-0.0336, 0.0346], D0 0.000841 [-0.0335, 0.0354]; CAPSHARE 0; ST3 0.99963 and 0.999614).
  - Predictions (232370e): INV-SKEW PASS and INV-BASE PASS held; A-NULL was a low-confidence lean to FAIL (about 60%), and its size (2.24) was outside the predicted 0.1-1 range. The INV-BASE reading ("confounded by lower volume"), the sign of D minus B10 in E (predicted negative) and "neither too-good trigger fires" were wrong.
- **Too-good trigger (a) fired:** D minus B10 = +71,340 in E [67,137, 75,549] and +78,212 in pnl_fund [54,208, 104,786], against 28,038. D minus B12 is +72,433 in E [68,227, 76,573]. Trigger (b) did not fire (D's V-based adverse part is -1.89 per share). **Advisor review 9 (Opus 5.5): CLEARED.** By code inspection there is no path from V or from the current step's arrivals into the dealer; ACCT ties out, LOOK passes, and inventory_fund is about 0 (425.8 [-316.5, 1,166.1]). The mechanism is the noise-set touch plus the public OFI shift (below).
- **The Welch row is a chance exclusion.** B10 against TC(10) in 4a (the same config: both config_hash 244d9613af5306e2; REPRO passed): E +4,464 [73, 8,855], pnl_fund -88 [-38,164, 37,988]. These are two 95% tests, so about 10% of clean runs exclude 0 in one of them. Review 9 read it as a single chance exclusion.
- **No attempt 2.** No parameter, grid value or threshold changed after the reserved block was seen. **51,200-51,399 is released** to later phases (never run on).
- Reported, not gated (all in the attempt report): D E 102,196 [100,342, 104,046]; D0 112,967; B10 30,856; D-off 38,242; B12 29,762. D's m_0 against V is 2.50248 per share [2.46364, 2.54081].

### What 4c inherits
1. **D's measured parameters (frozen, 1,000-1,199, params.json verbatim):** beta_ticks 6.514402596117337; gamma 0.009962831558985233; sigma_prior_ticks 3.1681709401025966; a_prior_ticks 3.659115666175702. Fixed by convention: quote_qty 10, h = 10, OFI window 10, sigma half-life 100 steps, a memory 1,000 shares (about 71.2 steps on B10 volume), default markup 1 tick, inventory limit 1,000 shares. 4b's point: join, s = 1, f = 1. Config hashes (canonical, 10,000 steps): D f3a40d3b36b5422d, D0 a0cfe3fe091cf16a, D-off 1bfbef5906273592, B10 244d9613af5306e2, B12 3f92fb21b94cd0a8, B10-off 80c2aafb885e0ccd. The configs are in `configs/phase4b/` as committed at 2f36d34; their SHA-256 are in decisions.md (2026-12-02, review 7).
2. **f_high = 2 and the 4c grid:** placement {improve, join, behind} x s {1, 4} x f {1, 2} = 12 strategies; f_max = 2; grid_not_fully_distinct is false. At f = 4 only improve against join failed (0.088-0.091 of acts, below the 10% rule, for both s); at f = 8 all three placement pairs failed (1.1-1.5%). Shadow tool: 100 seeds, 1,000,000 acts pooled, estimator flags ok.
3. **The A-NULL finding, for the 4c header review.** With the informed seats inert, the dealer's raw statistic a is about 2.24 ticks (D-off), and 1.434 [1.415, 1.453] ticks (sd 0.141, range 1.11-1.81) in the dealer-free field B10-off (post-hoc C). So about 64% of D-off's mechanical a is already in a field with no dealer and no information; the remaining 0.81 ticks are the difference between D-off (seeds 51,000-51,199) and B10-off (seeds 1,000-1,199). That is an unpaired difference across seed blocks with no interval, so it is indicative only; reading it as the dealer's own presence or feedback is an interpretation, not isolated (decisions.md). The floor w = max(f·a, 0.5) is therefore mostly non-informational: it binds in 47% of D-off acts and 30% of D acts. **ADR-007's premise that a is near 0 when uninformed is false in this market** (ADR-007 made the A-NULL check for exactly this; it failed). What follows is for the 4c header review to decide; the user decides any change to the floor design. Nothing in 4b was changed to make A-NULL pass.
4. **The post-hoc mechanism (reported only; consistent with the data, not a proven cause).**
   - The touch is often thin (small_rival_share 0.742 in D, 0.561 in D-off; small_rival_share counts steps where either side's best rival level holds under 10 shares; that is weaker evidence than "the touch is set by noise orders", because it does not show who owns the level; the mean spread in 4a's T was about 11 ticks), so "join" puts D about 5.5 ticks from the mid, inside B10's 10. That explains D's higher volume share (shares per seed 40,838 in D against 19,911 in B10) and the sign of D minus B10.
   - Paired D minus B10 in E by account: focal +71.3k [67.1k, 75.5k]; informed lag20 -46.2k [-48.1k, -44.4k]; lag5 -32.3k [-34.5k, -30.2k]; lag0 -7.3k [-9.2k, -5.4k]; noise +6.7k [4.96k, 8.44k]; institutional -1.1k [-1.6k, -0.7k]; each 16-wide maker +2.6k to +3.2k; the sum over accounts is 6e-11. The focal gain splits into a volume part +32.4k [28.6k, 36.4k] and a per-share part +38.9k [30.8k, 46.9k] (E per share 2.50 in D, 1.55 in B10; the CIs overlap).
   - D's m_0 per share by counterparty (D against B10): noise +6.14 against +10.09; lag0 -9.70 against -17.99; lag5 -5.48 against -14.13; lag20 +7.97 against +12.32; institutional +6.33 against +10.81. D's spread part is 4.4 per share pooled (about 4.6 for every class except lag20, which is 3.57), against 10.0 for B10. D trades about 3 times more with lag20, whose information is stale, and earns +8 per share on it. The OFI shift leans D's quote with the flow that lag0 and lag5 have already moved through, so D takes the other side of stale informed orders. This is consistent with the data, not a proven cause. The replay of the shift from public logs passes on per-seed summaries (steps_acted, sigma_mean, and the kappa and |shift| q05/q50/q95), not on each step's shift: 200 of 200 reserved D seeds, max relative error 8.5e-15; 10 of 10 plumbing seeds 1,900-1,909, max 3.7e-15; tolerance 1e-9. The too-good trigger was cleared by advisor review 9 on code inspection, ACCT, LOOK and inventory_fund; the replay ran afterwards, as supporting evidence.
   - The skew costs D about 10.8k in E (D0 112,967 against D 102,196, at the same volume share 0.867 against 0.868) for the INV-SKEW reduction.
5. **The false premise behind the predictions** (decisions.md, written after the result): "D behaves like a 16-wide seat at the touch with the fixed makers". The touch is often thin and set by noise orders rather than by the three makers at 16 (small_rival_share is weaker evidence than that claim; see item 4). Several 4b predictions missed because of it (the INV-BASE reading, the sign of D minus B10 and D minus B12, and "neither too-good trigger fires").
6. **A-BIAS went the opposite way to carry-forward (iv).** (iv) expected the observable markout to understate the V-based adverse part. D's raw a after burn-in (pooled, weighted by burnin_shares) is 3.486 per share against a V-based adverse part of -1.89, so a overstates the V-based cost (A-BIAS +1.593; the final EWMA is not exported by the dealers diagnostics). It is reported, not corrected.
7. **The c_t caveat for DECOMP** (review 9 wording): the decomposition s (V_t - p) = s (c_t - p) + s (V_t - c_t) uses c_t, which is partly set by D's own quotes. Read the DECOMP, M0-VS-A and A-BIAS rows (the V-based adverse part comes from this decomposition) with that stated. D's m_0 is 2.50 per share against D's own raw statistic, 3.478 (mean of per-seed ratios; M0-VS-A); a is a market-wide average over all aggressor volume, not conditioned on depth (carry-forward iii).
8. **Carry-forward from the 4a list (ADR-010 s10), status now:**
   - (i) done: every 4b result compares against B10 with B12 as a sensitivity row, and states the field is not an equilibrium.
   - (ii) open, a 4c step: re-tune the focal baseline on u once lambda is fixed, by recomputation from the 4a column data (seeds 701-900, `mean_sq_inventory`), no new seeds; state the eta = 0 field against eta(lambda) learning with every result.
   - (iii) stated with every result; reported (item 7).
   - (iv) reported (item 6); whether 4c needs a corrected floor is for the 4c header review (ADR-010 s10).
   - (v) POP-D re-checked: ANCHOR, CAPSHARE and ST3 pass in D and D0. Keep 10,000 steps; if the horizon changes, re-check.
   - (vi) open: the collusive benchmark, the best single width and the best responses to w <= 12 are censored at 20; 4c check 6 needs the extended grid on 1,000-49,999, pre-registered.
   - (vii) exercised and reported: fallback_share 0.000205 in D, 0.000224 in D0, 0.0000485 in D-off.
   - Unchanged from 4a: the field is three fixed makers at 16 in population F (`configs/phase3_f.json` plus `configs/phase4a/T.json`), exploitable by about 28k per run in edge; F fails ST3-F; informed inventory drifts.
9. **Still open from earlier phases:**
   - the cause of the positive corr(q_{t-1}, dref_t) in config M (0.0042 [0.0029, 0.0055]; F -0.0015 [-0.0034, 0.0005]);
   - Phase 4c: `--mode learn`; fix lambda (for eta) and the pilot for S before any learning run; learning runs skip both reserved ranges (50,000-50,999 and 51,000-59,999); the N = 2 matrix is 4c's check 5; the informed-light population is undefined (P-on is not anchored) and is to be settled before Phase 6's first test run;
   - Phase 6: test-seed count n from a power calculation on training seeds, recorded before the first test run;
   - Phase 7: verify Hart & Mas-Colell (2000) section 4(c), Hannan (1957), Moulin & Vial (1978) before citing;
   - MK1 (total maker pnl) stays reported only; Phase 3 limitations on F stand (ST3-F fails; the OrderId gap side channel; open parents censored at run end);
   - settled in 4b: ADR-007's ref(t) and the sigma estimate are observable through `BookView::preArrivalReferences()` (ADR-010 s1).

### Seeds
- **Used by 4b:**
  - 1-10: REPRO (phase3_f, T, TC_10, `--log full`) against faba345, at b3505ac and again at da77e26.
  - 1,000-1,199: measurement and power (B10, B10-off), at 6cc7143. Re-read in post-hoc C (the B10-off A-NULL mean).
  - 1,200-1,299: shadow and distinctness (B10 with focal seat 4, 100 seeds).
  - 1,300-1,399: LOOK replication, **unused** (LOOK was not flagged). The thresholds file reserved it for replicate mode only; no source releases it to later phases.
  - 1,900 and 1,900-1,909: plumbing. Disclosed in decisions.md and ADR-010 s4: a 300-step check on seed 1,900 with fake parameters (the whole chain; f_high came out 2 and nothing was set from it); a 2,000-step check on seed 1,900 with placeholder parameters that informed the f_high clarification; one summary-log run per config on seed 1,900 to read config_hash only; post-hoc B ran D on 1,900-1,909. No other use is recorded.
  - **Attempt 1: reserved 51,000-51,199.** Re-read (not rerun) in post-hoc A and B.
  - **51,200-51,399: released** (void-rerun block, never run on). Per the ADR-006 note it becomes the next phase's first block, in order.
- **Remaining reserved:** 50,500-50,999 (500 seeds, unassigned, never run on) and 51,200-59,999 (8,800 seeds, including the released 51,200-51,399). The 4b thresholds file makes its tools refuse 1,000,000 and up and 50,500-50,999.
- **Exploration and tuning pool:** 1,000-49,999 (ADR-009 s7, ADR-006 note), less 1,000-1,299 and 1,900-1,909 used by 4b and 1,300-1,399 held for LOOK replication (unused). 1-999 remain used up from earlier phases.
- **Test seeds:** 1,000,000 and up, untouched.
- Learning runs (4c) skip 50,000-50,999 and 51,000-59,999.

### How to rerun everything
The commands come from the argument parsers: `--help` was run on `phase4b_measure` (and its run, analyze, power subcommands), `phase4b_distinct`, `phase4b_gate` (gate, replicate, plumbing, run), `phase4b_posthoc` (accounts, replay, bnull), `phase4b_configs` and `dealer_tools` (usage text) when this was written. **The pipelines were not rerun.** Run from the repo root in Git Bash. **Use absolute paths** for every path argument: the first `run` call of the attempt failed on a relative path before any seed ran (nothing was written), and the manifests store absolute paths. Build the runner from a clean committed tree, or `run_meta.json` records `-dirty`.

```sh
# Build and test
cmake --preset gcc-release && cmake --build --preset gcc-release     # runner and dealer_tools under build/gcc-release/apps/
cmake --preset gcc && cmake --build --preset gcc && ctest --preset gcc
cd python && uv sync && uv run ruff check . && uv run ruff format --check . && uv run pytest && cd ..

ROOT="$(pwd -W)"      # Git Bash: an absolute path with forward slashes
PY="uv run --project python python -m equilibrium_analysis"
RUNNER=$ROOT/build/gcc-release/apps/runner/runner.exe
DT=$ROOT/build/gcc-release/apps/dealer_tools/dealer_tools.exe
SIM=$ROOT/data/sim_results

# Configs: B10, B12, B10-off without --params; D, D0, D-off need the measured params
$PY.phase4b_configs --out $ROOT/configs/phase4b
$PY.phase4b_configs --out $ROOT/configs/phase4b --params $SIM/phase4b_measure/report/params.json

# Measurement and power on 1,000-1,199 (B10 and B10-off only; the seeds are fixed in the tool)
$PY.phase4b_measure run --runner $RUNNER --dealer-tools $DT --out $SIM/phase4b_measure --processes 16
$PY.phase4b_measure analyze --dir $SIM/phase4b_measure --out $SIM/phase4b_measure/report
$PY.phase4b_measure power --sd 0.140574 --f-max 2      # exit 4: n > 200, the user must confirm; 5: the cap of 500 is exceeded

# Shadow distinctness on 1,200-1,299 (four chunks of 25 seeds; the focal seat is index 4)
$DT shadow --config $ROOT/configs/phase4b/B10.json --dealer-params $ROOT/configs/phase4b/dealer_params_template.json \
  --seeds 1200..1224 --steps 10000 --out $SIM/phase4b_distinct/shadow_1200.jsonl --focal-seat 4
# likewise 1225..1249, 1250..1274, 1275..1299 into shadow_1225, shadow_1250, shadow_1275 .jsonl
$PY.phase4b_distinct --in $SIM/phase4b_distinct/shadow_1200.jsonl $SIM/phase4b_distinct/shadow_1225.jsonl \
  $SIM/phase4b_distinct/shadow_1250.jsonl $SIM/phase4b_distinct/shadow_1275.jsonl --out $SIM/phase4b_distinct   # exit 3: grid not fully distinct

# Plumbing (1,900-1,999): pass/fail counts and timings only; outputs deleted
$PY.phase4b_gate plumbing --runner $RUNNER --dealer-tools $DT --seeds 1900..1904 --processes 4

# Gate attempt 1: run the arms (D, D0, B10, D-off full log; B12 summary log), then analyse
$PY.phase4b_gate run --mode gate --attempt 1 --runner $RUNNER --dealer-tools $DT --seeds 51000..51199 \
  --out $SIM/phase4b_attempt1 --processes 16
$PY.phase4b_gate gate --manifest $SIM/phase4b_attempt1/manifest.json --attempt 1 \
  --analysis-commit 183fd6f41a48e252ae3651fc1c1a4d9c3bd68aae --tc10-4a $SIM/phase4a_attempt1/TC_10 \
  --out $SIM/phase4b_attempt1/report/report
# exit code 0 = PASS, 1 = FAIL / void / otherwise, 2 = input error or refused seed range, 3 = defect in the analysis

# LOOK replication on 1,300-1,399, only for a recorded flag (the attempt had none)
$PY.phase4b_gate run --mode replicate --runner $RUNNER --dealer-tools $DT --seeds 1300..1399 --out $SIM/phase4b_replicate \
  --trigger $SIM/phase4b_attempt1/report/report.json
$PY.phase4b_gate replicate --manifest $SIM/phase4b_replicate/manifest.json --trigger $SIM/phase4b_attempt1/report/report.json

# Post-hoc (report only; defaults point at the attempt-1 and measurement directories; seeds use LO-HI with a dash)
$PY.phase4b_posthoc accounts
$PY.phase4b_posthoc replay                                   # re-reads D at attempt 1
$PY.phase4b_posthoc replay --plumbing --seeds 1900-1909      # runs D on plumbing seeds in a temp dir
$PY.phase4b_posthoc bnull

# REPRO (seeds 1-10, --log full): build faba345 in a git worktree and run configs/phase3_f.json, configs/phase4a/T.json and
# configs/phase4a/TC_10.json with both runners. Pre-existing files byte-identical; every pre-existing market.csv column
# byte-identical (the new last column is pre_arrival_ref); run_meta.json identical key by key excluding git_commit, no dealers key.
```

- Re-running `run --mode gate` on 51,000-51,199 only reproduces a spent block. The verdict stands, and there is no attempt 2.
- The first-attempt commands for the replicate step and the exact `--dealer-params` file used for the shadow run are not recorded in the sources; the lines above are inferred from the parsers and the files on disk (`configs/phase4b/dealer_params_template.json`, `data/sim_results/phase4b_distinct/`). Not run by me.
- Manifests (`manifest.json` in the run directories, gitignored) list each arm's directory, config and measure file. The reports under `data/sim_results/` are gitignored; the attempt report's tables are copied verbatim into `.10x/sanity/phase-4b-attempt1-report.md`.
- Scratch directory `C:\eqb` holds the REPRO builds and outputs (`repro-faba345`, `repro4b`, `compare.py` and others); it was left on disk for the user to delete.

### Process rules learned in 4b (apply in 4c)
- Run REPRO before the attempt, as the thresholds file says. 4b did (cc06ab0), and the attempt build changed only `python/` afterwards.
- Every failure path in a gate analysis must void or fail an item, never refuse or crash: advisor reviews 7 and 8 found a missing seed, a halted dealer seat, a failed measure call and an empty arm that would have refused instead of voiding.
- Write the premise behind a prediction down with the prediction (review 9 item 4). The 4b predictions rested on a false one, and several of them missed.
- Post-hoc work is labelled post hoc, its expectations are committed before computing, and it changes nothing frozen. Review 9 asked for the account decomposition and the false-premise record before the exit documents, and recommended the replay, the guard extension and the B10-off mean; 4b did all of it.
- A too-good trigger stops nothing but goes to the advisor before any reading. It fired, and review 9 cleared it.
- Catch2 test names must not contain a `;`: it breaks MSVC test discovery (decisions.md 2026-12-01).
- Carried from 4a, still applies: the advisor agent has no shell, so every number it quotes must come from files the orchestrator gives it, and it states its model (Opus 5.5 in all nine 4b reviews) on its first line; drivers' parsing of markdown tables with escaped pipes is unreliable, so verify numbers against the reports.

### Confirm with the user before doing
- Merging to `master`. Any change to the floor design (the A-NULL finding). Making the repo public (Phase 7). Any change to `RevisedPortfolioWebsite`, and deploying (Phase 8).

---


### Orchestrator (Opus), Phase 4a session → Phase 4b session (full text, 2026-11-26)
**Superseded:** the user approved Phase 4a and it was merged into `master` at faba345 (2026-11-26); the text below was written before that and is kept as written.
**Date:** 2026-11-26
**Phase:** 4a exit. **Gate: FAIL on TUNE-CONF (predicted before any reserved run) and WC-MARKOUT (opposite direction; possible per ADR-009 s6, not predicted).** Of the spec's own sanity text, "the tightest maker gets the most fills" passes and "and the worst post-trade markout" fails; seat independence passes. Walkthrough: `.10x/reviews/phase-4a-walkthrough.md`.

### Where things stand
- Branch `phase-4a` (off `master` at 3120adb), exit documents committed in 527e42b; final-review fixes and this update in the commit after it. All Phase 4a work is committed and pushed; the branch awaits the user's merge approval.
- **Awaiting the user's merge approval.** The final-reviewer pass on the branch has not been run. CI on the final HEAD is not recorded in the sources the exit documents were written from; check it before merge.
- Gate attempt 1 ran once on 50,300-50,499 (n = 200) at b3a5d95: integrity PASS (not void), WC-FILLS PASS, SEAT PASS, POP-T PASS, LOOK PASS (no flag); WC-MARKOUT FAIL (all three: +6.26 [5.93, 6.59], +13.30 [12.19, 14.39], +9.27 [7.90, 10.59]); TUNE-CONF FAIL (w' = 8, 10, 12: +20,477 [17,835, 23,027], +28,038 [25,625, 30,207], +27,817 [25,524, 29,982]). No attempt 2. Thresholds, w*, H and F are unchanged.
- The tuned field: w* = 16 by the ADR-009 s4 rule. There is no symmetric pure equilibrium on the grid (not-rejected set empty); the best-response map is an Edgeworth cycle (20 against every field at 12 or below, 16 against 20, 10 against 16). g(16) = 27,914 in-sample; out of sample g(w*) = 28,038 at argmax 10. ebar(16, 16) = -1,398 [-3,781, 842].

### What Phase 4b inherits
1. **Field:** T = four fixed-spread makers at 16 (`configs/phase4a/T.json`), quote_qty 10, on population F (`configs/phase3_f.json`, traders first, then makers). The 17 gate configs are in `configs/phase4a/`, written by `phase4a_configs --w-star 16`.
2. **Focal baseline:** a fixed-spread maker at 10 (the best response to the field), with three makers at 16: this is the config TC(10). 12 is a near-tie (out of sample 28,038 at 10 against 27,817 at 12). Both are lower bounds, because the best response to every w <= 12 is the censored grid edge 20.
3. **The field is not an equilibrium.** It is exploitable by about 28k per run in edge against ebar(16, 16) = -1.4k. The 4b ADR must say so and compare against the focal baseline, never against the w* field alone (advisor review 4, item 5).
4. **Population limits:** F still fails ST3-F; anchoring verified to 10,000 steps; informed inventory drifts (INF-DRIFT +0.545 to +0.737 in T, about the +0.63 that sqrt(t) diffusion gives); T's |ref - V| is 7.14 quiet and 25.55 stressed ticks; four makers at 16 keep the price closer to V under stress than one maker at 2 (REF-V stressed against F1 -0.294 [-0.319, -0.271]).
5. **Markout:** the gate's m_0 is against V at h = 0. In T it is -0.3 to -0.46 per share; the h = 10 markout against the reference price in T is +4.83 to +4.89. Per-share adverse selection rises with depth in H (adverse part -4.83, -12.10, -21.26, -21.19 at w = 1, 2, 4, 8), so the narrowest quote is not the most picked off per share, while in totals it loses most.
6. **Seat independence holds:** SEAT per-seat volume share 0.2497-0.2502, CI half-width about 0.0012.

### Seeds
- **Reserved block 50,000-50,999:** used 50,000-50,499 (Phase 2 50,000-50,099; Phase 3 50,100-50,299; Phase 4a attempt 1 50,300-50,499). **Remaining 50,500-50,999 (500 seeds).** 50,500-50,699 was the 4a void-rerun block and was released to later phases by thresholds line 194 (the attempt was not void); it is still inside the reserved range, no longer tied to 4a.
- **The user must decide the reserved-seed budget before the 4b thresholds are written.** 4b needs an attempt plus a void rerun (400 seeds at n = 200), which leaves 100 for 4c. Options for the user: shrink 4b or 4c, or extend the range, which needs an ADR-006 note. I did not decide this.
- **Exploration and tuning pool:** seeds 1-999 are used up except 901-999 (plumbing, timing and debugging; 901-905 were used for plumbing, no value used). Used by 4a: tuning 701-900, exploration 501-600, plumbing 901-905 and timing on 901-999, REPRO on 1-10. Later tuning and exploration use 1,000-49,999 (ADR-009 s7, ADR-006 note).
- **TC(10) on 50,300-50,499 is exactly 4b's baseline arm** (one maker at 10 against three at 16, same seeds). 4b therefore needs a fresh reserved block for its attempt; reusing 50,300-50,499 would score the baseline on data already read, and the post-hoc breakdown already read the H data of that block.
- Learning runs (4c) skip 50,000-50,999 (carried from Phase 2).

### 4b carry-forward (advisor review 6, item 6 "4b ADR carry-forward"; items (i)-(vii) as briefed to the exit-document writer)
The advisor-reviews file lists this only as item 6; the seven points below are the ones the exit-document brief spelled out. Confirm them against advisor review 6's text when the 4b ADR is drafted.
- **(i)** The field is not an equilibrium, so compare the adaptive maker against the focal baseline 10, with 12 pre-registered as a sensitivity row.
- **(ii)** Re-tune the focal baseline on u once lambda is fixed (4c): by recomputation from the 4a column data (seeds 701-900, using `mean_sq_inventory`), no new seeds (ADR-009 s11, ADR-006 note). The fixed field is tuned at eta = 0 while the learned field learns at eta(lambda); state that asymmetry with every result.
- **(iii)** Per-share adverse selection rises with depth (section above); do not assume the tightest quote is the most picked off per share.
- **(iv)** The observable markout is biased against m_0: in T, ref10 is +4.83 to +4.89 against m_0 of -0.3 to -0.46; in H seat 0 (width 1) ref10 is -0.677 [-0.705, -0.651] against m_0 -3.70. Add the ADR-007 cross-reference at the 4b header review (ADR-009 s6: the decomposition's adverse part is the definition ADR-007's `2a` benchmark uses, 4c checks 5 and 6).
- **(v)** Keep 10,000 steps. If the horizon changes, re-check ANCHOR and CAPSHARE (informed inventory drifts; cap share is 0 at 10,000).
- **(vi)** The collusive benchmark, the best single width and the best responses to w <= 12 are censored at 20, so 4c check 6 needs the extended grid on 1,000-49,999, pre-registered.
- **(vii)** The best rival is often a noise order (in T the makers sit behind the noise orders: mean offset 4 against a width of 16, decisions.md POP-T predictions), and the one-sided book occurs in about 2% of steps, so the 4b no-rival fallback is exercised.

### How to rerun everything
Commands come from the code's argument parsers and from `data/sim_results/phase4a_attempt1/run_all.sh`; `--help` was run on the four Python modules, but the pipelines were not rerun when this handoff was written. Run from the repo root. Build the runner from a clean committed tree, or `run_meta.json` records `-dirty`.

```sh
# Build and test
cmake --preset gcc-release && cmake --build --preset gcc-release     # runner: build/gcc-release/apps/runner/runner
cmake --preset gcc && cmake --build --preset gcc && ctest --preset gcc
cd python && uv sync && uv run ruff check . && uv run ruff format --check . && uv run pytest && cd ..

PY="uv run --project python python -m equilibrium_analysis"
RUNNER=build/gcc-release/apps/runner/runner

# Gate configs (w* = 16), canonical form
$PY.phase4a_configs --w-star 16 --out configs/phase4a

# Tuning on 701-900 (runner at 7d3175b), then the reports; 16 processes
$PY.phase4a_tune timing --runner $RUNNER --processes 16
$PY.phase4a_tune run matrix --runner $RUNNER --processes 16 --seeds 701..900
$PY.phase4a_tune run n1     --runner $RUNNER --processes 16 --seeds 701..900
$PY.phase4a_tune analyze matrix --dir data/sim_results/phase4a_tune/matrix --report data/sim_results/phase4a_tune/report_matrix
$PY.phase4a_tune analyze n1     --dir data/sim_results/phase4a_tune/n1     --report data/sim_results/phase4a_tune/report_n1
# the 14 x 14 extension (only if the edge rule fires): "run extension" and "analyze extension", same flags

# Exploration on 501-600 (integrity and POP-T only)
for c in T H H-r1 H-r2 H-r3; do $RUNNER --config configs/phase4a/$c.json --out data/sim_results/phase4a_explore/$c --seeds 501..600 --steps 10000 --log full; done
$PY.phase4a_sanity explore --manifest data/sim_results/phase4a_explore/manifest.json --out data/sim_results/phase4a_explore/report/explore

# Gate attempt 1 on 50,300-50,499: T H H-r1 H-r2 H-r3 F1 F1_star with --log full, every TC_* with --log summary
bash data/sim_results/phase4a_attempt1/run_all.sh
$PY.phase4a_sanity gate --manifest data/sim_results/phase4a_attempt1/manifest.json --attempt 1 --out data/sim_results/phase4a_attempt1/report/gate
# exit code 0 = PASS, 1 = FAIL / void / incomplete, 2 = input error or refused seed range, 3 = defect in the analysis

# Post-hoc WC breakdown (report only; reads the attempt-1 H data)
$PY.phase4a_posthoc --seeds 50300-50499

# REPRO (seeds 1-10, --log full): build 3120adb in a git worktree and run configs/phase3_f.json with both runners; diff market.csv, agents.csv, trades.csv, parents.csv (run_meta.json differs in git_commit)
```

Manifests (`manifest.json` in the run directories, gitignored) list each config's directory, committed hash and config path; the committed hashes are in `.10x/sanity/phase-4a-attempt1-report.md`. The reports under `data/sim_results/` are gitignored; their result tables are copied into `.10x/sanity/phase-4a-tuning-report.md` and `.10x/sanity/phase-4a-attempt1-report.md`.

### Process rules learned in 4a (apply in 4b)
- Run REPRO before the attempt, as the thresholds file says; 4a ran it afterwards and disclosed it.
- A dry run on plumbing seeds goes through input checks and integrity items only; gated statistics are exercised on synthetic worlds (thresholds give plumbing no statistic).
- Write predictions (POP-T, gate items) before the run that tests them; record the user's decision to proceed with a predicted failure before the reserved run.
- Mechanism claims are hypotheses until measured; label post-hoc work as post hoc and commit its expectations before computing.
- The advisor agent has no shell: every number it quotes must come from files the orchestrator gives it. It states its model (Opus) on its first line.
- Drivers' parsing of markdown tables with escaped pipes is unreliable; verify numbers against the reports.
- Keep exploration modes unable to compute maker or markout statistics; a test enforces it in `phase4a_sanity explore`.

### Carried to later phases (from earlier handoffs, still open)
- **Still open from Phase 2:** the cause of the positive corr(q_{t-1}, dref_t) in config M (0.0042 [0.0029, 0.0055]; F -0.0015 [-0.0034, 0.0005]).
- **Phase 4b header review:** ADR-007's `ref(t)` at the start of the arrival phase is not observable through `BookView`; the same holds for the maker's sigma estimate. Settle the ADR-007 open items; check that `a` is about 0 with informed traders off. Spec 4.11 `--seats` was dropped in 4a (user, ADR-009 s2); the paired seat swap is two configs that differ in one seat, from the Python generator.
- **Phase 4c:** `--mode learn`. Fix lambda (for eta) and the pilot for S before any learning run; learning runs skip seeds 50,000-50,999; the N = 2 matrix is 4c's check 5; the informed-light regime population is undefined (P-on is not anchored) and is to be settled before Phase 6's first test run.
- **Phase 6:** test-seed count n from a power calculation on training seeds, recorded before the first test run.
- **Phase 7:** verify Hart & Mas-Colell (2000) section 4(c), Hannan (1957), Moulin & Vial (1978) before citing.
- MK1 (total maker pnl) stays reported only. Phase 3 limitations on F stand (ST3-F fails; the OrderId gap side channel; open parents censored at run end).

### Confirm with the user before doing
- Merging to `master`. The reserved-seed budget for 4b and 4c (and any ADR-006 note extending the range). Making the repo public (Phase 7). Any change to `RevisedPortfolioWebsite`, and deploying (Phase 8).


### Orchestrator (Opus), Phase 3 session → Phase 4a session (full text, 2026-11-26)
**Date:** 2026-11-26
**Phase:** 3 approved by the user and merged into `master` (2026-11-26). **Gate: FAIL on ST3-F (pooled 0.9812 < 0.99), declared in advance; every check of the spec's Phase 3 sanity text passes (P1, P2).** The user exited Phase 3 with the failed item reported as found. Phase 4a starts from a new branch off `master`. Walkthrough: `.10x/reviews/phase-3-walkthrough.md`.

### What Phase 4a inherits (advisor review 8; decisions.md 2026-11-26; ADR-008; `config.hpp` header note)
1. **Population:** `configs/phase3_f.json` (path-B point b01: three informed seats at lags 0/5/20, entry 3.0, exit 1.0, order_qty 10, inventory_cap 10,000, max_participation 0.5; one institutional TWAP trader, parent 500, duration 100, 10 slices, gap 400, limit offset 10). It fails ST3-F and has the limitations listed below. The `config.hpp` defaults for the informed and institutional traders are not a tested population.
2. **Horizon:** anchoring was verified to 10,000 steps only, and only with three informed seats (one seat, P-on, is not anchored: d 0.581). A longer run must re-check ANCHOR and CAPSHARE before relying on F.
3. **Baseline:** the half-spread-2 fixed-spread maker loses 4.4 ticks per share in F (MK2-F -4.42 [-5.81, -3.13]). A 4b win over an untuned maker is therefore too good by construction. In 4a, tune the widths on training seeds first.
4. **One-sided book:** about 2% of steps (1.9% in the attempt), the last taker is always noise or institutional flow (by construction under ADR-008; DX-2 does not establish the cause of the one-sided steps), so 4b's no-rival fallback is exercised.
5. **Seeds:** reserved 50,000-50,299 used (Phase 2 50,000-50,099; Phase 3 attempt 1 50,100-50,299); next block 50,300. Exploration seeds used: 1-500 and 601-700 (501-600 and 701-900 unused; 901-999 plumbing only, per the thresholds revision note).
6. **Limitations of F:**
   - ST3-F fails (pooled 0.9812; per-seed minimum 0.9633, seed 50176).
   - b01's only out-of-sample test is attempt 1 (its 701-900 confirmation never ran).
   - P1 and P2 hold for max_participation 0.5 only.
   - Informed seats lag V in stressed steps: mean abs(ref - V) 33.75 ticks stressed, 6.71 quiet.
   - The ST3-F threshold was carried over from Phase 2 without a rationale for a taker-heavy market (the advisor's miss).
   - ANCHOR-F is underpowered near d of 0.05; b01's 0.054 could fail on another block.
   - The `OrderId` gap side channel; open parents at run end are censored.
7. **Still open from Phase 2:** the cause of the positive corr(q_{t-1}, dref_t) in config M (0.0042 [0.0029, 0.0055] on the Phase 3 attempt seeds).
8. **Carried from Phase 2, unchanged:** Phase 4a `--seats` and the paired seat swap (CRN tested in `tests/core/test_engine_crn.cpp`); Phase 4b header review: ADR-007's `ref(t)` is not observable through `BookView`, and the same holds for the maker's sigma estimate; Phase 4c: `--mode learn`, fix `lambda` and the pilot for `S` before any learning run, learning runs skip seeds 50,000-50,999; Phase 6: test-seed count n from a power calculation on training seeds; Phase 7: verify Hart & Mas-Colell (2000) section 4(c), Hannan (1957), Moulin & Vial (1978) before citing. MK1 stays reported only.

### Not done in Phase 3
- CI: run 45783465936 green on all 7 jobs at 6d26ec6 (final Phase 3 HEAD). User approved and merged 2026-11-26.
- The walkthrough's disclosures cannot name the test cases that caught the 7 T1 mutants (the driver's report gives only counts).

### Facts learned
- The advisor agent has no shell: it cannot run anything, so every number it quotes must come from files the orchestrator gives it or from reports.
- Drivers' parsing of markdown tables with escaped pipes (the gate report has `\|` inside cells) is unreliable. Verify numbers against the reports, not against a driver's table summary.
- Scratch directory `C:\eqb` was left on disk for the user to delete.
- `phase3_sanity explore` and the DX module cannot compute any maker number; a test enforces it. Keep that separation.
- Build the sanity runner from a clean committed tree (`gcc-release`); `run_meta.json` records `-dirty` otherwise.
- The advisor still states its model on its first line (Opus since 2026-11-24).

### Confirm with the user before doing
- Merging to `master`. Making the repo public (Phase 7). Any change to `RevisedPortfolioWebsite`, and deploying (Phase 8).

### Orchestrator, Phase 3 session, paused after exploration step 3 (2026-11-26)
Exploration on F failed three rounds; the user chose path B (participation limit) and paused; resumed later the same day on three conditions. Superseded by the handoff above.

### Orchestrator (Opus), Phase 2 session → Phase 3 session (full text, 2026-11-25)
**Date:** 2026-11-25
**Phase:** 2 approved by the user and merged into `master` (2026-11-25). Phase 3 starts from a new branch off `master`. Walkthrough: `.10x/reviews/phase-2-walkthrough.md`.

### State
- Sanity attempt 1 (seeds 50,000-50,099) passed the gate. The next free sanity block is 50,100-50,199.
- Exit review done on Opus. The user no longer has Fable; `.claude/agents/advisor.md` says `model: opus` (decisions.md 2026-11-24). Still ask the advisor to state its model on its first line.
- Noise default `lifetime_mean_steps` is 30 (was 20). The Phase 2 maker numbers hold for 30 only.
- `EQUILIBRIUM_EXPECTED_TEST_CASES` = 255 (302 CTest tests). Python: 127 tests.

### First tasks for the Phase 3 session
1. **Long-horizon ST1 diagnostic: DONE 2026-11-25** on branch `phase-3-traders`: no material drift (decisions.md; report `.10x/sanity/phase-2-st1-long-horizon-report.md`). Exploration seeds 1-400 now used; next free exploration seeds start at 401 (401-500 were the pre-declared extension, now unused).
2. **Phase 3 header review** with the advisor:
   - per-seat streams keyed by seat index (advisor item 11);
   - one lagged oracle per informed trader, with its lag fixed;
   - the `OrderId` gap side channel listed as a limitation.
3. **Re-check the inventory-price level correlation** once informed traders exist. It is open: D6/D7 refuted the quote-removal explanation.

### Facts learned
- The `advisor` agent fell back silently from Fable to Opus once. Its model line was the only sign.
- `phase2_sanity explore` cannot compute a maker number, and a test enforces this. Keep that separation for later phases' exploration.
- `EngineStats` counters are cumulative over the run, not per step.
- Git Bash heredocs that contain backticks and apostrophes have failed to parse. Write files with the Write tool, or run a script file.
- Build the sanity runner from a clean committed tree (`gcc-release`); `run_meta.json` records `-dirty` otherwise.
- Parallel drivers need separate build trees (`cmake --preset X -B build/<name>` works).
- No WSL. MSVC through `scripts\msvc.cmd` from PowerShell; MinGW g++ 13.2; no local Emscripten (the WASM job is CI-only).
- Python edit scripts must use `encoding="utf-8"`.

### Carried to later phases
- Phase 4a: `--seats`, and the paired seat swap (the CRN property is tested in `tests/core/test_engine_crn.cpp`).
- Phase 4b header review: ADR-007's `ref(t)` at the start of the arrival phase is not observable through `BookView` (advisor item 12); the same holds for the maker's sigma estimate. Settle the ADR-007 open items; check that `a` is about 0 with informed traders off.
- Phase 4c: `--mode learn`. Fix `lambda` (for `eta`) and the pilot for `S` before any learning run; learning runs skip seeds 50,000-50,999.
- Phase 6: test-seed count `n` from a power calculation on training seeds, recorded before the first test run.
- Phase 7: verify Hart & Mas-Colell (2000) section 4(c), Hannan (1957), Moulin & Vial (1978) before citing.
- Limitations list:
  - a maker that cancels and reposts every step queues behind older noise orders at its price;
  - an order with lifetime 1 is never seen by a maker;
  - pnl_fund means nothing without informed traders.
- MK1 (total maker PnL) stays reported only in every later phase (user, 2026-11-25).

### Confirm with the user before doing
- Merging to `master`. Making the repo public (Phase 7). Any change to `RevisedPortfolioWebsite`, and deploying (Phase 8).


### Orchestrator, Phase 2 session (2026-11-13 to 2026-11-25)
T1-T10 done; attempt 1 passed the gate; exit review on Opus with all blocking items done; walkthrough written; awaiting user approval.

### Orchestrator, Phase 1 session → Phase 2 session (2026-11-13)
Phase 1 approved and merged; Phase 2 to start with headers and the config table refactor.

### Orchestrator, Phase 0 session → Phase 1 session (2026-11-13)
Phase 0 approved and merged. Phase 1 to start with headers, advisor review, then drivers; differential fuzz test the key test.

### Orchestrator, Phase 0 mid-session (2026-11-12/13)
Advisor pre-phase review applied (5 blocking), ADRs accepted, spec 2.1. T1-T7 done; CI green.

### Advisor (Fable) → Orchestrator (Opus), 2026-11-11
Spec revision 2 approved; Phase 0 to start with ADRs, agent definitions, `CLAUDE.md`, then the build skeleton.

### init-project → First active role (2026-11-11)
Project state initialized.
