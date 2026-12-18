# Data and artifacts

This page describes every historical record in the repository. All of them were produced by the original
experiment unless the **Status** column says otherwise. `publication/PROVENANCE.json` gives, for every file:
- its original path and source tag;
- its sha256;
- whether it is byte-identical or sanitized.

| Path | Status | What it is |
|---|---|---|
| `stimuli/main-v1/manifest.jsonl` | original, frozen at `main-frozen` | One row per generated video (224 rows), described below. |
| `stimuli/main-v1/frames.json` | original | Table of distinct source-frame hashes (sha256 of the RGB array). `sequence_rle` indexes into it. |
| `stimuli/main-v1/assignment.json`, `balance_audit.json` | original | Per-family factor bits, stage, half-block, anchor, colours and shapes. Balance counts per stage. |
| `stimuli/main-v1/verification.json` | original | Build-time checks for all 112 pairs: source checks 1–7, decoded checks D1–D11, pixel oracle 6b, and sampler-multiset equality at 0.5, 1, 2 and 4 Hz. |
| `stimuli/main-v1/image_sets_v2.json`, `images-v2/` | original | Still-image control: 48 sets of 10 PNG stills (`img00`–`img09`). Twin sets are byte-identical. |
| `stimuli/main-v1/videos/*.mp4` | original | The 102 distinct files that were uploaded and submitted. |
| `plans/main-m1`, `main-m2`, `main-m3-candidates` | original, frozen at `main-frozen` | Request plans with their sha256. |
| `plans/main-m3` | original, derived after M2 by the frozen rule | 48 image requests (0 recognition requests). |
| `results/main/m1`, `m2`, `m3/events.jsonl` | **sanitized** original | Raw runner event logs: 176 requests. See below. |
| `results/main/main-analysis-a1.json` | original | Output of the amended analysis. This is the authoritative frozen result. |
| `results/main/main-analysis-original-superseded.json` | original | Output of the originally frozen family-level analysis, kept as a superseded record. Its unit is invalid. |
| `results/main/amendment1-audit.json` | original, frozen at `main-analysis-a1` | Scene audit: scene labels, primary balance, duplicate requests, and precision at n = 24. |
| `results/main/derive-m3.json` | original | Output of the frozen M3 rule. |
| `results/main/freeze-checks.json`, `integrity-*.json` | original | Freeze-time checks: build, rebuild, balance and plan integrity (I1–I7, M1–M7). |
| `results/main/NOTE13-RESULTS.md` | original | The author's results record, written 2026-11-26. |
| `results/build-main-v1.log`, `build-check-main-v1.log` | original | Build log and byte-identical rebuild log of main-v1. |
| `results/encoding-study.json` | original | Comparison of encoding profiles that motivated `h264_intra_qp`. |
| `runs/` | **new**, not committed | Every output of the public workflows. |

The 96 recognition-candidate videos (48 pairs) were never requested: the frozen M3 rule selected none. They are not included. `analysis/regenerate_stimuli.py` rebuilds them, and their hashes are in the manifest.

## `manifest.jsonl` (one JSON object per video)

| Field | Meaning |
|---|---|
| `video_id` | Opaque id: `v` + 12 hex of sha256(`n13|config hash|family|variant`). It carries no answer information. |
| `file`, `file_sha256` | Path relative to `stimuli/main-v1/` and the file hash. Exact-duplicate realisations have different ids but the same hash; only one copy per hash is included. |
| `family` | `family_id` (`M-<kind>-NNN`), `seed`, and `objects` (`obj_id` o0/o1, `color`, `shape`, `side`). Also `actor_a` (the object acting first in v1), `option_first`, `mention_first`, and `base_direction` (direction kind only). |
| `pair_id`, `role` | Counterfactual pair (`<family>/B/g96/o<offset>` for interior, `<family>/A` for direction, `<family>/C/s120` for recognition) and member (`v1`/`v2`). |
| `condition`, `kind` | `B_interior`, `A_direction` or `C_recognition`; and `rise`, `region`, `pulse` or `vertical`. |
| `timeline` | Events as `{actor, event (A/B/move/single), start, end}`, in frames, with `[start, end)`. |
| `oracle`, `timeline_oracle` | Correct answer label: an object id, or `up`/`down`. |
| `prompt` | `text`, `options` (in presentation order, with semantic labels) and `response_schema`. |
| `params` | `layout` (`T, d, a, g, c, offset, slot1, slot2, onset_asynchrony`), `stage`, `anchor`, `half`, `role_in_study`. |
| `sequence_rle` | Source frame sequence as `[[frame-table index, 1], …]`. |
| `multiset_sha256` | sha256 of the sorted source-frame hashes. |
| `decoded_frame_md5` | 288 per-frame MD5s of the decoded native yuv420p frames, from ffmpeg `framemd5`. |
| `encode`, `probe` | The exact ffmpeg command, and ffprobe facts (codec, profile, pixel format, size, fps, frame count, duration, bytes). |

## Plans (`plans/*/plan.json`)

**Top level:**
- `plan_id`, `phase`, `stage`, `model_name` (`pegasus1.6`), `max_retries` (2), `order_seed`;
- `stimulus_dir`, `stimulus_manifest_sha256`;
- `uploads`: one entry per distinct file, with `file`, `file_sha256` and `upload_name` (`u<16 hex of the sha256>.mp4`);
- `requests` (in execution order).

**Each request** has:
- `request_id` (`M1-<video_id>` …), `kind` (`video` or `images`), `video_id` or `pair_id`;
- `prompt`, `options`, `response_format` (JSON schema with a `pattern` alternation of the two option texts);
- `params` (`temperature` 0.0, `max_tokens` 512), `billable_seconds` (12.0), `pair_key`, `purpose`.

`purpose` and `pair_key` are local bookkeeping. They are **not** sent to the provider: the wire body is listed in `experiment/rerun.py`, and the test `test_wire_body_carries_no_answer_metadata` checks it.

## Event logs (`results/main/m*/events.jsonl`)

There is one JSON object per runner event, in the runner's own order. Each line has `ts` in UTC.

| Event | Fields |
|---|---|
| `run_start` | `plan_sha256`, `phase`, `model_requested`, `key_fingerprint` (**redacted**) |
| `asset_created`, `asset_ready` | `file_sha256`, `http_status`, `latency_s`, and the provider's asset record (its `_id` and `asset_id` are **replaced** with `asset-<12 hex of file sha256>`). The record includes duration, fps, size and technical metadata. |
| `attempt_start` | `request_id`, `attempt`, `request_body` (the exact wire body; for images, each image is recorded by its file sha256), `request_body_sha256` (of the original, unsanitized body), `estimate_usd` (the runner's conservative local list-price reservation, not a bill) |
| `attempt_end` | `http_status`, `latency_s`, rate-limit headers, `response_raw` (the provider's full response text), `charged_usd` (the local list-price estimate; the account was on a free plan and $0 was charged) |
| `result` | `outcome` (`answered`), `data` (the model's text), `parsed` (`category` valid/ambiguous/refusal/malformed, `label`, `source`, `matched`), `parser` (`n13.scoring.parse v1`), `finish_reason`, `usage`, `response_id`, `attempts` |

Nothing in a response was changed. `publication/sanitize_events.py` documents the two replacements. `tests_artifact` checks that the original parser reproduces every recorded `parsed` value from `data`.

## Outputs of the public workflows (all under `runs/`)

| Directory | Produced by |
|---|---|
| `runs/public-reproduce/` | `analysis/reproduce_note.py`: `reproduction.json`, plus re-run copies of both original analyses (with an empty `accounting` block) |
| `runs/public-independent/` | `analysis/verify_independent.py`: the original verifiers' output |
| `runs/public-verify-stimuli/` | `analysis/verify_stimuli.py`: per-pair decoded checks |
| `runs/public-regenerate/` | `analysis/regenerate_stimuli.py`: the regenerated `main-v1/` and `regeneration-report.json` |
| `runs/<your run name>/` | `experiment/rerun.py`: plan (smoke), `AUTHORIZATION.json`, `ledger.jsonl`, `events.jsonl`, scored analysis |
