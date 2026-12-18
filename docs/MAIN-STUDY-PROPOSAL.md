# Main-study proposal, revision 2 (NOT authorised; for owner review)

**Revision 2, 2026-11-25.** This revision follows the owner's instruction to optimise the remaining experiments for informative findings rather than precision at an already observed ceiling.

**Changes from revision 1:**

- 96 families → **48** (one complete 16-family block per event kind).
- The direction control is reduced to one block.
- The image control is scaled to all 48 families.
- The gap-0 extension is **dropped**.
- The temporal-resolution work moves to its own calibration proposal (`docs/TR-CALIBRATION-PROPOSAL.md`).
- The allocation is set jointly with that proposal in `docs/ALLOCATION.md`.

Nothing here has been built, frozen or run.

## 1. What the pilot established

| Capability | Pilot result |
|---|---|
| Response format | 120/120 valid; deterministic at temperature 0 (6/6 repeats byte-identical) |
| Isolated-event recognition (2-s events) | 24/24 |
| Direction (endpoint) control | 16/16 |
| Interior ordering, 2-s events, asynchrony 2–6 s | 27/27 pairs, 9/9 families; no invariant answers |
| Phase / position perturbation (±0.5 s) | 12/12 matched agreement |
| Separation effect | none observable; exploratory only |

In this regime the main study is a **confirmation and estimation** exercise. The informative open question is where the behaviour breaks down, and the temporal-resolution calibration addresses it.

## 2. Primary estimand (unchanged)

**Family-level paired accuracy at 6-s onset asynchrony** (gap 4 s; 2-s events; 12-s clips). This is the proportion of independent families whose single primary counterfactual pair is answered correctly in **both** members.

- **Why this estimand:** a constant-answer strategy scores 0, and uniform guessing scores 0.25. One pair per family makes families independent Bernoulli units. A 6-s asynchrony is the most sampling-robust choice (`docs/SAMPLING-AND-POSITION.md`).
- **Interval:** exact Clopper–Pearson 95 %.
- **Confirmatory test:** H0 paired accuracy ≤ 0.25 vs H1 > 0.25, one-sided exact binomial, α = 0.025. It is expected to reject decisively; the substance is the estimate and its lower bound.
- **Secondary measures (estimation only):**
  - counterfactual sensitivity;
  - individual accuracy;
  - the four outcome frequencies;
  - invalid / ambiguous / refusal counts, kept separate.

## 3. Design

| Element | Specification | Videos | Video-s |
|---|---|---:|---:|
| Primary families | **48 fresh families**: 16 per kind (rise, region, pulse), **one complete 16-family block per kind**. Exact colour × shape × role balancing and full crossing of side × event-A actor × option order × mention order hold within each block. New master seed, fixed at freeze. 1 pair per family at gap 4 s. | 96 | 1,152 |
| Block placement (nuisance) | onset / centre / offset anchors at 5 / 5 / 6 per block, rotated across kinds to give 16 / 16 / 16 overall | — | — |
| Direction positive control | **one 16-family block** (vertical kind; both members). An in-session instrument and drift check, not confirmatory. The approach kind is dropped: it duplicated vertical in the pilot (8/8 each). | 32 | 384 |
| Conditional recognition | Each family whose primary pair is not both-correct gets its recognition pair (2 videos) run afterwards, to separate recognition failure from ordering failure. Pre-registered; paid from the contingency. | ≤ 10 | ≤ 120 |
| Balanced unordered-image control | **All 48 families** (16 per kind), image-control v2. The lead object is an exactly balanced block factor: in each block, 8 families lead with the event-A actor and 8 with the other object, crossed with actor identity and side. This is an **exploratory** test of the pilot's 3/3 "answer follows presentation order". | 48 image calls | 0 |
| Retry contingency | timeouts / 429 / 5xx only, per the existing runner policy | ≤ 5 | ≤ 60 |
| Fixed parameters | as in the pilot: `pegasus1.6`, temperature 0, max_tokens 512, `pattern` schema, seeded order with pair members never adjacent | | |

**Confirmatory versus exploratory.**

- *Confirmatory:* the primary estimand and its test.
- *Exploratory:* kind differences (16 per kind), block anchor, invariance direction, the direction control, image-control presentation-order following, and conditional recognition.
- Separation is not a factor, and **no gap-0 arm** is included.

## 4. Sample-size justification

Exact Clopper–Pearson 95 % lower bounds:

| Families n | LB if n/n | LB if n−1 | LB if n−2 | P(LB ≥ 0.85), true p = 0.95 | P(LB ≥ 0.85), true p = 0.97 |
|---:|---:|---:|---:|---:|---:|
| 16 (per kind) | 0.794 | 0.698 | 0.617 | — | — |
| **48** | **0.926** | **0.889** | **0.857** | **0.57** | **0.83** |
| 96 (rev. 1) | 0.962 | 0.943 | 0.927 | 0.89 | 0.99 |

**What n = 48 buys and gives up:**

- It is the smallest design with a complete counterbalanced block for every kind.
- If every family succeeds, the 95 % lower bound is **0.93**; that is a precise enough statement of near-ceiling behaviour for a note.
- It gives up the rev.-1 guarantee of a ≥ 0.85 bound at a true rate of 0.95 (0.57 vs 0.89).
- The confirmatory test against 0.25 (reject at ≥ 19/48) keeps power at 0.94 for a true rate of 0.5 and ≥ 0.999 above 0.6.

## 5. Allocation (see `docs/ALLOCATION.md`)

| Item | Video-s | List-price equivalent (A) |
|---|---:|---:|
| Primary pairs (96 videos) | 1,152 | ≈ $0.57 |
| Direction control (32 videos) | 384 | ≈ $0.19 |
| Image control (48 image calls) | 0 | ≈ $0.35 |
| Contingency: conditional recognition + retries | 180 | ≤ $0.09 |
| **Proposed main cap** | **1,716** (rev. 1: 3,338) | **≈ $1.20** |

- **Monetary:** $0 (Free plan).
- **Freed allocation:** the 1,622 freed video-seconds are **not** reallocated automatically. `docs/ALLOCATION.md` proposes how much of the reduction the temporal-resolution calibration would use (it needs its own approval) and holds the rest in reserve.
- **Stop rules:**
  - The main stage runs only if the dashboard gate in `docs/ALLOCATION.md` §4 is met.
  - If failing families exceed the contingency (more than ~5 families), conditional recognition stops at the cap and the owner is asked; that many failures would itself be the finding.
- **Image calls:** it is unknown whether image calls consume workload allowance. The 48 image calls run as the last block of the main stage, after the video calls.

## 6. Dropped / moved

- **Gap-0 separation diagnostic:** dropped (owner decision). The pilot's 9/9 at gap 0 already suggests ceiling.
- **Temporal-resolution study:** moved to `docs/TR-CALIBRATION-PROPOSAL.md`, as an inexpensive calibration whose results inform whether Note 13 is published as one note or two. No commitment to a second note is made.

## 7. Risks

- **Ceiling is the expected outcome.** The main study then establishes a lower bound of about 0.93 on order sensitivity at multi-second scale.
- **Provider drift.** Every request records the requested model. The direction control, run in the same session, detects gross drift.
- **Unknown preprocessing** remains. Claims stay at the level of system behaviour.
- **Allowance accounting is not proportional to video-seconds** (`docs/ALLOCATION.md` §2). The ledger caps and the dashboard gate protect the reserve.

## 8. Decisions requested

1. Approve the revised design: n = 48, one block per kind, the direction control at one block, conditional recognition, and the balanced image control on all 48 families.
2. Approve the proposed main cap of 1,716 video-s (a reduction from 3,338).
3. Approve the stage order and dashboard gate in `docs/ALLOCATION.md`.
