# Experiment Note 13 — The Order of Things: Counterfactual Temporal Sensitivity in Pegasus 1.6

**David M. Woollard** · Standard AI · Experiment Note 13 · December 2026

Technical note: [Note-13.pdf](https://labs.standard.ai/notes/Note-13.pdf)

This repository is the research artifact for Experiment Note 13. It contains:

- the experimental apparatus (scene generator, counterfactual pair construction, encoding, verification and pixel oracle);
- the frozen protocol and the scene-level analysis amendment;
- the submitted stimuli;
- every request and recorded response;
- the original analyses and the original independent verifier;
- offline tools that reproduce every value reported in the note.

None of the offline workflows needs an API key, an account or any paid service.

## Contents

- [Overview](#overview)
- [Experimental apparatus](#experimental-apparatus)
- [An example counterfactual pair](#an-example-counterfactual-pair)
- [Stimulus verification](#stimulus-verification)
- [Experimental design](#experimental-design)
- [Experimental unit and the analysis amendment](#experimental-unit-and-the-analysis-amendment)
- [Model configuration](#model-configuration)
- [Measures and statistics](#measures-and-statistics)
- [Results](#results)
- [Repository structure](#repository-structure)
- [Getting started](#getting-started)
- [Regenerating and verifying the stimuli](#regenerating-and-verifying-the-stimuli)
- [Running the model again](#running-the-model-again)
- [Extending the method](#extending-the-method)
- [Data and provenance](#data-and-provenance)
- [Computational environment](#computational-environment)
- [Differences from the original and notes on reported values](#differences-from-the-original-and-notes-on-reported-values)
- [Reproducibility status](#reproducibility-status)
- [Tests](#tests)
- [Limitations](#limitations)
- [Citation](#citation)
- [License](#license)

## Overview

**Question.** Can a video model distinguish different temporal orderings of otherwise identical visual evidence?

A correct answer to "which object moved first?" does not show that a model is sensitive to temporal organisation. Object appearance, spatial position, aggregate visual content and the opening and closing states can all predict the answer without any use of order. Note 13 removes those cues. It builds pairs of videos whose decoded frames form the same multiset, including how often each frame occurs, and whose opening and closing sequences are identical. The two videos differ only in the order of two interior events, so the correct answers are opposite.

A pair is scored correct only if **both** videos are answered correctly. A model that ignores order gives the same answer to both members, and therefore can never be strictly correct on a pair.

**Findings** (Twelve Labs Pegasus 1.6):

- Event order was identified correctly in both members of all **24 of 24** independent primary scenes: strict paired accuracy 1.00, exact 95 % CI 0.858–1.000, one-sided exact binomial p = 3.55 × 10⁻¹⁵ against 0.25.
- Performance is at ceiling for all three event types (rise, region, pulse: 8/8 each) and all three placements (onset 8/8, centre 9/9, offset 7/7).
- All 19 placement replicates agree with their primary realisation. All 10 duplicate-video comparisons gave identical answers.
- All 8 direction-reversal control scenes are strictly correct.
- In the exploratory still-image control, the model named the object whose stills were presented first in 18 of 24 scenes. It did so equally often whether or not that object acted first in the source video (9/12 each). This is sensitivity to presentation order, not temporal accuracy.

What the experiment does and does not establish:

- It establishes **behavioural** sensitivity to temporal organisation, under controlled conditions and at the submission boundary.
- It does not identify an internal mechanism.
- It does not measure temporal resolution; the note defers that to Experiment Note 14.
- It is not a general video-understanding benchmark.

## Experimental apparatus

All code below is the original implementation in [`src/n13`](src/n13). It is unchanged, byte-identical to the research repository at the freeze tags.

**Scenes** ([`config.py`](src/n13/config.py), [`scene.py`](src/n13/scene.py)).
- **Canvas.** 640 × 360 px, 24 fps, 12 s (288 frames). Light-grey background (205, 205, 205) with a ground line (150, 150, 150).
- **Objects.** Each video has two objects resting at x = 0.30 W and x = 0.70 W, y = 0.72 H.
- **Colours.** Equal luminance: relative luminance 0.170, 3.0:1 contrast with the background. The palette is red (227, 23, 23), green (33, 132, 49), blue (38, 102, 253) and purple (176, 46, 232).
- **Shapes.** Circle, square, triangle or diamond, all equal-area with a 30-px reference radius.
- **Rendering.** Frames are rendered with Pillow at 4× supersampling and BOX-downsampled. Each frame is a pure function of its state, so identical states give byte-identical frames wherever they occur.
- **Drawing order.** Fixed by internal object id (o0, then o1), never by role.

**Events** ([`stimuli.py`](src/n13/stimuli.py) `Geometry.displaced`, [`timeline.py`](src/n13/timeline.py) `eased_profile`). Each event has three parts:
- a 12-frame eased transition out (0.5 s): progress 0.5 − 0.5 cos(π(i+1)/13), i = 0…11;
- a 24-frame hold (1 s);
- the same 12 frames reversed as the return (0.5 s).

Every event frame differs from rest.

| Event | Change at full progress |
|---|---|
| rise | moves up by 0.36 H |
| region | slides 0.20 W toward the centre, into an outlined 90 × 90 px box centred between the objects (drawn in every frame of region scenes) |
| pulse | scales by 1.6 about its centre |

**Counterfactual construction** ([`stimuli.py`](src/n13/stimuli.py) `interior_pair`):

```text
V1 = R^a · A · R^g · B · R^c
V2 = R^a · B · R^g · A · R^c        g = 96 frames, |A| = |B| = 48, a + c = 96
```

- R is the frame with both objects at rest. A and B are the event sequences of the two objects.
- Both members are built from the same memoised frames, so the manipulation swaps which object occupies each event slot. Nothing is re-rendered.
- Event onsets are 144 frames (6 s) apart.
- The temporal placement (`anchor`) sets a: **onset** a = 24 (first event starts at 1 s), **centre** a = 48 (block centred) and **offset** a = 72 (last event ends at 11 s).

This is stronger than comparing unrelated videos. The two members contain exactly the same decoded frames, the same number of times, with the same opening and closing frames. The only thing that changes, and so the only thing that can carry the answer, is order.

**Encoding** ([`encode.py`](src/n13/encode.py), profile `h264_intra_qp`). The exact command, recorded for every file in the manifest, is:

```text
ffmpeg -y -hide_banner -loglevel error -f rawvideo -pix_fmt rgb24 -s 640x360 -r 24 -i - \
  -c:v libx264 -preset medium -pix_fmt yuv420p -profile:v high -qp 10 \
  -x264-params keyint=1:min-keyint=1:scenecut=0:bframes=0:threads=1 -movflags +faststart \
  -map_metadata -1 -fflags +bitexact -flags:v +bitexact -an -r 24 <video_id>.mp4
```

Every frame is an IDR frame at constant QP, so no rate-control state carries between frames. Identical source frames therefore decode identically wherever they occur.
- The original encoding study ([`encoding_study.py`](src/n13/encoding_study.py), [`results/encoding-study.json`](results/encoding-study.json)) found that intra-only CRF encoding looks equivalent but is not exact.
- The files are H.264 High, yuv420p, 0.52–1.04 MB each.
- File names are opaque hashes, so they carry no answer information.

## An example counterfactual pair

Scene S23 (family `M-rise-000`, the primary realisation) is a rise event at the centre placement. The two objects are a green triangle on the left (o1) and a purple circle on the right (o0).

| | File | Events (frames) | Correct answer | Pegasus 1.6 answer (`data`, whitespace collapsed) |
|---|---|---|---|---|
| V1 | [`v120d134fcd7d.mp4`](stimuli/main-v1/videos/v120d134fcd7d.mp4) | green triangle [48, 96), purple circle [192, 240) | the green triangle | `{"answer": "the green triangle"}` |
| V2 | [`v211f428f89a1.mp4`](stimuli/main-v1/videos/v211f428f89a1.mp4) | purple circle [48, 96), green triangle [192, 240) | the purple circle | `{"answer": "the purple circle"}` |

Both members received the identical prompt:

> This video shows two objects: the purple circle and the green triangle. Each object moves upward once and then comes back down to where it started. Which object moved upward first? Respond only with JSON of the form {"answer": "&lt;option&gt;"}, where &lt;option&gt; is exactly one of: "the purple circle" or "the green triangle".

**What stays the same:**
- both videos contain the same 288 frames and 27 distinct frames, with the same multiplicities;
- frames 0–47 and 240–287 are identical;
- prompt, options and schema are identical.

**What changes:** which object rises in the first slot. So the correct answer reverses.

**How it is checked:**
- Decoding both files gives equal multisets of per-frame MD5s and identical opening and closing sequences.
- The pixel oracle finds activity intervals o1 [48, 96) and o0 [192, 240) in V1, and the reverse in V2.
- The pair outcome is `both_correct`, so it is strictly correct.

Every step can be checked offline:

```bash
python3 examples/inspect_pair.py              # any family: python3 examples/inspect_pair.py M-pulse-000
```

## Stimulus verification

The equivalence claims concern the **decoded submission files**, not only the source frames.

| Check | Implementation | Criterion |
|---|---|---|
| Frame count, size, rate, codec | `verify.decoded_pair_checks` D1–D3 | 288 frames, 640 × 360, 24 fps, equal durations |
| Decoded-frame multiset with multiplicities | D4 | `Counter` of ffmpeg `framemd5` hashes of the native yuv420p frames is equal |
| Opening and closing sequences | D5, D10 | the full R^a and R^c decoded sequences are equal, so first and last frames are too |
| Source→decoded consistency | D8 | each source frame decodes identically wherever it occurs |
| Non-visual container data | D9 | stream layout, tags and file size are equal |
| Direction reversal | D11 | V2's decoded frames are V1's in exact reverse |
| Event order | `oracle.pixel_oracle_order`, on decoded RGB frames | independent of the manifest (below) |
| No unintended change (source) | `verify.scene_change_check` | non-event frames equal R byte for byte; event changes stay inside the actor's region |

**The pixel oracle** ([`oracle.py`](src/n13/oracle.py)) reads only pixels and the two object colours named in the prompt. It never sees the timeline or the manifest.
1. For each object, it makes a colour mask (squared RGB distance < 60²) and compares it with the mask in frame 0.
2. A frame counts as active when the XOR area is at least max(10 px, 6 % of the rest mask area). Inactive gaps of 2 frames or fewer are bridged.
3. Each object must have exactly one activity interval, and the intervals must not overlap; otherwise the oracle answers `None`.
4. The object whose interval starts first is the answer.
5. For direction pairs, the oracle compares the mover's centroid in the first and last frames.

The build required the oracle's answers on the decoded files to equal the generator's labels (check 6b). `analysis/verify_stimuli.py` reruns all of this on the published files.

Four kinds of answer are kept apart in the records:
- the *intended* order (generator `timeline`);
- the *manifest-recorded* order (`oracle`);
- the *independently verified* order (pixel oracle on decoded frames);
- the *model-predicted* order (`parsed.label`).

**Scope.** All equivalence statements hold at the submission boundary. How the provider decodes, samples, resizes or tokenises video is undocumented, and nothing here claims Pegasus internally received identical frame multisets. The original design did check that uniform samplers at 0.5, 1, 2 and 4 Hz, at every phase, see equal multisets in both members (`uniform_sampler_multiset_equal` in `verification.json`). The onset separation of 144 frames is a multiple of every such sampler's period.

## Experimental design

The stimulus set `main-v1` was built with master seed 13006 and prefix M ([`main_build.py`](src/n13/main_build.py)).
- **Blocks.** Each event type has one 16-family block, and a 16-family vertical-direction block is added. Within a block, four binary factors are fully crossed: side of o0, which object acts first, answer-option order, and object-mention order.
- **Appearance.** Colours and shapes are balanced exactly per block by a GF(2) map (`balance_appearance`).
- **Stages.** Blocks were split by factor parity into the M1 and M2 halves.
- **Placements.** Anchors were assigned per family by a seeded shuffle.

**The design as frozen** ([`docs/MAIN-STUDY-PROPOSAL.md`](docs/MAIN-STUDY-PROPOSAL.md) rev. 2, [`docs/NOTE13-STAGED-EXECUTION.md`](docs/NOTE13-STAGED-EXECUTION.md), [`docs/MAIN-FREEZE.md`](docs/MAIN-FREEZE.md)):
- 48 interior "families", 16 direction families and a 48-pair recognition-candidate pool.
- One still-image request per interior family.
- Three stages: M1 and M2 each held 32 pairs (64 video requests); M3 held the conditional recognition requests (selected by a frozen rule) followed by the 48 image requests.
- Requests ran in a seeded order (seeds 13131001–13131003) with pair members never adjacent.
- Every video was submitted as its own request, and both members of a pair received the byte-identical prompt.

**Direction control.**
- One object moves up or down by 0.40 H over 96 frames (4 s), with 96-frame holds before and after.
- V2 is V1's exact frame reversal.
- The prompt asks "Did the moving object move up or down?", with options up and down.

**Still-image control** (exploratory; [`image_control.py`](src/n13/image_control.py), protocol in [`docs/PILOT-PROTOCOL-v2.md`](docs/PILOT-PROTOCOL-v2.md) §8):
1. Sample each member at stride 12, phase 6. Both members give identical sampled multisets.
2. Label each still by pixel activity.
3. Keep the 4 event stills per object and 2 rest stills.
4. Order each object's stills by frame hash.
5. Present them as rest, X Y Y X X Y Y X, rest (`img00`–`img09`). The lead object X is a balanced block factor.

The list is computed independently from V1 and from V2 and must be identical, so one 10-image request serves both members. X's stills precede Y's with probability exactly 0.5. The prompt begins "These images show two objects…" and asks the same order question. The images carry no timestamps and the prompt does not reference them by name.

### Populations

| Quantity | Count |
|---|---:|
| Nominal interior realisations (families) | 48 |
| Independent interior scenes | 24 (8 rise, 8 region, 8 pulse) |
| Placement replicates / exact-duplicate realisations | 19 / 5 |
| Direction realisations / independent direction scenes | 16 / 8 (8 option-order replicates) |
| Still-image requests / independent image scenes | 48 / 24 (twin requests byte-identical) |
| Generated videos / distinct files / submitted distinct files | 224 / 150 / 102 |
| Recognition-candidate pairs requested | 0 (none qualified under the frozen M3 rule) |
| Main-study API requests (M1 + M2 + M3) | 176 = 64 + 64 video + 48 image |
| Valid responses / retries / invalid responses | 176 / 0 / 0 |

## Experimental unit and the analysis amendment

**The defect.** After M1 ran, 64 requests turned out to use only 52 distinct files. Within each 16-family block, relabelling the internal object ids (o0 ↔ o1) complements all four role bits, and the appearance map gives the complemented role vector the same colours and shapes. Each block therefore held 8 pairs of **twins**: the same semantic scene with the same objects on the same sides, the same object acting first, and the same prompt. The finding is recorded in [`docs/TWIN-FAMILIES-FINDING.md`](docs/TWIN-FAMILIES-FINDING.md).

**The amendment** ([`docs/MAIN-ANALYSIS-AMENDMENT-1.md`](docs/MAIN-ANALYSIS-AMENDMENT-1.md), as frozen at tag `main-analysis-a1`):
- the unit becomes the semantic scene ([`scenes.py`](src/n13/scenes.py) `scene_key`: kind, the two objects' colour, shape and side, and which physical object acts first);
- in each scene, the family with the **lowest numeric index** is primary (`primary_realisations`, which reads only the stimulus manifest);
- the other realisation is a **placement replicate** (same scene and prompt, different anchor: 19) or an **exact duplicate** (same anchor, so identical files and prompt: 5);
- direction twins are option-order replicates;
- stimuli, requests, order and stages are unchanged (tested).

**Timing** (commit times from the private research repository; event times from the logs, UTC):

| When | Event |
|---|---|
| 12:40:36 | protocol and stimuli frozen (tag `main-frozen`) |
| 12:40:46–12:49:24 | M1 executed (uploads, then 64 requests); responses not scored |
| 12:52 | twin defect recorded |
| **13:01:20** | **amendment frozen (tag `main-analysis-a1`)**, before any response was scored |
| 13:01:27–13:09:46 | M2 executed |
| ≈13:12 | M3 derived by the frozen rule; selecting 0 recognition videos necessarily disclosed that every executed primary pair was both-correct (amendment §6) |
| 13:34:39–13:37:06 | M3 (48 image requests) |
| 13:38 | amended analysis run (tag `note13-complete`) |

So the amendment preceded response scoring, M2 and M3, but **not** M1's execution. `examples/inspect_scene_groups.py` lists every realisation, its scene, primary status and twin relation, and confirms that the rule reads no response.

[`docs/history/MAIN-ANALYSIS-AMENDMENT-1.final.md`](docs/history/MAIN-ANALYSIS-AMENDMENT-1.final.md) is the later revision. It adds §6 and corrects the wording about the 0.25 reference (see [Measures and statistics](#measures-and-statistics)). The original family-level analysis ([`main_analysis.py`](src/n13/main_analysis.py)) is kept unchanged, and its output is kept as [`results/main/main-analysis-original-superseded.json`](results/main/main-analysis-original-superseded.json).

## Model configuration

| Setting | Value (original) |
|---|---|
| Model | Twelve Labs Pegasus 1.6, `model_name: "pegasus1.6"` (sent explicitly: the API default was Pegasus 1.5) |
| Endpoint | Twelve Labs API v1.3, synchronous `POST https://api.twelvelabs.io/v1.3/analyze` with `stream: false` |
| Video submission | upload once per distinct file: `POST /v1.3/assets` (multipart, `method=direct`, filename `u<16 hex of sha256>.mp4`), poll `GET /assets/{id}` until ready, then `video: {"type": "asset_id", ...}` |
| Image submission | `image: [{"name": "img00".."img09", "base64_string": ...}]` (10 PNGs) |
| Generation | `temperature: 0.0`, `max_tokens: 512` (512 is the API minimum) |
| Structured output | `response_format: {"type": "json_schema", "json_schema": {"type": "object", "properties": {"answer": {"type": "string", "pattern": "^(<option 1>\|<option 2>)$"}}, "required": ["answer"]}}` |
| Isolation | one independent HTTP request per video or image set; no conversation state |
| Client | Python standard library `urllib` (no SDK); authentication by `x-api-key` header |
| Timeouts, retries | 120 s per call; retries only on transport errors, 429 and 5xx, at most 2; a 200 response is final |
| Parsing | [`scoring.py`](src/n13/scoring.py) `parse`: an exact option text is decisive, else alias matching; otherwise ambiguous, refusal or malformed. Only `valid` produces an answer. |

Provider documentation: [docs.twelvelabs.io](https://docs.twelvelabs.io/). The wire format above is the historical one ([`docs/API-WIRE-SPEC.md`](docs/API-WIRE-SPEC.md), [`docs/API-INVESTIGATION.md`](docs/API-INVESTIGATION.md), read 2026-11-25). It may differ from the current API.

## Measures and statistics

**Strict paired accuracy** is the primary outcome. A pair counts only if both members are answered correctly, and an invalid response makes a pair incomplete, which counts as a failure. With A correct for V1 and B correct for V2, scored by [`scoring.py`](src/n13/scoring.py) `pair_outcome`:

| Response V1 | Response V2 | Outcome | Strictly correct |
|---|---|---|---:|
| A | B | both_correct | 1 |
| A | A | invariant_A | 0 |
| B | B | invariant_B | 0 |
| B | A | both_incorrect | 0 |
| invalid | B | incomplete | 0 |

**Confirmatory test** ([`main_analysis.py`](src/n13/main_analysis.py) `primary_test`, used by the amended analysis):
- unit: the independent scene, n = 24;
- H0: paired accuracy ≤ 0.25, against H1 > 0.25;
- one-sided exact binomial (upper tail), α = 0.025; rejection needs ≥ 11/24;
- exact Clopper–Pearson 95 % interval, by bisection, rounded to 4 dp.

**The reference value.** 0.25 is the paired accuracy expected if each video were answered by an independent, unbiased coin. It is a reference null, **not** a universal bound on order-insensitive strategies:
- constant or position-based answering scores 0;
- a responder reacting to some non-order difference between members could, in principle, differ from 0.25.

The counterfactual construction, which excludes invariant answers, and the statistical reference are related but distinct.

**Analysis roles:**
- *Confirmatory:* the 24-scene test.
- *Descriptive robustness:* placement-replicate agreement and exact-duplicate response identity. These are never independent units.
- *Secondary control:* direction reversal.
- *Exploratory:* the still-image control and the kind and placement breakdowns. At ceiling, these breakdowns cannot show that conditions are equally difficult.

## Results

All values are reproduced from the recorded responses by `analysis/reproduce_note.py` and by the original independent verifier.

| Primary interior scenes | Result |
|---|---|
| Strict paired accuracy | **24/24 = 1.00** |
| Exact 95 % CI | 0.8575–1.000 (note: 0.858–1.000) |
| One-sided exact binomial p vs 0.25 | 3.5527 × 10⁻¹⁵ (= 0.25²⁴; note: 3.55 × 10⁻¹⁵) |
| Outcome classes | 24 both-correct, 0 reversed, 0 invariant, 0 incomplete; individual accuracy 48/48 |

| Breakdown | Strict paired accuracy (95 % CI) |
|---|---|
| Rise / region / pulse | 8/8 (0.631–1) · 8/8 (0.631–1) · 8/8 (0.631–1) |
| Onset / centre / offset | 8/8 (0.631–1) · 9/9 (0.664–1) · 7/7 (0.590–1) |
| Stage M1 / M2 | 12/12 · 12/12 |

| Robustness and controls | Result |
|---|---|
| Placement replicates agreeing with their primary | 19/19 (descriptive) |
| Exact-duplicate video comparisons with identical answers | 10/10 (5 duplicate pairs × 2 videos) |
| All 48 interior realisations both-correct | 48/48 |
| Direction reversal, primary scenes strictly correct | 8/8 (0.631–1); option-order replicates 8/8 |

| Still-image control (exploratory, 24 primary scenes) | Result |
|---|---|
| Names the object whose stills come first | **18/24 = 0.75** (exact 95 % CI 0.533–0.902) |
| … when that object acts first in the source video | 9/12 |
| … when it does not | 9/12 |
| Names the first-listed answer / first-mentioned object / event-A actor | 10/24 · 12/24 · 12/24 |
| Byte-identical twin requests giving identical answers | 24/24 |

18/24 measures sensitivity to presentation order. It is not temporal accuracy, and it does not identify the mechanism behind the video result.

## Repository structure

```text
note-013/
  README.md  LICENSE  NOTICE  CITATION.cff  pyproject.toml  execution.json  .env.example  SHA256SUMS
  src/n13/            ORIGINAL package, byte-identical (24 modules: generator, encoder, verifier, oracle,
                      prompts, scoring, scene audit, analyses, runner, ledger)
  tests/              ORIGINAL unit tests (4 modules, 83 tests)
  docs/               ORIGINAL protocol: design, proposal rev. 2, staged execution, freeze record,
                      amendment 1 (as frozen), twin finding, API notes, image-control protocol
    history/          later revisions of the freeze record and the amendment
  stimuli/main-v1/    ORIGINAL frozen stimuli: manifest, frames, assignment, balance audit, build
                      verification, image sets, 102 submitted videos, 480 stills
  plans/              ORIGINAL frozen request plans main-m1, main-m2, main-m3-candidates, main-m3
  results/main/       ORIGINAL records: raw event logs (sanitized), frozen analyses, scene audit, freeze checks
  results/*.log, encoding-study.json   ORIGINAL build, rebuild and encoding-study records
  verification/       ORIGINAL independent verifiers (standard library only; moved, unchanged)
  analysis/           NEW: reproduction, verification launchers, stimulus regeneration and checks
  examples/           NEW: inspect a pair; inspect the scene grouping
  experiment/         NEW: gated rerun wrapper around the original runner
  publication/        NEW: provenance, data dictionary, event-log sanitizer
  tests_artifact/     NEW: tests of the public artifact
  runs/               new outputs (not committed)
```

## Getting started

Python 3.12 or later. Workflow A needs numpy and Pillow, because the original analysis modules import them. Workflow B needs only the standard library.

```bash
git clone https://github.com/woollard/note-013.git
```

```bash
cd note-013
```

```bash
python3 -m venv .venv && . .venv/bin/activate
```

```bash
pip install numpy==2.5.1 Pillow==12.3.0
```

**A. Reproduce every reported value** (offline, about 5 s). It writes `runs/public-reproduce/` and checks 30 values against the note.

```bash
python3 analysis/reproduce_note.py
```

It also re-runs the original amended analysis and the original superseded analysis, and checks that their output equals the frozen result files field by field. The only exception is the `accounting` block, which came from the unpublished spend ledger.

**B. Verify independently** with the original standard-library verifier. It does not import `n13`.

```bash
python3 analysis/verify_independent.py
```

**Integrity and tests:**

```bash
python3 analysis/verify_integrity.py
```

```bash
python3 -m unittest discover -s tests_artifact -v
```

No Twelve Labs account, API key or paid inference is needed for any of these.

## Regenerating and verifying the stimuli

These workflows need ffmpeg and ffprobe with libx264 on PATH (for example `brew install ffmpeg`). They make no API calls.

**D. Verify the counterfactual invariants on the actual files.** This runs the original checks, plus the pixel oracle, on all 64 submitted pairs and 102 files. It takes about 5–15 minutes.

```bash
python3 analysis/verify_stimuli.py
```

```bash
python3 analysis/verify_stimuli.py --family M-region-000
```

**C and E. Regenerate everything and compare byte for byte.** This calls the original builder `n13.main_build.build` and writes to `runs/public-regenerate/`. It rebuilds all 224 videos, including the never-submitted recognition candidates, and took about 14 minutes on the author's Apple-silicon Mac (longer on slower machines).

```bash
python3 analysis/regenerate_stimuli.py
```

Byte-identical videos need the original encoder: ffmpeg 8.0.1 with x264 r3222. Other encoder builds may give different bytes; the decoded-frame checks above then remain the test of the invariants.

The PNG stills are byte-identical only when Pillow writes them with zlib 1.2.12. That was the original environment: Homebrew Python 3.14's Pillow 12.3.0. The PyPI Pillow wheel bundles zlib-ng and writes different bytes for the same pixels; the report then shows pixel identity separately.

Do not run `python3 -m n13.main_build` without `--check`: that original entry point deletes and rebuilds `stimuli/main-v1` in place. Its `--check` mode expects all 224 videos, of which only the 102 submitted ones are included here, so use the wrapper above.

**F and G. Inspection:**

```bash
python3 examples/inspect_pair.py M-rise-000
```

```bash
python3 examples/inspect_scene_groups.py
```

## Running the model again

**H.** Rerunning sends the original requests to Twelve Labs with **your own** API key, and **you pay** for every call. This repository provides no hosted inference or credentials. The historical integration was Twelve Labs API v1.3. If the provider has changed the API, models or preprocessing, a rerun may fail or behave differently; the wrapper does not adapt the integration.

1. Get API access from Twelve Labs. Put your key in `TWELVELABS_API_KEY` (see `.env.example`), or in `~/.config/note13/twelvelabs_api_key` (mode 600) as the original runner expects.
2. Inspect the plan offline. This makes no network call:
   ```bash
   python3 experiment/rerun.py dry-run --plan main-m1
   ```
3. Set `"public-smoke": {"approved": true}` in `execution.json`. Then run the two-request smoke test: one primary pair, a new derived plan written under `runs/`:
   ```bash
   python3 experiment/rerun.py smoke --run-name my-smoke --max-usd 0.10
   ```
4. For a full rerun, set `"public-rerun-full": {"approved": true}` and run each frozen plan:
   ```bash
   python3 experiment/rerun.py full --plan main-m1 --run-name my-m1 --max-usd 1.00 --confirm "note13 full rerun"
   ```
5. Score the new runs with the original amended analysis:
   ```bash
   python3 experiment/rerun.py score --run-name my-m1 --run-name my-m2 --run-name my-m3
   ```

Notes on running:
- Each run goes to `runs/<run-name>/` with its own ledger, capped at `--max-usd` using the original reservation logic. A request whose reservation would exceed the cap is not sent.
- The original records in `results/` are never written to.
- **Historical volume:** M1 and M2 were 64 twelve-second video requests each (768 billable video-seconds per stage, 52 and 50 uploads). M3 was 48 requests of 10 PNGs each.
- The original stage-by-stage execution took about 9, 8 and 3 minutes.
- At the 2026-11-25 list prices recorded in [`cost.py`](src/n13/cost.py), the runner's conservative estimate is about $0.63 per video stage and $0.89 for M3. Check current pricing yourself.
- Temperature 0 and the 10/10 duplicate agreement do not guarantee deterministic hosted behaviour in future.

## Extending the method

The apparatus is parameterised by dataclasses in [`config.py`](src/n13/config.py):
- scene size, fps, duration, colours, positions;
- event ramp, hold and amplitude;
- the encoder profile.

It is also parameterised by `interior_layout` and `anchor_offset` (gap, placement) and by `make_families` (seeded, balanced factor blocks).

To build a new set, write a builder modelled on `main_build.build` that writes to a new directory under `runs/`, with its own master seed and prefix. Then check it with `n13.verify` and the pixel oracle, as `main_build` does. Supported variations include:
- other event durations (`EventConfig.ramp_frames`, `hold_frames`);
- other gaps or onset separations, keeping d + g a multiple of the samplers' periods to preserve sampled-multiset equality (`sampling.py`);
- other placements, other appearances, frame rates and durations;
- the original `spin` kind (retired, kept in the code);
- `approach` direction pairs;
- the within-event, global and block shuffles in `coherence_pair` (defined, never run in this study).

New configurations are not part of the frozen experiment, and their outputs must not be mixed with `stimuli/main-v1`. Another video model can be studied by adapting the request body in a separate client. Keep the prompts and the pair-level scoring unchanged, so that results stay comparable.

## Data and provenance

[`publication/DATA.md`](publication/DATA.md) documents every record and field: manifest, plans, event logs and outputs.

[`publication/PROVENANCE.json`](publication/PROVENANCE.json) gives:
- the research-repository tags and full commits (`main-frozen` 40028018fdb8…, `main-analysis-a1` 7c1bff6896de…, `note13-complete` 84ad394cc450…, `handoff-final` 5fbe4854868a…);
- the timeline;
- the frozen manifest and plan hashes;
- for each of the 654 original-derived files: its original path, source tag, status and sha256.

**Integrity of the originals:**
- Every original file is byte-identical to the research repository, except the three event logs.
- In the event logs, [`publication/sanitize_events.py`](publication/sanitize_events.py) replaced two kinds of field: the API-key fingerprint (redacted), and the provider asset ids (replaced with `asset-<12 hex of the file sha256>`).
- No response content, prompt, timestamp or scientific field changed.
- The original hashes of the logs are kept in the provenance record.

**Integrity of the public derivative:** [`SHA256SUMS`](SHA256SUMS) covers every committed file.

**Moved files:**
- `DESIGN.md` → `docs/DESIGN.md`;
- `handoff/note13_verify.py` and `handoff/common/statlib.py` → `verification/`;
- `manuscript-inputs/verify_note13.py` → `verification/rederive_main.py`.

**Not included:**
- the research repository's history;
- the private spend ledger, authorisation and budget records, and preflight reports;
- the pilot, TR-1 and Note 14 material;
- planning documents, figures and manuscript inputs;
- the 96 never-submitted recognition-candidate videos, which regenerate from the code.

## Computational environment

**Original setup:**
- the author's macOS workstation (Apple silicon, Homebrew); no cloud infrastructure was used;
- Python 3.14, numpy 2.5.1, Pillow 12.3.0 (linked to zlib 1.2.12), ffmpeg/ffprobe 8.0.1 with libx264 (x264 r3222);
- the API client was standard-library `urllib`;
- stimulus generation, verification, execution and analysis all ran locally;
- the API key was read from `TWELVELABS_API_KEY` or a mode-600 key file outside the repository.

**Tested for this release:**
- Python 3.14.6 with numpy 2.5.1 and Pillow 12.3.0, both from Homebrew and from the PyPI wheels;
- Python 3.12 with the PyPI wheels, for workflows A, B and the tests;
- ffmpeg 8.0.1, x264 r3222.

## Differences from the original and notes on reported values

- **Code.** No original module was modified. New code only imports the originals. Three original entry points write into the repository (`n13.main_build`, `n13.main_analysis*` as `__main__`); the public wrappers call their functions instead and write to `runs/`.
- **Accounting.** The original analyses attach an `accounting` block read from the private ledger. The wrappers pass an empty ledger, so that block alone is empty in re-runs.
- **"Independent stimulus reconstruction."** In the research repository, this was a rebuild by the **same builder code** in a fresh directory (`main_build --check`), recorded as byte-identical at the freeze (`results/main/freeze-checks.json`, `results/build-check-main-v1.log`). It was not a separately written implementation. This release repeated that rebuild (workflow C).
- **"JSON schema enumerating two possible answers."** The schema enumerates the two option texts as a regular-expression `pattern` alternation, not with the `enum` keyword. The provider's documentation did not list `enum`.
- **Still-image breakdowns.** 9/12, 9/12, 10/24 and 12/24 appear in the original results record ([`results/main/NOTE13-RESULTS.md`](results/main/NOTE13-RESULTS.md)) but are not computed by a frozen analysis module. `reproduce_note.py` recomputes them with new code from the raw responses. The 18/24 figure is computed by the frozen analysis.
- **Independent verification.** The original verifier was written at closeout, after the results. It is a post hoc check, not part of the frozen protocol.
- **Amendment wording.** As frozen, the amendment said that any order-blind strategy has P(both correct) ≤ 0.25. The author later corrected this to the reference-null wording the note uses. The test did not change. Both versions are included.
- **Rounding.** The note's 0.858 and 0.533–0.902 are the frozen 4-dp values 0.8575 and 0.5329–0.9023 rounded to three places. p = 3.55 × 10⁻¹⁵ is 0.25²⁴ = 3.5527 × 10⁻¹⁵.
- **Absolute paths.** Six original records contain provenance strings with the original machine's absolute paths (a user-home path; no credentials): `plans/main-m3/plan.json` (hash-protected), the four `results/main/integrity-*.json` files and the superseded analysis. No script reads them. They are left unedited so the plan hash still verifies.

## Reproducibility status

| Item | Status |
|---|---|
| Inspect the frozen protocol and the amendment (as frozen and as revised) | ✅ included |
| Reproduce the scene grouping and the primary selection | ✅ verified (original code; matches the frozen audit) |
| Inspect the original generators and submission files | ✅ included (102 submitted videos, 480 stills) |
| Regenerate the original stimuli | ✅ verified: records and all 224 videos byte-identical (ffmpeg 8.0.1, x264 r3222); stills byte-identical with zlib 1.2.12, pixel-identical with the PyPI wheel |
| Verify decoded-frame multisets, endpoint sequences and event order on the actual files | ✅ verified: 64/64 pairs |
| Verify stimulus hashes | ✅ verified |
| Inspect, re-parse and rescore the raw responses | ✅ verified (original parser reproduces all 176 parses) |
| Reproduce primary accuracy, exact CI and exact binomial test | ✅ verified |
| Reproduce breakdowns, robustness, direction and still-image results | ✅ verified |
| Independently verify the confirmatory results | ✅ verified (original stdlib verifier, ALL_PASS) |
| Rerun the hosted-model experiment | ⚠️ entry points provided and tested against a mocked transport only; no live call was made while preparing this repository |

## Tests

**Original suites.**

```bash
cd tests && PYTHONPATH=../src python3 -m unittest
```

These run the original suites (83 tests). Five of them cannot run here, because they need material that is deliberately not published:

| Test | Missing material |
|---|---|
| `test_core.TestBudget.test_repo_authorization_offline_only` | the budget file |
| two `test_core.TestTRSim` tests | `n13.tr_sim`, TR-1/Note 14 code |
| `test_main.TestMainPlans.test_derive_m3_rule` | the never-submitted recognition videos |
| `test_scenes.TestMainAudit.test_no_scene_reuse_between_scientific_sets` | the pilot and TR-1 manifests |

`tests_artifact/test_artifact.py` asserts that exactly these five are the ones that do not pass.

**Artifact tests.** `tests_artifact/` was written for this release; none of it is part of the preregistered protocol. It covers:
- integrity, plan hashes and sanitization;
- request, validity and retry accounting;
- parser preservation, prompt identity within pairs, and the wire body;
- strict-pair semantics and statistics;
- the 48 → 24 grouping and response-independent primary selection;
- full reproduction, and frozen records unchanged by it;
- source-frame regeneration without an encoder;
- event timing and placements;
- decoded checks on original pairs;
- detection of four corrupted fixtures, built at test time in a temporary directory: changed multiplicities, full-video reversal, an invariant pair, and lossy long-GOP re-encoding;
- execution gates, and a mocked-transport smoke run of the original runner;
- the original independent verifier.

Sockets are blocked during the tests.

## Limitations

- **One model.** A single hosted model (Pegasus 1.6) was tested once, on 2026-11-26. Hosted behaviour, the API and its preprocessing can change, so reproducing the historical results here is not a new replication.
- **Easy stimuli.** The stimuli are synthetic: two isolated objects on a plain background, with long (2 s), well-separated (6 s onset asynchrony) events.
- **Ceiling.** Performance is at ceiling, which rules out comparisons between event types or placements.
- **Submission-boundary scope.** Frame equivalence is established at the submission boundary only; the provider's preprocessing is undocumented.
- **Behaviour, not mechanism.** The results are behavioural: sensitivity to temporal organisation, not a particular internal mechanism.
- **Sensitivity, not resolution.** Temporal sensitivity is not temporal resolution.
- **The 0.25 reference** assumes independent, unbiased guessing on each video. It is not a bound on all order-insensitive strategies.
- **The still-image control** is exploratory. It shows sensitivity to presentation order and does not explain the video result.
- **The unit was amended after M1 ran**, though before any scoring. The frozen M3 rule then disclosed, mechanically, that all executed primary pairs were both-correct, before M3 ran and before analysis.
- **Placement is imbalanced.** Anchors among the primary scenes are 8/9/7, and uneven within kinds.

## Citation

> David M. Woollard. *The Order of Things: Counterfactual Temporal Sensitivity in Pegasus 1.6.* Experiment Note 13, Standard AI, December 2026. https://labs.standard.ai/notes/Note-13.pdf
>
> Research artifact: https://github.com/woollard/note-013

Machine-readable metadata is in [`CITATION.cff`](CITATION.cff).

## License

**Code.** The author's code is released under the Apache License, Version 2.0 ([`LICENSE`](LICENSE), [`NOTICE`](NOTICE)).

**Stimuli.** The synthetic stimuli were generated procedurally by that code and are distributed with it.

**Model responses.** `results/main/m*/events.jsonl` contain responses generated by Twelve Labs' Pegasus 1.6. They are included for research reproducibility and remain subject to Twelve Labs' terms.

**Third-party software.** numpy, Pillow, ffmpeg and libx264 are third-party software and are not redistributed here. Twelve Labs and Pegasus are names of Twelve Labs, Inc.; this repository is not affiliated with or endorsed by Twelve Labs.
