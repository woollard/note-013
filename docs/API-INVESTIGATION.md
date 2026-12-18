# API compatibility and pricing: Twelve Labs Pegasus 1.6

I read only public documentation on 2026-11-25. I did not create an account, use an API key or make any call. Each claim is tagged:

- **[D]**: explicitly documented;
- **[I]**: inferred;
- **[U]**: unknown or undocumented.

Some long API-reference pages were read only in part (the first ~100k characters).

## 0. Observed in the smoke test (2026-11-25)

The observations below supersede [U] items further down. Full evidence is in `results/smoke/SMOKE-REPORT.md`.

- **`max_tokens`** must be 512–98,304 for pegasus1.6 sync analyze. A smaller value returns HTTP 400 `parameter_invalid`.
- **Encodings:** an all-I constant-QP H.264 High yuv420p MP4 with no audio is accepted. So is H.264 lossless (High 4:4:4 Predictive). In both cases the asset `technical_metadata` matches the file exactly.
- **Schemas:** `response_format` json_schema with `pattern`, with `enum`, or absent all work. `data` is a JSON string.
- **Determinism:** at temperature 0, 3/3 repeats were byte-identical (one item).
- **Duration billing:** analysed duration is metered per call, by window. The `X-Ratelimit-Duration` counter dropped 12 per 12-s call and 6 for a 0–6 s window.
- **Tokens:** a 12-s 640×360 video reports ≈ 4,600 `input_tokens`. Images take ≈ 220 tokens each; image calls do not consume Duration.
- **Model echo:** the response does not echo the model.
- **Latency:** 3–5 s, with one 65-s outlier.
- **Unresolved:** whether the ≈ 4,600 video input tokens are billed on top of duration. This needs dashboard reconciliation.

## 1. Model and API

| Item | Finding |
|---|---|
| Model id | **[D]** `pegasus1.6` (and `pegasus1.5`). **`model_name` defaults to `pegasus1.5`**, so it must always be set explicitly. <https://docs.twelvelabs.io/api-reference/analyze-videos/analyze> |
| API | **[D]** `https://api.twelvelabs.io/v1.3`, with auth in the `x-api-key` header. |
| Release | **[D]** Pegasus 1.6 was introduced on 2026-10-06. Pegasus 1.2 was removed on 2026-08-18. <https://docs.twelvelabs.io/docs/release-notes> |
| Endpoints | **[D]** Analysis is `POST /v1.3/analyze` (sync, streaming by default) or `POST /v1.3/analyze/tasks` (async). **[D]** Batch analysis does not support 1.6. |
| SDK | **[D]** `twelvelabs` 1.3.8 on PyPI. We would not need it: stdlib `urllib` is enough and adds no dependency. |
| Legacy endpoints | **[U]** I found no current docs for `/generate`, `/summarize` or `/gist`. |

## 2. Video input

- **[D]** No index is needed. The `video` parameter takes one of three forms:
  - `{type: url}`: a public direct media URL;
  - `{type: asset_id}`: the asset must have status `ready`;
  - `{type: base64_string}`: at most 30 MB in the analyze reference, but 36 MB on the upload-methods page, which **conflicts**.
- **[D]** Pegasus 1.5+ does not accept video ids from indexing tasks.
- **[D]** Assets come from `POST /v1.3/assets` (multipart), and the client polls until the asset is `ready`. An asset is "a reusable resource with a unique identifier". Inline URL and base64 inputs cannot be reused across operations.
- **[D]** Limits for Pegasus 1.6:
  - duration up to 2 h; the analysis window is ≥ 1 s (the minimum was lowered from 4 s on 2026-09-10);
  - resolution 360×360 to 5184×2160;
  - aspect ratio between 1:1 and 2.4:1, either orientation;
  - "FFmpeg supported" formats;
  - ≤ 10 GB; a direct local upload is ≤ 200 MB.
- **[U]** No codec or pixel format is documented: H.264 is not stated as required, and lossless or 4:4:4 profiles are not mentioned. **[D]** The FAQ's troubleshooting advice re-encodes to `libx264` + `aac`.
- **[U]** The docs do not say whether an audio track is required. **[D]** Audio is analysed and counts toward the context.
- **[U]** No frame-rate limits are documented.

**Our files:** 640×360 (16:9) H.264 High profile, yuv420p, intra-only constant QP, 24 fps, 12 s, MP4, no audio. Each is about 0.57–1.0 MB (see `results/encoding-study.json`), well inside every limit including base64.

## 3. Transcoding and temporal sampling: the central unknown

- **[U]** Neither server-side transcoding nor a frame sampling rate is documented for 1.5 or 1.6.
- **[D]** Assets get HLS renditions (`enable_hls` defaults to true). **[I]** That suggests a server-side re-encode, but the docs do not say which rendition Pegasus reads.
- **[D]** The FAQ mentions "positional encoding", and 1.5 advertises temporal grounding and timestamp identification. **[D]** Segmentation needs ≥ 2 s per segment. **[I]** That 2-s floor hints at coarse temporal granularity.
- **[I]** The 2024 Pegasus-1 technical report used 1 fps in an *illustrative* token calculation. It is not a 1.6 specification.

**Consequences for the design:**

1. Exact decoded-frame equivalence can be verified only for the file **we submit**. What Pegasus actually sees is unverifiable from outside. `results/encoding-study.json` bounds the effect of a plausible server re-encode (Section 4 of `DESIGN.md`).
2. Events must survive sparse sampling. Every event therefore holds its displaced state for a plateau (default 1.0 s), and `n13.sampling` computes, for candidate rates and phases, how many sampled frames fall in each event.
3. One structural property holds for *any* timestamp-based sampler (`DESIGN.md` §3.3). The two pair members contain the same content in swapped slots at identical times, so the sampled frame multisets are also identical.

## 4. Generation parameters and structured output

- **[D]** `temperature` defaults to 0.2, with range 0–1. **[U]** No seed or determinism control exists. We use temperature 0 and measure repeat-call agreement in the smoke test.
- **[D]** `max_tokens` defaults to 4096 (sync). **[D]** The context is 261,120 tokens.
- **[D]** `response_format: {type: "json_schema", json_schema: ...}` is supported, and "the schema takes precedence over the prompt".
  - Supported keywords include `type`, `required`, `pattern`, `anyOf`, `minimum`/`maximum` and `$ref`.
  - `minLength`/`maxLength` are rejected.
  - **[U]** `enum` is not listed, so it may not be supported. Use `anyOf` of `const`-like patterns, or `pattern: "^(the red circle|the blue square)$"`. To be verified in the smoke test.
- **[D]** Responses carry `finish_reason` (`stop` or `length`) and `usage` (`input_tokens`, `output_tokens`).

## 5. Image input: makes the unordered-frame control feasible

- **[D]** Only Pegasus 1.6 accepts images, via the same `/analyze` endpoint with `image`:
  - 1–20 images per request, mutually exclusive with `video`;
  - JPEG, PNG, WebP, GIF or BMP;
  - ≤ 20 MB and ≤ 16.7 MP per image;
  - each image needs a `name`.
- **[I]** The unordered-frame control can therefore be ≤ 20 stills per request, sent in a canonical (hash-sorted) order that is identical for both pair members.
- Image names must be opaque: `img00`–`img19` in canonical order, never source indices.
- **[U]** Tokens per image are not documented. Image input is priced per token (below), so this control's cost cannot be bounded until it is measured (smoke test S6).

## 6. Pricing and billing

- **[D]** List prices for Pegasus 1.6 (<https://www.twelvelabs.io/list-price>):
  - video input **$1.75 per hour**, i.e. $0.000486/s;
  - image input **$3 per 1M tokens**;
  - output **$7.50 per 1M tokens**;
  - storage of ready assets **$0.065 per GB-month**.
- **[D]** Duration is metered per event, **rounded up to the second**. Tokens are rounded up to the next 1,000 **on the period total**. **[D]** The billable duration is the `start_time`/`end_time` window, or the whole video.
- **[U]** No per-video minimum charge is stated. **[I]** Each analyze call re-bills the video duration: there is no indexing step to amortise.
- **[D]** Uploading assets is not listed as a billable event, apart from storage.
- **[D]** Plans (new billing, from 2026-10-15):
  - Free: $0, 3 GB storage, "Basic" allowance;
  - Plus: $29/month;
  - Pro: $99/month.
  - Free and Plus have no overage: requests are blocked at the limit.
  - **[U]** The amount of the new Free allowance is not published. The legacy Free plan had 600 cumulative minutes.
- **[D]** Free-tier rate limits for analyze: 60 requests/min, 1,000 requests/day, 600 duration-min/hour, 30k output tokens/min. For upload: 60/min. A 429 response carries `Retry-After`.

**Per-call estimate for one 12-s video with a short answer:**

| Component | Amount | Cost |
|---|---|---|
| Video input | 12 s × $0.000486 | $0.005833 |
| Output | ≤ 64 tokens × $7.50/M | $0.00048 |
| **Total (conservative, ceilings)** | | **≈ $0.0063** |

The implementation is `budget/cost.py`. Two conservative choices are built into it:

1. The prompt text is assumed to be billed at the image-token rate, at 400 tokens, until the smoke test shows otherwise.
2. The period-level 1,000-token rounding is added once per phase.

Storage: 200 assets × 1 MB ≈ 0.2 GB, about $0.013/month. The estimator includes it, and assets are deleted after the main study.

## 7. Open items, to be resolved by the smoke test (not by assumption)

| # | Unknown | How the smoke test resolves it |
|---|---|---|
| U1 | Whether intra-only High-profile yuv420p MP4 without audio is accepted | Upload status reaches `ready` |
| U2 | Whether `enum`/`pattern` work in `response_format` | One call per variant |
| U3 | Whether the prompt text is billed as tokens on video calls | Compare `usage` with the ledger |
| U4 | Repeat-call determinism at temperature 0 | 3 repeats of one item |
| U5 | Whether 1.6 behaves differently on 12-s synthetic clips (e.g. refusals) | Inspect the raw responses |
| U6 | Tokens per image | One image request with `usage` |
| U7 | Whether the asset's stored original equals our file (download / HLS) | Fetch the asset's URL if exposed; else record as unverifiable |
| U8 | Sampling rate | **Not resolvable directly.** It is probed behaviourally in the pilot (event-duration ladder, `DESIGN.md` §8) |
