# Twelve Labs v1.3 wire format used by `n13.runner`

Read 2026-11-25 from the public docs and the official SDK source (twelvelabs-python 1.3.8). No calls were made to produce it.

- Base URL: `https://api.twelvelabs.io/v1.3`.
- Header: `x-api-key: <raw key>`, with no "Bearer" prefix.
- Status tags: **[D]** documented; **[U]** undocumented.

| Operation | Request | Response |
|---|---|---|
| Create asset | `POST /assets`, multipart: `method=direct`, `file`, optional `filename`, `enable_hls`, `enable_thumbnail`, `user_metadata` (JSON string). Limit: 200 MB direct. | 201 `{"_id", "method", "status": "processing", "filename", "file_type", "created_at"}`. **The id field is `_id`.** |
| Retrieve asset | `GET /assets/{id}` | `status` ∈ processing / ready / failed; `size`, `duration`, `technical_metadata{video_width, video_height, video_fps, video_duration_seconds, file_size_bytes, …}`; `hls{manifest_url (1-h signed), status}`; `error{message}`. **[U]** no original-file download URL. |
| Delete asset | `DELETE /assets/{id}` | 2xx (204 likely) **[U]** |
| List assets | `GET /assets?page&page_limit≤50&filename` | `{data:[…], page_info}` |
| Analyze (sync) | `POST /analyze` JSON: `model_name:"pegasus1.6"` (the **default is pegasus1.5**), `video:{type:"asset_id", asset_id}`, `prompt`, `temperature` 0–1, `max_tokens`, **`stream:false`** (the default is true and returns NDJSON), `response_format:{type:"json_schema", json_schema:{…}}`, optional `start_time`/`end_time` (window ≥ 1 s) | `{id, data (STRING, even with a schema), finish_reason: stop\|length, usage:{output_tokens, input_tokens?}, error?}`. **[U]** the model is not echoed. |
| Analyze (images) | Same endpoint with `image:[{name, base64_string\|url\|asset_id}]`: 1–20 items, pegasus1.6 only, not combinable with `video`. `name` uses `[A-Za-z0-9_]`. The prompt must reference all images as `<@name>` or none of them. | Same as above. **[U]** whether `input_tokens` includes image tokens. |

## Schema keywords

- **Rejected (422):** `minLength`, `maxLength`, `additionalProperties`, `uniqueItems`, `maxItems`.
- **Restricted:** `minItems` accepts only 0 or 1. Composition is `anyOf` only.
- **Not listed:** `pattern` and `enum`. We test both in the smoke test.

## Errors

- Shape: `{"code", "message"}`.
- 400:
  - `parameter_invalid`
  - `parameter_not_provided`
  - `parameter_unknown`
  - `token_limit_exceeded`
- 401: `api_key_invalid`.
- 404: unknown asset.
- 422:
  - `usage_limit_exceeded`
  - `workload_allowance_exhausted`
  - schema rejections
- 429: `too_many_requests`, with `Retry-After` in seconds.
- Rate-limit headers: `X-Ratelimit-<Label>-Limit|Remaining|Reset`.

## Billing of failures

- **[U]** No page says whether failed (4xx/5xx), truncated or rate-limited calls are billed.
- The one exception: input-token 429s count no tokens.
- The runner therefore charges every attempt at its full estimate. The only exceptions, charged at $0, are 400, 401, 403 and 404: those are rejected at request validation or authentication. Success, 422, 429, 5xx, timeouts and connection drops are all charged in full. 429 is included because only the input-token dimension is documented as uncounted.
- **[U]** There is no idempotency key, so a timed-out request may still have run.
- **[U]** There is no usage API: reconciliation uses `usage` plus the account dashboard.
