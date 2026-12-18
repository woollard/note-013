# Note 13 main study: results (final, 2026-11-26)

**Sources.**
- Analysis: amendment 1 (`docs/MAIN-ANALYSIS-AMENDMENT-1.md`, frozen at tag `main-analysis-a1` before scoring), run on M1–M3 → `results/main/main-analysis-a1.json`.
- Design: `docs/MAIN-STUDY-PROPOSAL.md` rev. 2, with stimuli and plans frozen at tag `main-frozen`.
- The original family-level analysis is kept only as a superseded record (`main-analysis-original-superseded.json`). Its unit is invalid.

## Execution

| Stage | Requests | Answered | Ledger-s | List-price | Dashboard after (settled) |
|---|---:|---:|---:|---:|---|
| M1 | 64 video | 64 | 768 | $0.380 | 35 % |
| M2 | 64 video | 64 | 768 | $0.379 | 43 % |
| M3 | 48 image (0 recognition videos: none qualified under the frozen rule) | 48 | 0 | $0.346 | 50 % (image calls used ~7 points with 0 video-s) |
| **Main total** | 176 | **176** | **1,536** | **$1.105** | |

**Execution quality:** there were no retries, errors or invalid responses. All 176 requests were answered, and all 48 + 16 video answers were valid. Monetary spend was $0.

## Primary result (unit = distinct scene)

| | Result |
|---|---|
| Paired accuracy, 24 primary interior scenes (strict = valid-only) | **24/24** |
| 95 % exact interval | **0.858–1.000** |
| One-sided exact binomial vs 0.25 | p = 3.6 × 10⁻¹⁵; rejection needed ≥ 11/24 |
| Counterfactual sensitivity / individual accuracy | 24/24 / 48/48 |
| Outcome classes | 24 both-correct; 0 reversed; 0 invariant; 0 incomplete |
| By kind (rise / region / pulse) | 8/8 · 8/8 · 8/8 |
| By anchor (onset / centre / offset) | 8/8 · 9/9 · 7/7 |
| By stage (M1 / M2) | 12/12 · 12/12 |

**Interpreting the 0.25 baseline.** It is the paired accuracy expected under **independent, unbiased guessing** on each video: each answer is either option with probability 0.5, independently across the pair. It is a reference null for the binomial test. It is **not** a universal bound on strategies that ignore temporal order: a responder that reacted to some non-order feature that happens to differ between pair members could in principle exceed it. Constant or position-based answering scores 0.

## Twins (not independent; reported separately)

| Twin type | Result |
|---|---|
| Placement replicates (19 scenes; same scene and prompt, different anchor) | 19/19 outcomes agree (all both-correct) |
| Exact duplicates (5 scenes; identical inputs) | 10/10 videos gave an identical answer (compared by the physical object named) |
| All 48 interior realisations, aggregated within scene | scene-mean paired accuracy 1.00. The cluster bootstrap is degenerate at ceiling and gives no interval |

## Controls (secondary)

**Direction control:** 8/8 primary scenes both-correct (16/16 valid). The 8 option-order replicates are all both-correct as well.

**Image control** (24 scenes, exploratory; the same stills go to both members, so accuracy is undefined):
- The answer named the object whose stills came first in **18/24** (0.75; descriptive 95 % interval 0.53–0.90). This held equally for lead = event-A actor (9/12) and lead = the other object (9/12).
- The event-A actor was named 12/24 times, the first-listed option 10/24 and the first-mentioned object 12/24.
- The twin requests, which are byte-identical, gave identical answers in 24/24.
- So answers to unordered stills tend to follow the order of presentation. This is consistent with the pilot's 3/3, and it is exploratory.
- **For the manuscript** (owner, 2026-11-26): this control shows **sensitivity to the order in which stills are presented**, as behavioural evidence. It does **not** show an absence of temporal-reasoning capability, and it says nothing about the model's internal mechanism. Keep behavioural claims separate from mechanistic ones.

**Conditional recognition:** none was run, because no primary pair failed.

## Precision statement

With 24 independent scenes all correct, the data support a paired accuracy of **at least 0.86** (95 % lower bound) for 2-s events at 6-s onset asynchrony.

The rev.-2 design's 0.93 bound assumed 48 independent families, which the stimuli did not provide.

## Limitations (for the note)

1. **Twin construction.** Each 16-family block held 8 distinct scenes, so the unit was corrected blind to outcomes. One aggregate was later disclosed mechanically by the M3 rule, after that amendment was frozen.
2. **Anchor imbalance.** Among the primaries, anchors are imbalanced (9 / 8 / 7, and uneven within each kind).
3. **Pilot Stage 1** contains one recognition twin pair and one direction twin pair. Pilot ordering (9 scenes) is unaffected.
4. **Scope.** The claims are behavioural and system-level only. The provider's preprocessing is unknown, and no sampling rate is inferred.
