# Note 13 main study: freeze record (pre-execution)

**Authorisation and scope.** Owner authorisation of 2026-11-26 (`budget/AUTHORIZATION.json` → `approvals`), covering:
- the design: `docs/MAIN-STUDY-PROPOSAL.md` rev. 2 (48 families);
- execution: `docs/NOTE13-STAGED-EXECUTION.md` rev. 3.

This record is written before any main-study request is sent. The results of every check are in `results/main/freeze-checks.json`.

## 1. Frozen artefacts

| Artefact | Path | sha256 |
|---|---|---|
| Stimuli manifest | `stimuli/main-v1/manifest.jsonl` | `e0b3ff9b65eb…` |
| Assignment and balance audit | `stimuli/main-v1/assignment.json`, `balance_audit.json` | `543c1ac87460…` |
| Image control v2 | `stimuli/main-v1/image_sets_v2.json`, `images-v2/` | `425096134631…` |
| Plan M1 | `plans/main-m1` | `1c868f340b01…` |
| Plan M2 | `plans/main-m2` | `4f18aeaf79ac…` |
| M3 candidate pool | `plans/main-m3-candidates` | `90f51944601d…` |
| M3 derivation rule | `src/n13/main_plans.py` (`derive_m3`) | at the freeze tag |
| Analysis | `src/n13/main_analysis.py` | at the freeze tag |
| Builder | `src/n13/main_build.py` | at the freeze tag |

## 2. Stage boundaries and execution order

| Stage | Requests | Video-s | Order |
|---|---|---:|---|
| M1 | 24 primary pairs (even-parity half of each interior block) + 8 direction pairs | 768 | presentation_order(seed 13131001) |
| M2 | the other 24 primary pairs + 8 direction pairs | 768 | presentation_order(seed 13131002) |
| M3 | ≤ 5 conditional-recognition pairs, selected by the frozen rule, then 48 image calls | ≤ 120 | candidate order (seed 13131003; images 13131004) |

**Between stages:** no scoring, tabulation or inspection. The M3 derivation is the single mechanical exception, and it emits only the derived plan.

## 3. Accounting treatment

**Conditional-recognition videos:**
- These are video calls, 12 billable seconds each, in phase `main`.
- They count towards the main phase cap (1,716 s), the global video-seconds cap (5,100 s) and the list-price cap.
- At most 10 videos (120 s, ≈ $0.06 list-price).

**Image-control calls:**
- 48 calls of 10 PNG stills each, in phase `main`.
- They are recorded at **0 video-seconds**: the ledger counts only analysed video duration.
- Their **list-price** is charged at the image-token rate, under a conservative ceiling of 440 tokens per image. That is ≈ $0.007 per call and ≈ $0.35 in total.
- Their effect on the **provider allowance** is unknown. They run last in M3, so the settled reading after M3 shows any effect.

**Retry margin (runner preflight, unchanged):**
- The planned video-seconds × 1.1 must fit both the remaining phase cap and the remaining global cap.
- The dollar estimate × 1.1 must fit the phase list-price cap ($3.00) and the total cap ($10).

**Monetary:** $0 on the Free plan, with no paid tier.

**Observed after execution (operational record, 2026-11-26).** The 48 M3 image calls used **0 ledger video-seconds**, yet they moved the provider dashboard from 43 % to 50 %: about 7 points, or roughly 0.15 points per call. So image inputs do consume the Free-plan workload allowance. Anyone reproducing this should budget for it. It does not affect any scientific result.

## 4. Verification

All checks pass (`results/main/freeze-checks.json`):

- **Build:** 224 videos, 112 pairs. Every source and decoded check passes:
  - frame count and multiset;
  - open/close and endpoint equivalence (D5, D10);
  - decoded reversal for direction pairs (D11);
  - pixel oracle matches the key (6b).
- **Image sets:** all 48 v2 image sets pass (identical lists for both members, lead-object precedence exactly 0.5).
- **Rebuild:** an independent rebuild is byte-identical (manifest, assignment, image sets, every video and PNG).
- **Counterbalancing** (`balance_audit.json`):
  - every half-block has 4/4 on each of its four binary factors, including the direction block;
  - anchors are 8/8/8 per stage and 16/16/16 overall;
  - the image lead object is 24/24, crossed exactly with actor and side within each kind;
  - colour counts are balanced per stage. Exact colour × role balance holds over M1 ∪ M2 only.
- **Integrity:** I1–I7 and M1–M7 pass for main-m1, main-m2 and main-m3-candidates.
- **Preflight (M1):** fits the 1,716-s phase cap, the 5,100-s global cap and the $3 / $10 caps, with the 10 % retry margin. M2 is refused as not authorised, as intended.
- **Dashboard:** 27 % (settled, owner-reported 2026-11-26). The M1 gate projects 50.7 % ≤ 60 %.
- **Tests:** 95/95 pass.

**Error found and corrected before the freeze.** The first build split the direction block using a wrong option-order bit (the options there are direction labels), so option order was unbalanced between its halves. The bug was fixed, a test was added, and the set was rebuilt before any plan was frozen.
