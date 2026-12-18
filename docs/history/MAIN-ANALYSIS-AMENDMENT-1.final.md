# Note 13 main study: analysis amendment 1 (outcome-blind)

**Status.** Approved by the owner on 2026-11-26 and frozen at tag `main-analysis-a1` before any main-study response was scored.
- The original freeze (tag `main-frozen`, `4002801`) is preserved unchanged, including `src/n13/main_analysis.py`.
- This amendment replaces only the unit of analysis and the statistics.
- **No stimulus, request, execution order or stage boundary changes.** The plan hashes still equal the frozen ones; this is tested.

## 1. Defect, discovery, blinding

**The defect.** `make_families` builds 16-family blocks by crossing four role bits: side, event-A actor, option order and mention order. Relabelling the internal objects (o0 ↔ o1) complements all four bits, and the appearance map assigns the complemented vector the same colour and shape. Each block therefore holds 8 **twin pairs**, and the twins in a pair are the same semantic scene:
- the same objects on the same sides;
- the same first actor;
- the same prompt text.

The twins differ only in internal labels and, for interior kinds, in the randomly assigned anchor.

**How it was found.** After M1 ran (2026-11-26), its 64 requests turned out to use only 52 distinct files.

**Blinding.** At discovery, only execution status (64/64 answered) and accounting had been read. No M1 response had been parsed for content, scored or tabulated, and none has been since.

## 2. Sample sizes

| | Original freeze | Amendment 1 |
|---|---:|---:|
| Interior-ordering units | 48 "families" | **24 distinct scenes** (12 in M1, 12 in M2) |
| Direction-control units | 16 | **8 scenes** |
| Image-control units | 48 | **24 scenes** (twin requests are byte-identical) |

**The twins:**
- **19 interior placement replicates:** the same scene and prompt at a different anchor.
- **5 exact duplicates:** the same anchor, so identical files and prompt (M-rise-013/014, M-region-000/015, M-region-001/002, M-region-007/013, M-pulse-004/013).
- **8 direction option-order replicates:** the same files, with the option order flipped.

Twins always fall in the same stage, and no scene is reused across stages or between the pilot, TR-1 and main sets. Two main scenes also occur in the engineering-only representative-v2 set, which produced no scientific data.

## 3. Primary realisation rule (deterministic, outcome-independent)

Within each semantic scene (`n13.scenes.scene_key`, built from physical attributes only), the family with the **lowest numeric index** is primary. The rule uses only the stimulus manifest.

**Counterbalancing of the 24 primary interior scenes** (`results/main/amendment1-audit.json`):

| Factor | Counts |
|---|---|
| Kind | rise 8, region 8, pulse 8 |
| Stage | M1 12, M2 12 (4 per kind per stage) |
| Event-A actor colour / shape | 6 each of 4 colours, 6 each of 4 shapes |
| Event-A actor side | 12 left, 12 right (4/4 per kind) |
| Correct answer listed first in v1 (answer order) | 12 / 12 (4/4 per kind) |
| Event-A actor mentioned first | 12 / 12 (4/4 per kind) |
| Anchor (temporal placement) | centre 9, onset 8, offset 7 |

**Anchor balance is not exact,** because the frozen anchors were assigned per family, not per scene. By kind: rise 3 onset / 4 centre / 1 offset; region 4/2/2; pulse 1/3/4. Anchor is a nuisance factor and is reported descriptively.

**The 8 primary direction scenes:** 4 per stage, each colour and shape twice, each side 4/4, answer order 4/4. Each pair contains both directions.

## 4. Statistical methods (changes in bold)

- **Estimand:** paired accuracy (strict) over executed **primary scenes**, with the valid-only rate alongside.
- **Test:** H0 ≤ 0.25 against H1 > 0.25, one-sided exact binomial at α = 0.025, on **n = 24** (the executed n if interrupted), with an exact Clopper–Pearson interval.
- **Is the guessing null still appropriate? Yes, as a reference null.** (Wording corrected 2026-11-26 at the owner's request. The test is unchanged.)
  - 0.25 is the paired accuracy expected under **independent, unbiased guessing** on each video. It is the H0 reference for the binomial test.
  - It is **not** a universal bound on order-insensitive strategies. Constant or position-based answering scores 0, but a responder reacting to non-order differences between members could, in principle, differ from 0.25.
  - The null does not depend on how units are defined. What the amendment restores is the independence of units, which the binomial requires.
- **Precision at n = 24:**

  | | |
  |---|---|
  | Reject H0 at | ≥ 11/24 |
  | 95 % lower bound if 24/24 / 23/24 / 22/24 | 0.858 / 0.789 / 0.730 |
  | Power vs 0.25 at true p = 0.5 / 0.6 / 0.7 | 0.73 / 0.95 / 0.996 |
  | P(lower bound ≥ 0.85) at p = 0.95 / 0.97 / 0.99 | 0.29 / 0.48 / 0.79 |

  At n = 48 the lower bound if all are correct would have been 0.926.
- **Secondary analyses (never independent units):**
  - **Placement replicates:** outcome agreement between primary and twin, and the list of changes (for example both-correct → invariant).
  - **Exact duplicates:** whether each response is identical, compared by the **physical object named**, since twins' internal labels are swapped. This is a repeatability check.
  - **Clustered:** all executed interior realisations, averaged within scene and then over scenes, with a cluster bootstrap over scenes (seed 13).
  - **Direction control:** the 8 primary scenes; option-order replicates reported separately.
  - **Image control:** scene level, with twin agreement reported as exact-duplicate repeatability.
  - **Conditional recognition:** the frozen M3 rule is family-level and is **unchanged**. If both twins qualify, their recognition requests are exact duplicates, and they are reported as such.
- **Unchanged:** kind and anchor breakdowns (on primaries), invariance direction, and the interruption rule (unexecuted ≠ failure).

## 5. Implementation and tests

- **Code:**
  - `src/n13/scenes.py`: scene key, plan audit, primary rule, balance audit;
  - `src/n13/main_analysis_a1.py`: the amended analysis.
- **Tests** (`tests/test_scenes.py`) cover:
  - a relabelled twin is detected as the same scene, while changing first actor, side or kind gives a different scene;
  - direction twins are the same scene;
  - main-v1 has 24 + 8 scenes;
  - 10 exact-duplicate requests in M1 + M2;
  - no scene reuse between M1 and M2, or between the pilot, TR-1 and main sets;
  - the primary rule is lowest-index and manifest-only;
  - the plan hashes are unchanged;
  - the amended analysis on synthetic responses: scene counts, the critical value, duplicate agreement compared on physical objects;
  - the n = 24 precision figures.

## 6. Note added after M2 (2026-11-26)

The frozen M3 rule was run mechanically on the M1 and M2 events, and it selected **no** conditional-recognition videos. Because it selects only families whose primary pair was not both-correct, that result necessarily discloses one aggregate: every executed primary realisation in M1 and M2 was both-correct.

- This disclosure is an unavoidable property of the frozen rule.
- It happened after this amendment was frozen (tag `main-analysis-a1`).
- Nothing else has been inspected.

`main-m3` therefore holds only the 48 image calls.
