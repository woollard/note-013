# Note 13 main study: staged execution plan (rev. 3, 2026-11-26; APPROVED by owner 2026-11-26 — M1 authorised; M2, M3 each need a settled reading and authorisation)

**Scope.** This revises only the *execution plan* of the main study. The scientific design is the 48-family design of `docs/MAIN-STUDY-PROPOSAL.md` rev. 2, retained unchanged on the owner's instruction (2026-11-26). The phase cap stays at 1,716 video-s and $3.00 list-price, with $0 monetary spend.

Nothing has been built, frozen or run. All figures come from `python3 -m n13.planning` → `results/planning-r6.json`, which is offline arithmetic only.

## 1. Principles

1. **Freeze everything before any inference.** One freeze covers:
   - the stimuli;
   - the complete request manifest (every stage, plus the pool of conditional-recognition candidates);
   - the global execution order;
   - the stage boundaries;
   - the conditional-recognition selection rule;
   - the analysis code.

   This is one tag. Nothing is re-frozen between stages.
2. **Stages are predetermined and resource-driven only.** Stage membership and order are fixed at freeze. The single question asked between stages is whether the allowance gate (§4) passes, and its only inputs are the dashboard reading and the stage cap.
3. **Results stay blind between stages.** Between M1 and M2, nobody scores, tabulates or inspects responses. The runner writes raw `events.jsonl` and accounting only.
   - The one mechanical exception is the M3 conditional-recognition selection (§3). Its script emits request IDs only, never aggregate results.
4. **Every stage is a balanced sub-design**, so an interruption leaves an interpretable, balanced subset.
5. **Interruptions are reported, not repaired** (§5).

## 2. Stage contents

The design unit is a 16-family block per kind. Within a block, side × event-A actor × option order × mention order are fully crossed (2⁴). Each block is split by parity into two **half-blocks** of 8, each a 2⁴⁻¹ fraction (resolution IV). In each half-block every one of those four factors is balanced 4/4, and no main effect is aliased with any two-factor interaction.

| Stage | Contents | Videos | Planned video-s | Stage cap (planned × 1.1) |
|---|---|---:|---:|---:|
| **M1** | Even-parity half-block of each kind (rise, region, pulse): 24 families × 1 primary pair; even half of the direction block (8 families × 2) | 48 + 16 = 64 | 768 | 845 |
| **M2** | The complementary (odd-parity) halves: 24 families × 1 pair; 8 direction families × 2 | 64 | 768 | 845 |
| **M3** | Conditional recognition (≤ 10 videos, frozen selection rule), then the 48 balanced image-control calls | ≤ 10 + 48 image | ≤ 120 | 132 |
| **Total** | 48 families; direction block 16; image control 48 | ≤ 138 + 48 image | ≤ 1,656 | phase cap **1,716** |

**How the stages fit the phase cap.**
- Each stage passes the runner's unchanged 10 % retry-margin preflight inside the 1,716-s phase cap:
  - before M2: 768 + 845 ≤ 1,716;
  - before M3: 1,536 + 132 ≤ 1,716.
- Retries are paid from the remaining 60 s of the phase cap.

**Ordering within stages.**
- Within M1 and M2, requests follow the frozen seeded presentation order, with pair members never adjacent.
- Direction-control videos are interleaved within each stage. That makes them a per-stage drift check, because the stages run on different occasions.

**What each stage gives up.**
- Exact colour × shape × role balance holds over a complete block only, so it holds for M1 ∪ M2 but not for M1 alone. This is the same limitation as in TR-1, and it is reported with any partial result.
- Block-placement anchors (onset / centre / offset at 5 / 5 / 6 per block) are split as evenly as the fraction allows. The per-stage counts are fixed at freeze and recorded.

## 3. Conditional recognition (M3)

- **Candidate pool.** Recognition pairs for all 48 families are built and frozen as a candidate pool at the main freeze.
- **Selection.** After M2 ends, a frozen script derives `main-m3` from the M1 and M2 outcomes. It takes the families whose primary pair is not both-correct, in frozen presentation order, and stops at 5 families (10 videos).
  - Any further qualifying families are listed in the plan as **not executed (contingency limit)**.
  - This is the same mechanical derivation pattern as `tr1-b-gated`: the plan, its parent's hash and the not-executed list are all recorded.
- **Ordering and conditionality.** Conditional recognition depends on outcomes by design: it is pre-registered rev. 2 content, not a staging decision. It sits in the last stage, so it cannot influence any stage boundary.
- **Image calls.** The image calls come after the conditional-recognition videos, as in rev. 2, because their allowance effect is unknown.

## 4. Allowance gate and the maximum safe stage size

- **Readings.** Dashboard readings are the owner's, taken at least 15 minutes after the previous stage ends and recorded in `budget/AUTHORIZATION.json` before the next stage starts.
- **Thresholds (kept, as instructed).**
  - **Projected ceiling:** a stage starts only if *reading + stage cap × r / 100 ≤ 60 %*.
  - **Observed stop:** a reading at or above **50 %** stops further inference.
- **Rate.** This plan applies the **worst observed rate r = 2.8** points per 100 ledger-s to *every* stage. That is stricter than the r5 rule, which after TR-1b would allow r = 1.17.

**Maximum safe stage size at the current reading (27 %).**

| | Value |
|---|---:|
| Maximum stage cap | (60 − 27) / 2.8 × 100 = **1,178 ledger-s** |
| Maximum planned (no-retry) seconds under the runner margin | 1,178 / 1.1 → **1,070 s** (89 twelve-second videos) |
| If the true reading is 27.5 % (rounding) | 1,160-s cap |

**The same limit at later readings:**

| Reading | 30 | 35 | 36 | 37 | 40 | 43 | 45 | 47 | 49 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Maximum stage cap (s) | 1,071 | 892 | 857 | 821 | 714 | 607 | 535 | 464 | 392 |
| Maximum planned (s) | 973 | 810 | 779 | 746 | 649 | 551 | 486 | 421 | 356 |

**Why the whole main study cannot run as one stage.** Its 1,716-s cap exceeds 1,178 s, so it must be staged. M1's 845-s cap passes at 27 % (projection 50.7 %). M2 passes only if the reading after M1 is **≤ 36 %**.

**Projection from 27 %.** The current reading is 27 %. Each reading is the true value rounded to the nearest point.

| True rate (points per 100 s) | After M1 | M2 gate | After M2 | M3 gate | After M3 |
|---|---:|---|---:|---|---:|
| 0.91 (TR-1b lower) | 34 | passes (57.7) | 41 | passes | 42 |
| **1.04 (TR-1b observed)** | **35** | **passes (58.7)** | **43** | **passes** | **44** |
| 1.17 (TR-1b upper) | 36 | passes (59.7) | 45 | passes | 46 |
| 2.8 (stress) | 49 | **blocked** (72.7) | — | blocked | — |

- At TR-1b's measured rate, the full main study completes at about **44–46 %**.
- At the stress rate it stops after M1, with 24 balanced families executed.

## 5. If execution is interrupted

If any stage is blocked by the gate, or by the 50 % stop, or refused by a ledger cap:

1. **Report it as incomplete.** The report states, in its first section, the planned stages, the executed stages, the blocking reading and projection, and the list of requests not executed.
2. **Nothing is imputed.** Unexecuted requests are never counted as failures.
3. **The primary estimand is computed on the executed families,** with exact intervals on the executed n.

   | Executed families | 95 % lower bound if all correct | if n − 1 | Rejects 0.25 at |
   |---:|---:|---:|---:|
   | 24 (M1 only) | 0.858 | 0.789 | ≥ 11/24 |
   | 48 (M1 + M2) | 0.926 | 0.889 | ≥ 19/48 |

4. **What a partial result supports.** An M1-only result is still a balanced 2⁴⁻¹ fraction per kind, but without exact appearance balance, and the report says so. Kind comparisons (8 per kind) are descriptive.
5. **If M3 does not run,** conditional recognition and the image control are reported as not executed.
6. **Resuming** a blocked stage needs a new owner decision and a fresh dashboard reading. The frozen plan does not change.

## 6. Accounting

| | Video-s | List-price (model A, ≈ $0.0059 per 12-s call; ≈ $0.0073 per image call) | Monetary |
|---|---:|---:|---:|
| M1 | 768 | ≈ $0.38 | $0 |
| M2 | 768 | ≈ $0.38 | $0 |
| M3 | ≤ 120 + 48 image | ≈ $0.41 | $0 |
| **Main total** | **≤ 1,656** (cap 1,716) | **≈ $1.17** (cap $3.00) | **$0** |

- **Ledger after the main study:** 2,622 + 1,656 = 4,278, within the global 5,100.
- **Note 13 cumulative list-price:** ≈ $2.50, within the $10 total.

## 7. Work needed before execution (offline; needs approval to start)

1. Build the 48 fresh families (new master seed), the direction block, the 48 recognition-candidate pairs and the 48 image-control assets. Run the existing source and decoded verification on all of them.
2. Freeze the plans: `main-m1`, `main-m2`, `main-m3-candidates`, the selection script, and the analysis (an extension of `stage2.py` with the interruption rules of §5). Run the integrity checks on each plan.
3. Update `AUTHORIZATION.json` only on approval. The intended entries are main phase cap 1,716 s / $3.00 and plans [main-m1, main-m2, main-m3]; the main phase stays unauthorised until then.

## 8. Decisions requested

1. Approve the staged execution plan (M1 / M2 / M3, half-block stages, worst-case r = 2.8 at every stage, blind between stages).
2. Approve the offline build and freeze in §7. No inference is requested by this document.
