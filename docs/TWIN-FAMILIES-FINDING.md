# Finding: "twin" families in every 16-family block (2026-11-26, after M1; no outcomes inspected)

## What was found

After M1 ran, its 64 requests turned out to use only **52 distinct video files**. Tracing this showed a property of `make_families` together with `balance_appearance`.

**The cause.** In every 16-family block, families come in **pairs that are the same stimulus with the internal object labels o0 and o1 swapped**. Swapping the labels complements all four role bits: side, event-A actor, option order and mention order. Complementing preserves parity, and the appearance map gives the complemented role vector the same colour and shape. So each twin pair has:
- the same two objects, on the same sides;
- the same object acting first;
- for interior kinds, the **byte-identical prompt** (24 of 24 interior twin groups);
- for direction kinds, the same scene, but the prompt's option order differs.

**The consequence.** A 16-family block contains **8 physically distinct families**, not 16. Balance across the four factors still holds over a block, but the twins are not independent observations.

| Set | Families | Distinct (kind, objects, first actor) | Affected? |
|---|---:|---:|---|
| Pilot Stage 2 (ordering) | 9 | 9 | **no** |
| Pilot Stage 1 | 20 | 19 | one recognition twin pair (P-pulse-002/003) |
| TR-1 (`tr1-v1`) | 16 | 8 | **yes**: every cell's 4 families are 2 scenes × 2 onset jitters |
| Note 13 main (`main-v1`) | 64 | 32 | **yes** |

## Note 13 main study

| Component | Families | What they really are |
|---|---|---|
| Interior | 48 | 24 distinct scenes. Each appears twice, at the two twins' anchors. |
| Twins with the same anchor | 5 pairs (2 in M1, 3 in M2) | exact duplicate requests: same files, same prompt |
| Twins with different anchors (the other 19 pairs) | | the same scene and prompt at two placements |
| Direction | 16 | 8 distinct scenes, with byte-identical video pairs and option order flipped in the prompt |
| Conditional-recognition candidates | 48 | 24 distinct |
| Image control | 48 requests | 24 distinct: twin requests are byte-identical (same stills, same order, same prompt). Lead = A iff option order = mention order, and complementing both bits preserves that |

**Twins are in the same stage.** Complementing four bits keeps parity, so both members of a twin pair always land in the same half-block. M1 therefore holds 12 interior scenes (24 families), and M2 holds the other 12.

**Effect on the frozen design.**
- The design's statistical unit, "48 independent families", is not correct. The pre-registered binomial test and Clopper–Pearson interval assume 48 independent units, but there are 24 distinct scenes, each observed at 1–2 placements.
- Temperature-0 calls are deterministic, so the 5 exact-duplicate pairs **must** give identical outcomes.

**M1 has executed:** 64/64 answered, no retries. M1 responses have **not** been scored, tabulated or inspected. Only execution status and accounting were read.

## TR-1 (already reported)

**The 0.25-s families were twins.** In each kind, the two families at a given duration are twins:

| Twin pair | Jitter | Outcome |
|---|---|---|
| T-rise-008 / T-rise-015 | +15 / +10 | correct / reversed |
| T-pulse-004 / T-pulse-011 | +5 / +0 | invariant-A or correct / reversed |

Each pair has the same scene and the same prompt, and they differ only by a 5-frame onset shift.

**Consequences:**
1. **Overstated independence.** TR-1's "4 independent families per cell" were 2 scenes × 2 onsets, so its exact intervals (computed on n = 4) overstate independence. `results/tr1/TR1-REPORT.md` needs a correction note. The report is yours to write; I have not edited it.
2. **The opposite of what TR-1 suggested.** TR-1 described the 0.25-s outcomes as "family-consistent". In fact, within each twin pair, **identical scene and prompt with onsets 5 frames apart gave different outcomes**, in both kinds. That is exploratory evidence *for* onset-phase sensitivity, and it strengthens the motivation for Note 14's Q2. It also means E1's two "reversed families" are two distinct scenes, which is fine.
3. **E1 can be checked against this.** E1's grid can test the TR-1 twin positions directly: T-rise-015's scene at onset 148 (its own) is on the grid, but 153 (T-rise-008's) is odd and not on the 2-frame grid.

## Options for the main study (owner decision; nothing changed)

1. **Keep the frozen stimuli and plans, and amend only the analysis, before any scoring.**
   - Unit = distinct scene (24). Primary estimand = scene-level paired accuracy, with one pre-designated member per twin pair (for example, the lower family index), n = 24.
   - The other twin is reported as a placement replicate; for the 5 same-anchor twins it is an exact repeat, which is a determinism check.
   - Interval and test on n = 24: the lower bound is 0.858 if all 24 are correct; H0 ≤ 0.25 is rejected at ≥ 11/24.
   - No additional calls are needed. M2 still runs as frozen.
2. **Rebuild M2 with 24 new distinct scenes** (one member per twin pair from new blocks), so that the study reaches 48 distinct scenes (12 from M1 + 36 new).
   - This changes the frozen design and stage boundaries. It costs about the same allowance as M2 plus a new freeze.
   - M1's twins would still count as 12 scenes.
3. **Keep the frozen design and analysis unchanged**, and report the twin structure as a limitation with cluster-aware intervals beside the pre-registered ones.

**My recommendation is option 1.** It is decided blind, costs nothing extra, and makes the estimand match what the stimuli actually are. The study then gives up the rev.-2 lower bound of 0.926 for 0.858.

## Note 14 E2 implication

E2's builder must use **one member per twin pair**. 16 distinct fresh families therefore need two half-blocks per kind (or one family from each twin pair across two blocks). I will add this to the proposal once you have decided.
