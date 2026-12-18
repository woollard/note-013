"""Request-level cost estimation for Pegasus 1.6 (list prices read 2026-11-25; see
docs/API-INVESTIGATION.md). Deliberately conservative: every rounding is taken upward and unknown
token counts use stated ceilings."""
from __future__ import annotations

import math
from dataclasses import dataclass

PRICES = {
    "video_usd_per_hour": 1.75,          # [D] list price, Pegasus 1.6 analyze input (video)
    "image_usd_per_mtok": 3.00,          # [D] image input tokens
    "output_usd_per_mtok": 7.50,         # [D] output tokens
    "storage_usd_per_gb_month": 0.065,   # [D] stored ready assets
    "upload_usd": 0.0,                   # [D] not listed as billable (storage only)
    "source": "https://www.twelvelabs.io/list-price (read 2026-11-25)",
}
ASSUMPTIONS = {
    "prompt_tokens_billed_at_image_rate": 400,   # [U] whether text-prompt tokens are billed on video calls; assume yes
    "output_tokens_ceiling": 512,                # = max_tokens; API minimum is 512 (observed 2026-11-25)
    "tokens_per_image_ceiling": 440,             # 2x the smoke-test measurement (220 per 640x360 PNG)
    "token_period_rounding": 1000,               # [D] totals rounded up to next 1,000 per billing period
}


@dataclass(frozen=True)
class Request:
    kind: str                 # "video" | "images"
    video_seconds: float = 0.0
    n_images: int = 0
    max_output_tokens: int = ASSUMPTIONS["output_tokens_ceiling"]


def request_cost(r: Request, prices=PRICES, a=ASSUMPTIONS) -> float:
    if r.kind == "video":
        secs = math.ceil(r.video_seconds)                     # [D] rounded up to the second
        inp = secs * prices["video_usd_per_hour"] / 3600.0
        inp += a["prompt_tokens_billed_at_image_rate"] * prices["image_usd_per_mtok"] / 1e6
    elif r.kind == "images":
        inp = (r.n_images * a["tokens_per_image_ceiling"] + a["prompt_tokens_billed_at_image_rate"]) \
            * prices["image_usd_per_mtok"] / 1e6
    else:
        raise ValueError(r.kind)
    return inp + r.max_output_tokens * prices["output_usd_per_mtok"] / 1e6


def plan_cost(requests: list[Request], n_assets: int = 0, asset_mb: float = 1.0, storage_months: float = 1.0,
              retry_factor: float = 1.25) -> dict:
    """Phase estimate. retry_factor inflates request cost for retries of failed/timeout calls
    (a retried call is assumed to be billed in full). Storage is charged for whole months."""
    base = sum(request_cost(r) for r in requests)
    out_tok = sum(r.max_output_tokens for r in requests) * retry_factor
    rounding = ASSUMPTIONS["token_period_rounding"] * PRICES["output_usd_per_mtok"] / 1e6 \
        + ASSUMPTIONS["token_period_rounding"] * PRICES["image_usd_per_mtok"] / 1e6
    storage = n_assets * asset_mb / 1024 * PRICES["storage_usd_per_gb_month"] * math.ceil(storage_months)
    total = base * retry_factor + rounding + storage
    return {"n_requests": len(requests), "base_usd": base, "retry_factor": retry_factor,
            "token_rounding_usd": rounding, "storage_usd": storage, "total_usd": total,
            "output_tokens_ceiling": out_tok}


# Measured in smoke-v2 run-2 (2026-11-25), Pegasus 1.6, 640x360 24 fps 12 s, prompts ~90 words:
MEASURED = {
    "video_input_tokens_per_12s_call": 4617,     # max observed (4512-4617); 6-s window: 2629
    "output_tokens_per_answer": 14,              # max observed (7-14), JSON answers
    "image_tokens_per_image": 220,               # (4577 - 617) / 18, 640x360 PNG
    "image_call_base_tokens": 177,               # 617 - 2 x 220 (prompt + overhead)
    "retries_observed": 0,                       # 0 of 16 calls (plus 5 HTTP 400 in run-1, unbilled)
    "duration_counter_decrement_s": {"12s_call": 12, "6s_window": 6},
}
BILLING_MODELS = ("A_list_price", "B_plus_prompt_tokens", "C_all_input_tokens")


def video_call_cost(seconds: float, model: str = "C_all_input_tokens", out_tokens: int | None = None) -> float:
    """Per-call cost of a video request under three readings of the price list. A: duration +
    output only. B: A + ~650 prompt tokens at the token rate. C: A + every reported input token
    (incl. video tokens) at the token rate. C is the ledger's settlement policy until the owner
    reconciles against the billing dashboard."""
    secs = math.ceil(seconds)
    out = (MEASURED["output_tokens_per_answer"] if out_tokens is None else out_tokens) * PRICES["output_usd_per_mtok"] / 1e6
    base = secs * PRICES["video_usd_per_hour"] / 3600 + out
    if model == "A_list_price":
        return base
    if model == "B_plus_prompt_tokens":
        return base + 650 * PRICES["image_usd_per_mtok"] / 1e6
    if model == "C_all_input_tokens":
        return base + MEASURED["video_input_tokens_per_12s_call"] * (secs / 12) * PRICES["image_usd_per_mtok"] / 1e6
    raise ValueError(model)


def image_call_cost(n_images: int, out_tokens: int | None = None) -> float:
    toks = MEASURED["image_call_base_tokens"] + n_images * MEASURED["image_tokens_per_image"]
    out = (MEASURED["output_tokens_per_answer"] if out_tokens is None else out_tokens) * PRICES["output_usd_per_mtok"] / 1e6
    return toks * PRICES["image_usd_per_mtok"] / 1e6 + out
