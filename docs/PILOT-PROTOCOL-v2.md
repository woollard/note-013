# Scientific pilot protocol v2 (Stage 1 authorised 2026-11-25; Stage 2 NOT authorised)

This protocol supersedes `docs/PROPOSAL-smoke-and-pilot.md` §Phase 2. Its purpose is **exploratory calibration of the measurement instrument**, not a test of the hypothesis.

- **Stimulus families:** fresh, `pilot-v1`, master seed 13002, prefix `P`. They are never reused in the main study.
- **Plans:** `plans/pilot-v1-s1` and `plans/pilot-v1-s2`, frozen as drafts. Each carries `phase: pilot`, which the ledger refuses until the owner authorises it.

## 1. Stimuli

| Factor | Levels |
|---|---|
| Event kinds | rise, region, pulse (spin dropped) |
| Item families | 6 built per kind. **Used** (Free-plan sizing, `plans.PILOT_LIMITS`): 4 for recognition and direction; 3 for ordering, one full Latin cycle of anchor × gap; 2 for phase shift; 1 for endpoints and images. Built families that are not used are retired and never reused. |
| Gap (separation) | 0, 2, 4 s, giving an onset asynchrony of 2 / 4 / 6 s (multiples of 2 s; `docs/SAMPLING-AND-POSITION.md`) |
| Block placement | mixed anchor, Latin-rotated: family *i* at gap index *j* uses anchor (i + j) mod 3 ∈ {onset at 1 s, centred, last offset at 11 s}. With 3 ordering families per kind, every family sees every gap once, and every anchor × gap cell occurs exactly once per kind. |
| Event duration | 2 s (ramp 0.5 / hold 1 / ramp 0.5). 1-s events are excluded: they fail under sparse simulated sampling. |
| Palette / balance | equal-luminance palette v2. The 6 families are the first 6 cells of a balanced 16-family block, so balance is approximate here; exact balance needs full blocks, which the main study will use. |

## 2. Stages and requests

Stage 2 runs **only** after the stage-1 gates have been evaluated and written up (`results/pilot/GATES-s1.md`).

### Stage 1: instrument validity (`pilot-v1-s1`, sha256 `cdc67594…4350`)

| Cell | Items | Calls |
|---|---|---:|
| Isolated-event recognition | 3 kinds × 4 families × 2 actors | 24 |
| Direction reversal (positive control) | 2 kinds × 4 families × 2 | 16 |
| Endpoint-only, interior (v1 ≡ v2, so one call) | 3 kinds × 1 family | 3 |
| Endpoint-only, direction | 2 kinds × 1 family × 2 | 4 |
| **Total** | | **47 calls, 564 video-s** |

### Stage 2: ordering calibration and diagnostics (`pilot-v1-s2`, sha256 `64155178…0197`)

| Cell | Items | Calls |
|---|---|---:|
| Interior ordering | 3 kinds × 3 families × 3 gaps × 2 | 54 |
| Phase-shift diagnostic: the gap-2-s pair shifted by ±0.5 s (12 frames); same d, g, T and oracle | 3 kinds × 2 families × 2 | 12 |
| Repeat stability: gap-2-s items, repeated | rise and region × 1 family × 2 | 4 |
| Unordered-image control: 20 hash-sorted stills, identical for both pair members | 3 kinds × 1 family | 3 image calls |
| **Total** | | **70 video calls (840 video-s) + 3 image calls** |

## 3. Budget: Free-plan allowance (binding) and list-price equivalent

The owner decided on 2026-11-25 to stay on the Twelve Labs Free plan. Real expenditure is therefore **$0**, and the binding constraint is the workload allowance.

**The allowance.** The smoke test used 162 analysed video-seconds plus 2 image calls, which is about 3 % of the allowance (owner's dashboard). The allowance is therefore taken as ≥ 5,400 video-seconds. It is enforced by the ledger (`budget/AUTHORIZATION.json`):

- `total_video_seconds_cap` 5,100 (keeping ≈ 300 s in reserve);
- pilot cap 1,600 s;
- main cap 3,338 s.

Every attempt counts, retries and orphans included. Any provider 422 `workload_allowance_exhausted` or `usage_limit_exceeded` **halts** the run, and the request is re-sent on resume.

| Phase | Video-s | ≈ % of 5,400 s |
|---|---:|---:|
| Smoke (done) | 162 | 3.0 |
| Pilot stage 1 | 564 | 10.4 |
| Pilot stage 2 | 840 (+ 3 image calls; their allowance effect is unknown) | 15.6 |
| **After the pilot** | **1,566** | **29.0** |
| Left for the main study (cap) | 3,338 | 61.8, ≈ 278 twelve-second calls |

Whether the Free allowance resets monthly is **unknown**. If it does, the main study can run in a later cycle with the full allowance.

**List-price-equivalent ledger.** The dollar caps are kept as a guard in case the plan changes. Reservations include the 512-token output ceiling. The pilot totals, per settlement model:

| Settlement model | Actual-usage estimate (both stages) | Reserved (expected) | Reserved + 10 % retries | Fits the $2 pilot cap? |
|---|---:|---:|---:|---|
| A: list price | $0.74 | $1.23 | $1.35 | yes |
| B: + prompt tokens | $0.96 | $1.51 | $1.66 | yes |
| C: all input tokens (current ledger policy) | $2.36 | $3.25 | $3.58 | **no** |

The all-attempts-retried worst case is 3× the reserved figure. It is reported by `runner preflight` but is not the fit rule: the smoke test saw 0 retries in 16 calls, and every attempt is reserved individually at run time, so no cap can be exceeded.

**Owner decision.** On the Free plan, model C overstates a $0 spend. I recommend settling pilot reservations under **model A**, or B, as the dollar guard. If the account later moves to the $29 plan, reconcile against the invoice first.

## 4. Calibration gates

The gates separate **an invalid instrument** from **a valid instrument producing an extreme result**. Interior-ordering accuracy is never a pass/fail criterion, and event kinds are never chosen by their ordering accuracy.

### Stage-1 gates (evaluated before stage 2)

| Gate | Criterion | If it fails |
|---|---|---|
| **G1 Response validity** | Across all 47 stage-1 responses, ≥ 95 % are `valid` (≤ 2 non-valid); refusal + ambiguous + malformed ≤ 5 %. Per kind, ≤ 1 non-valid. | Stop. The response format is revised (a new prompt or format version) and re-tested. No stage 2. |
| **G2 Isolated-event recognition** (event-kind suitability) | Per kind: ≥ 3/4 recognition pairs both_correct **and** ≥ 7/8 individual answers correct. | The kind is excluded from stage 2 and from the main study. This is recorded before stage 2 runs. If no kind passes: stop. |
| **G3 Direction positive control** | Per direction kind: ≥ 3/4 pairs both_correct. | If both kinds fail: stop, because the instrument cannot register basic temporal change. If one fails: report it; the owner decides whether stage 2 proceeds. |
| **G4 Endpoint-only** | Descriptive. Interior endpoint videos are identical inputs, so we record bias only (which object, by colour, side and option position). Direction endpoint videos are answerable, so we report accuracy. | No gate. If direction endpoints are near-perfect, that confirms Condition A is solvable from endpoints, as designed. |

### Stage-2 interpretation rules (fixed now, before any ordering data)

1. **Validity of the ordering measurement.** The response-validity criterion G1 is applied again to the stage-2 videos. If ordering responses are > 10 % non-valid, the ordering *measurement* is invalid for that kind, whatever their accuracy.
2. **Extreme results are reportable, not failures.** With G1–G3 passed:
   - paired accuracy near 1 (ceiling) is a valid finding: order-sensitive within this regime;
   - near 0, or dominated by invariant outcomes, is also a valid finding: order-insensitive or biased.
   - Neither triggers a stimulus change.
   - The four pair outcomes are always reported, with the invariance direction broken down by colour, shape, side, option position and mention order.
3. **Separation as a factor.** Separation becomes a *confirmatory* main-study factor only if stage 2 shows a non-trivial range across gaps for at least one kind: paired accuracy differing by ≥ 0.25 between the extreme gaps, pooled over kinds and anchors (9 pairs per gap). Otherwise it stays an exploratory diagnostic. This is a design decision, not a hypothesis test, and with 9 pairs per gap it can easily be wrong.
4. **Phase sensitivity.**
   - Per video, we report the agreement between the base and ±0.5-s-shifted versions (12 comparisons: 6 shifted pairs).
   - Any disagreement is reported as sensitivity to sampling phase or absolute position.
   - If ≥ 3/12 disagree, the main study will include placement or phase as a nuisance factor (owner decision).
5. **Repeat stability.**
   - We report the agreement of the 4 repeats with their originals (the smoke test showed 3/3 identical).
   - Any disagreement means single-call answers are not reliable. The main study then needs repeated calls per video (cost ×k) or a probabilistic pair outcome, which is an owner decision with a new cost estimate.
6. **Unordered images** are reported descriptively: the bias with identical evidence, and whether answers mirror the video answers.

## 5. Stop rules during execution

- **Cap:** the ledger refuses any reservation beyond the pilot cap ($2) or the total cap ($10).
- **Errors:** pause if the HTTP error rate exceeds 20 % within the first 20 calls.
- **Allowance:** the runner halts automatically on any 422 `usage_limit_exceeded` or `workload_allowance_exhausted`, and the ledger refuses reservations beyond the video-seconds caps.
- **No mid-run changes:** no prompt or parameter changes during a run. Any change means a new frozen plan version.

## 6. Deliverables after the pilot

- `results/pilot/GATES-s1.md` (written before stage 2) and `results/pilot/PILOT-REPORT.md`;
- all raw and parsed responses, plus the ledger;
- a written list of design changes for the main protocol, frozen before any main-study stimuli are generated;
- a main-study power and cost proposal using the measured costs.

## 7. Owner decisions needed before authorising the pilot

1. Authorise the pilot phase (both stages; stage 2 only after the stage-1 gate write-up).
2. **The settlement model for the dollar guard:** A is recommended on the Free plan; B is the alternative. Under C the pilot does not fit $2.
3. Approve the allowance allocation: pilot 1,600 s, main 3,338 s, total 5,100 s.
4. Approve the gates above.
5. If known: does the Free allowance reset monthly?


## 8. Stage-2 revision: unordered-image control (APPROVED and applied 2026-11-25; see `docs/PREREG-STAGE2.md` §4 for the implemented algorithm, which supersedes the proposal below)

The integrity check I7 found two problems with the image sets built for `pilot-v1`:

1. About 13 of the 20 stills are duplicates of the rest frame.
2. The hash-sorted presentation order is, by chance, correlated with v1's chronology for 2 of the 3 sets (Kendall τ = 0.52 and 0.60 over the 6–7 non-rest stills).

Both pair members still receive the same list, so the order cannot make both answers correct. It could, however, bias the model toward an invariant answer favouring v1.

**Proposal.**

- Select stills with a stride-16 sampler from the gap-2-s pair. Onset asynchrony is 96 frames, which stride 16 divides, so v1 and v2 yield an identical multiset (18 stills); rest frames are de-duplicated to at most 2.
- Present them in an order whose precedence statistic between the two objects' stills is exactly 0.5, i.e. interleaved, so that neither object's stills systematically come first.
- Verify with I7, adding the requirement |τ| ≤ 0.2 against both members' chronologies.
- This changes only image files and the Stage-2 plan, never the video stimuli.
