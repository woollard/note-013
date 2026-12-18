# Experimental Note 13: The Order of Things

**Counterfactual temporal sensitivity in video-native foundation models (Twelve Labs Pegasus 1.6)**

State: offline phase only. Nothing has been run against the API, and nothing is frozen.

**Phase boundaries:**

| Phase | Purpose |
|---|---|
| Smoke | engineering validation |
| Pilot | exploratory calibration |
| Main | confirmatory |

Data from one phase is never reused in another.

## Revision r2 (2026-11-25, after owner review of offline-v1)

The owner decided the following; this revision supersedes the text below where they conflict.

- **Spin dropped.** `INTERIOR_KINDS = (rise, region, pulse)`. The spin code is retained under `RETIRED_KINDS` for reference only.
- **Equal-luminance palette (v2).**
  - Colours: red (227,23,23), green (33,132,49), blue (38,102,253) and purple (176,46,232). All have relative luminance 0.170 (CIELAB L* 48.3).
  - They sit on a light-grey background with luminance 0.61, so every object has the same 3.0:1 luminance contrast.
  - The closest pair is blue–purple, at CIELAB ΔE = 42.
  - Yellow and orange were rejected because at equal luminance they render as olive or brown.
- **Exact appearance counterbalancing.**
  - Within every block of 16 families, colour and shape are assigned through a full-rank GF(2) map of each object's role bits (actor, side, option-first, mention-first) (`stimuli.balance_appearance`).
  - As a result, every colour and every shape occurs equally often in every role, and every colour × shape combination occurs exactly twice.
  - The two objects of a family always differ in both colour and shape.
  - Exactness holds per whole block, so scientific sets must use multiples of 16 families.
  - This replaces per-family random draws.
- **12-s videos retained.** The event kind / item family distinction is retained.
- **Numbering.** This is Note 13; Note 12 is complete. The numbering note in §2 is withdrawn.
- **Sampling robustness and separation × position:** see `docs/SAMPLING-AND-POSITION.md`.
  - 2-s events keep the order answer recoverable under every simulated sampler, but 1-s events do not.
  - Exact sampled equivalence requires the sampler stride to divide d + g. A 6-s asynchrony is exact under the most samplers.
  - The total edge rest a + c is a deterministic function of separation at fixed T and d.
  - The recommended placement design is mixed-anchor.
- **Runner and plans.** Described in `src/n13/runner.py`, `src/n13/plans.py` and `docs/API-WIRE-SPEC.md`.
- **Scope of claims (owner, r3).** The study measures *behavioural temporal sensitivity of the Pegasus video-analysis system*: ingest, preprocessing and model together. It does not isolate the model's internal temporal reasoning. Four levels are always kept distinct:
  1. exact decoded-frame multiset equivalence at submission;
  2. sampled-frame multiset equivalence under specified simulated samplers;
  3. recoverability of the correct answer under simulated sampling;
  4. unknown provider-side preprocessing.
- **Endpoint-only control (owner, r3).** Answer *validity* is scored apart from *correctness*. Interior endpoint videos carry no intended ordering information: chance-level answers and invariant preferences both fit the intended control, and above-chance agreement with the event-A actor triggers a leakage investigation. Direction endpoint videos remain answerable by design.
- **Unordered-image control (owner, r3).** Both pair members receive one identical image list and question. The current hash-sorted lists happen to correlate with v1 chronology in 2 of 3 pilot sets (Kendall τ 0.52 and 0.60 over the non-rest stills), and about two-thirds of the stills are duplicate rest frames. A revision is proposed for Stage 2 (`docs/PILOT-PROTOCOL-v2.md` §8).
- **Stimulus set.** `representative-v2` (seed 13004, prefix R2) supersedes `representative-v1`, which is reproducible only at tag `offline-v1`.

---

## 1. Question and estimands

When Pegasus answers a question about events, does its answer track **temporal organisation**, or the **aggregate visual evidence** in the frames? We separate two kinds of sensitivity:

- **Endpoint sensitivity:** Condition A, direction reversal. It is solvable from the first and last frames.
- **Interior-order sensitivity:** Condition B. The endpoints are identical, and so is the frame multiset; only the order of two interior events differs.

For a binary counterfactual pair (v1, v2) with oracle answers A ≠ B, there are five pair outcomes:

| Outcome | v1 → | v2 → |
|---|---|---|
| both_correct | A | B |
| both_incorrect | B | A |
| invariant_A | A | A |
| invariant_B | B | B |
| incomplete | any non-valid response | |

From those outcomes, computed over complete pairs:

- paired accuracy = both_correct;
- individual accuracy = both_correct + ½·(invariant_A + invariant_B);
- counterfactual sensitivity = both_correct + both_incorrect.

"Strict" variants put incomplete pairs in the denominator. Labels are **semantic** (an object id or a direction), never an option position.

**Reference baselines.** These are exact, and `stats.enumerate_uniform` checks them by brute force:

| Strategy | Individual | Paired | Sensitivity |
|---|---|---|---|
| Uniform independent | 0.50 | 0.25 | 0.50 |
| Constant answer | 0.50 | 0 | 0 |

Note that a model can be fully sensitive and still always wrong (both_incorrect). They are reference points, not null models of Pegasus's error distribution.

## 2. Terminology (a proposed fix to the brief)

The brief uses "stimulus family" in two senses. We split them:

| Term | Meaning | Examples |
|---|---|---|
| **event kind** | the visual action | `rise`, `region`, `spin`, `pulse` (interior); `vertical`, `approach` (direction) |
| **item family** | one independently seeded configuration: the two objects (colour, shape, side), which object performs event A, option order, mention order | `R-rise-000` |

An item family is **the statistical unit**. Every variant derived from it (pair members, separation levels, offsets, controls, coherence variants) is clustered within it.


## 3. Stimuli

### 3.1 Scene

- **Canvas:** 640×360 (16:9) at 24 fps; T = 288 frames (12 s).
- **Background and objects:** a mid-grey background with a ground line. Two objects with equal area (circle, square, triangle or diamond; reference radius 30 px), with distinct colours and shapes. Each is described as "the ⟨colour⟩ ⟨shape⟩" (two redundant cues).
- **Rest positions:** x = 0.30 W and 0.70 W, at y = 0.72 H.
- **No text, clock or noise:** there is no text in the frame, no clock and no noise.
- **Determinism:** a frame is a pure function of a hashable state (`scene.render`, 4× supersampled and then BOX-downsampled). Identical states are therefore byte-identical frames wherever they occur.

### 3.2 Condition B: interior event ordering (primary)

`v1 = R^a · E_A · R^g · E_B · R^c` and `v2 = R^a · E_B · R^g · E_A · R^c`, where:

- R is the single rest frame (both objects at rest);
- E_X is X's event, with the other object at rest.

E_X therefore contains the same frames in both videos, so the multisets are equal by construction. Opening (R^a) and closing (R^c) are identical, and the first and last frames are both R.

Each event is out → hold → back: ramp 12 frames, hold 24, ramp 12, so d = 48 frames (2 s). Progress is eased, and every event frame is strictly displaced. **The hold plateau is deliberate:** it means a sparse sampler sees the displaced state (§3.3).

The candidate event kinds:

| Kind | Action | Question | Prior assessment |
|---|---|---|---|
| `rise` | moves up 0.36 H and back | "Which object moved upward first?" | strongest signal; ~5.9k px change |
| `region` | slides 0.20 W into a central outlined box and back | "Which object entered the outlined box first?" | strong; the box adds a scene element |
| `pulse` | grows to 1.6× and back | "Which object grew larger first?" | strong; ~4.6k px |
| `spin` | turns 60° and back (with a white marker so circles show rotation) | "Which object turned first?" | **weak**: only ~300 px change for circles; at risk of recognition failure (§6) |

Two further kinds were considered and not built: a **temporary colour change** (rejected because colour is the identity cue) and **mixed kinds within a pair** (e.g. "did the red circle rise before the blue square grew?"), which is a possible later extension.

### 3.3 Temporal separation (Condition C)

The separation is the gap g between event offset and next onset, with T, d, the frame count, the fps and the scene fixed. The layout is `a = ⌊(T − 2d − g)/2⌋ + offset` and `c = T − 2d − g − a`, with a, c ≥ 24 frames (1 s of guaranteed rest). Both pair members share (a, g, c). See `figures/separation-timeline.png`.

**Two unavoidable couplings, reported rather than hidden:**

1. **Edge distance.** With T and d fixed, a + c = T − 2d − g, so a larger separation always brings the events nearer the video edges. The block `offset` (±24 frames in the representative set) decouples absolute onset from separation. Edge distance is recorded as a covariate. Separation and edge distance cannot be orthogonalised without varying T, which the brief fixes.
2. **Sampling phase.** For a uniform sampler with period P frames, the sampled frames of v1 and v2 form *identical multisets only if the onset asynchrony d + g is a multiple of P* (this is a proven property, tested in `TestSampling`). Otherwise the two events are seen at different phases in the two videos. With the hold plateau most samples fall on the identical held frame, but ramp phases can differ.

   **Rule adopted:** d + g must be a multiple of 48 frames (2 s), which covers samplers at 0.5, 1, 2, 3, 4… fps. The representative gaps are therefore {0, 48, 96} frames (0 / 2 / 4 s), with asynchrony 2 / 4 / 6 s. `verification.json` records, per pair, whether the sampled multisets match at 0.5 / 1 / 2 / 4 fps.

   Any non-uniform or content-adaptive sampler (e.g. scene-change keyframes) is **unknown** and cannot be controlled. That is a measurement limitation.

The separation levels are **not final**: they are fixed after the pilot. The longest feasible gap at d = 2 s, a 1-s margin and ±1-s offsets is 120 frames (5 s).

### 3.4 Condition A: direction (positive control)

| Kind | Video | Question |
|---|---|---|
| `vertical` | one object moves 0.40 H, up or down | "Did the moving object move up or down?" |
| `approach` | both objects move 0.11 W toward, or away from, each other | "closer together / farther apart" |

- The counterfactual is the exact frame reversal.
- Holds are symmetric (4 s, 4-s move, 4 s), so the reversal does not shift *when* the motion happens.
- The base direction shown in v1 is counterbalanced, so "reversed file" is not confounded with the answer.

### 3.5 Controls

- **Single-event recognition (`C_recognition`).** Only one object acts, centred in time; the pair differs in which object acts. These pairs are **not** frame-equivalent (by design). They are verified for matched structure instead: same event window, identical rest frames.
- **Endpoint-only (`E_endpoint`).** The first frame is held for T/2, then the last frame for T/2.
  - For Condition B both endpoints are R, so the two inputs are **literally identical**, and any answer is a pure response-bias estimate.
  - For Condition A the endpoint video remains answerable.
- **Unordered frames (`images/`).** 20 frames are drawn from the hash-sorted multiset, so the set is identical for both pair members, and saved as PNG with opaque names `img00…img19`.
  - Pegasus 1.6 documents 1–20 images per request (`docs/API-INVESTIGATION.md` §5), so this control is feasible.
  - It is a **separate modality control**, not an ablation of the video encoder.
  - Like the endpoint control it is invariant by construction. Its value lies in measuring answer bias from stills and checking recognisability without motion.
  - The cost per image is unknown, so it is gated on smoke step S7.
- **Prompt and label controls.**
  - Option order and mention order are family-level factors, crossed with side and with event-A actor in blocks of 16.
  - Both pair members receive a **byte-identical prompt**, which is tested.
  - Prompts contain no frame, timing or condition vocabulary, which is also tested.

### 3.6 Counterbalancing

Within every Condition-B pair, each object is the correct answer exactly once. The correct answer is therefore uncorrelated with colour, shape, side, size, option position and mention order **by construction**. `results/balance-audit.json` confirms this per video role.

The remaining asymmetries can only act through **invariance direction**, e.g. a bias toward yellow objects. They are analysed as such: which object invariant pairs favour, by attribute.

Colours and shapes are drawn per family from its seed. Their frequencies are near-uniform but not exactly balanced, and exact Latin balancing of colours can be added for the main set.

### 3.7 Condition D: temporal coherence (exploratory infrastructure only)

The same permutation is applied to both pair members, so the multiset and the first and last frames are preserved:

| Mode | What is permuted | Order oracle |
|---|---|---|
| `within_event` | frames inside each event slot | still defined (all of A's frames precede B's); precedence = 1.0 |
| `block` (size k) | blocks of the interior | **none** |
| `global` | the whole interior | **none** |

Every D item carries two quantities:

- the **first-onset actor**: whose displaced frame appears first. It is well-defined, but it is not an "event" concept;
- the **precedence statistic**: P(a frame of the original first actor precedes one of the second). It is ≈ 0.5 under a global shuffle.

Shuffled variants generally break the sampled-multiset property of §3.3. In `representative-v1`, 5 of 6 D pairs fail it at every tested rate, because the shuffle destroys the slot alignment. Any D analysis must therefore be framed relative to the full frame sequence, not to a sampler.

**Proposal, not adopted:** use `within_event` as an extension of the scientific design (a motion-coherence ablation with a valid order oracle). Treat `block` and `global` as a dose–response of answer flips against precedence, analysed descriptively, with no accuracy claim. No D item enters any experiment without owner approval.

### 3.8 Determinism, metadata and leakage

- **Determinism.** Each item family's seed is derived as SHA-256(master seed, kind, prefix, index). `make_families` reproduces every factor, and `python3 -m n13.build <set> --check` rebuilds the set and requires byte-identical files and a byte-identical manifest.
- **Video ids.** A video id is `v` + 12 hex digits of SHA-256(config hash, family, variant). It encodes nothing about the condition or answer.
- **Files.** Files carry no metadata (`-map_metadata -1`, bit-exact flags, no encoder tag, no audio). Within a frame-equivalent pair, the files have **identical sizes** (intra-only coding), identical stream layout and identical tags, all of which is verified.
- **What may be sent.** `submission.json` holds only an id, file, prompt and schema. The oracle and timeline exist only in `manifest.jsonl`.

## 4. Frame-level verification and encoding

### 4.1 Checks

| Check | Source frames | Decoded submission file |
|---|---|---|
| 1, 2, 3: frame count, dimensions / fps / pix_fmt / profile, duration | ✓ | ✓ (ffprobe `-count_frames`) |
| 4: frame multiset with multiplicity | SHA-256 of RGB | MD5 of native-format decoded frames (`framemd5`) |
| 5: identical opening and closing sequences | ✓ | ✓ |
| 6: oracle reverses across the pair | timeline oracle | **independent pixel oracle on decoded RGB**: colour masks, first object to change; it never reads the timeline |
| 7: no unintended scene change | every non-event frame == R byte-for-byte; during an event, changes lie within the actor's dilated mask bounding box | — |
| 8: source → decoded mapping is a function (each source frame decodes identically wherever it occurs) | — | ✓ |
| 9: non-visual container data identical (streams, tags, size) | — | ✓ |

### 4.2 Encoding study (`results/encoding-study.json`, all four interior kinds)

| Profile | Codec / profile | Exact decoded equivalence | Size (12 s) | Note |
|---|---|---|---|---|
| **`h264_intra_qp`** (submission default) | H.264 High, yuv420p, all-I, constant QP 10 | **yes**, all checks; re-encode byte-identical | 0.57–1.0 MB | broadly compatible; lossy vs source (chroma at edges), but deterministic |
| `h264_lossless_420` | H.264 High 4:4:4 Predictive, yuv420p, qp 0 | yes | 30–67 KB | provider acceptance of this profile unknown |
| `h264_lossless_444` | High 4:4:4 Predictive, yuv444p, qp 0 | yes; max RGB error vs source 1–2 | 32–82 KB | acceptance unknown |
| `h264_intra_crf` | High, all-I, CRF 18 | **no**: same source frame decodes differently by position (max diff 14–39) | — | **trap:** the pair multisets still matched in the first test, by symmetry, while the per-frame mapping did not |
| `h264_default` | High, long GOP, B-frames, CRF 23 | no (max diff 45–90) | 17–28 KB | what a naive pipeline would produce |

**Conclusion.** Exact decoded-frame equivalence **is achievable** in a standard, widely decodable format (`h264_intra_qp`). The requirement is met for the files we submit.

### 4.3 Server-side transcoding: an unresolved design issue

Twelve Labs documents neither transcoding nor sampling. HLS renditions are generated for assets [D], which suggests a re-encode [I]. We cannot verify what Pegasus decodes.

We simulated two plausible re-encodes of our submission files (`TRANSCODES` in `n13.encoding_study`). The results, from `results/encoding-study.json`:

| Re-encode | Max abs difference between copies of one source frame | Mean abs difference |
|---|---|---|
| CRF 23, GOP 250 | 44–97 grey levels | 0.03–0.05 |
| CRF 28, GOP 48 | 72–126 | 0.11–0.14 |

The event signal is ~77–119 grey levels mean over the changed pixels. The discrepancies are therefore sparse edge artefacts, small on average but not zero. The re-encoded frames are **not** exactly equivalent, so equivalence after server processing must be stated as **unverified**. The independent pixel oracle still recovered the correct order for all four kinds after both simulated re-encodes. The events therefore remain unambiguous in the pixels even after a lossy server pipeline.

Mitigations:

1. **Retrieve and verify the original.** Smoke step S9 checks whether the stored asset can be retrieved and compared.
2. **Use large, flat, high-contrast objects.** This keeps artefacts far below the event signal.
3. **Interpret within the design.** A model whose answers flip with temporal order while only these artefacts differ would be responding to order as encoded. That is the measurement we want, though it should be described as order *as delivered by the provider's pipeline*.

## 5. Oracle and scoring

- **Two oracles.** `oracle.timeline_oracle` reads only metadata. `oracle.pixel_oracle_*` reads only pixels plus the two colour names in the prompt. The build requires them to agree on every decoded submission file (check 6b).
- **Parsing.** `scoring.parse` takes JSON (including fenced JSON) or free text and assigns one of:
  - `valid`: exactly one option identified, by exact text or by colour/shape/direction aliases;
  - `ambiguous`: more than one option, "neither", "same time", or "both" without a single option;
  - `refusal`;
  - `malformed`.

  Positional replies ("A", "1") are never coerced. Adversarial parser cases are in `tests/test_core.py::TestScoring`.
- **Raw responses** are stored, and the parser version is recorded with every score.

## 6. Unresolved design issues and concerns about the brief

1. **Sampling is undocumented.** Interior-order failure at short separation could reflect sampling, not order insensitivity. The pilot's event-duration ladder and gap levels are the only behavioural probe we have, and claims must be phrased conditional on the provider's pipeline.
2. **`spin` is weak.** It changes ~300 px for a circle with a marker, against ~5k px for `rise`. Recommendation: drop it, or redesign it (e.g. elongated bars rotating 90°), before the pilot. It is kept in the representative set for inspection.
3. **Colour prominence.** Relative luminance on the grey background: yellow 0.55, green 0.21, red 0.15, blue 0.12. Answer correctness cannot be confounded with this (§3.6), but invariant bias toward yellow is plausible. Options:
   - (a) keep it and analyse invariance direction;
   - (b) replace yellow with a darker nameable colour (e.g. orange or purple, at some cost in naming reliability).

   This is the owner's choice.
4. **The preamble says each object acts once.** That is necessary for the question to be well-defined, and it is identical across the pair. It does tell the model the structure of the video.
5. **No seed control** [U]. We use temperature 0 and measure repeat agreement in the smoke test. If repeats disagree, each video's answer becomes a distribution, and the analysis needs repeated calls or a probabilistic pair outcome. Per-video costs rise accordingly.
6. **Audio.** We submit no audio track, and whether one is required is undocumented. If upload fails without audio, an identical silent AAC track can be added; it is identical within each pair.
7. **Endpoint and unordered-image controls are tautologically invariant** for Condition B, because the inputs are identical. Their value is bias estimation, not discrimination.
8. **Model drift.** Pegasus 1.6 is new (2026-10-06). Every request records the model id and timestamp. Submission order is randomised, and pair members are kept apart in it but within the same session.
9. **Option text in the schema.** `pattern` is a documented keyword; `enum` is not listed. This is verified in smoke steps S2–S3.
10. **Cost driver.** Each call re-bills the video duration. Shortening T to 8 s saves ≈ 26 % per call but reduces the feasible separation range. This is the owner's choice.

## 7. Statistical plan (provisional; not finalised)

- **Unit:** the item family. Each family contributes one value per metric: the mean over its pairs. Separation levels and offsets are within-family factors.
- **Interval estimates:** cluster bootstrap over families (`stats.cluster_bootstrap`). An exact sign-flip test against the reference baselines is the likely primary test. It and the sample size will be fixed only after the pilot, using measured cost per call and observed variance.
- **Pre-specified:** the four outcomes are always reported, and incomplete pairs are always reported with strict variants alongside.
- **Fresh families** (a new master seed fixed at freeze) for the main study.

## 8. Pilot and smoke test

See `docs/PROPOSAL-smoke-and-pilot.md`:

- smoke: estimate **$0.13**, cap $1;
- pilot: 190 calls, estimate **$1.81**, cap $2, gated stages P1 → P3.

## 9. Budget control

- **Phase caps.** `budget/AUTHORIZATION.json` sets the caps, with only `offline` authorised (at $0).
- **Ledger.** `n13.ledger.Ledger` is append-only and hash-chained, with reserve-then-settle. Open reservations count at their estimate, and a reservation is refused if the phase is unauthorised or if it would exceed the phase or total cap.
- **Cost estimation.** `n13.cost` estimates each request conservatively:
  - seconds are rounded up;
  - prompt tokens are assumed billed;
  - output is capped at 64 tokens;
  - images use a 2,000-token ceiling until measured;
  - retries are counted at ×1.25;
  - period token rounding and storage are included.
