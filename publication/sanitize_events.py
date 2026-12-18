"""Publication sanitization of the original runner event logs (results/main/m*/events.jsonl).

Newly authored for the public repository; it is not part of the original experiment. It was run
once, by the author, on the private originals. The public copies are its output.

Replaced fields (account-specific identifiers only; nothing scientific changes):
  * run_start.key_fingerprint                -> "<REDACTED>"   (first 8 hex of SHA-256 of the API key)
  * provider asset ids                       -> "asset-<first 12 hex of the file's SHA-256>"
      asset_created.response._id, asset_ready.asset._id, asset_ready.asset_id,
      attempt_start.request_body.video.asset_id
    The replacement is derived from the public video file hash, so the request -> file link
    stays checkable.
Everything else (prompts, schemas, raw responses, parsed answers, response ids, timestamps, rate-limit
headers, latencies, the runner's local list-price estimates) is unchanged and in the original key
order and JSON formatting. `attempt_start.request_body_sha256` is left as recorded; it hashes the
original body, which contained the provider asset id, so it cannot be recomputed from the public
copy (see publication/PROVENANCE.json for the original file hashes).

  python3 publication/sanitize_events.py <original events.jsonl> <public events.jsonl>
"""
import json
import sys


def sanitize(lines):
    aid = {}
    for ln in lines:                              # first pass: provider asset id -> file hash
        e = json.loads(ln)
        if e.get("event") == "asset_ready":
            aid[e["asset_id"]] = "asset-" + e["file_sha256"][:12]
        elif e.get("event") == "asset_created" and isinstance(e.get("response"), dict) and "_id" in e["response"]:
            aid[e["response"]["_id"]] = "asset-" + e["file_sha256"][:12]
    out = []
    for ln in lines:
        e = json.loads(ln)
        ev = e.get("event")
        if ev == "run_start" and "key_fingerprint" in e:
            e["key_fingerprint"] = "<REDACTED>"
        elif ev == "asset_created" and isinstance(e.get("response"), dict) and "_id" in e["response"]:
            e["response"]["_id"] = aid[e["response"]["_id"]]
        elif ev == "asset_ready":
            e["asset_id"] = aid[e["asset_id"]]
            e["asset"]["_id"] = aid[e["asset"]["_id"]]
        elif ev == "attempt_start" and isinstance(e.get("request_body", {}).get("video"), dict):
            v = e["request_body"]["video"]
            v["asset_id"] = aid[v["asset_id"]]
        out.append(json.dumps(e, sort_keys=True))   # the runner wrote sort_keys=True, default separators
    return out


if __name__ == "__main__":
    src, dst = sys.argv[1:3]
    lines = [x for x in open(src).read().splitlines() if x.strip()]
    # the original lines must round-trip unchanged through json -> json.dumps(sort_keys=True)
    assert all(json.dumps(json.loads(x), sort_keys=True) == x for x in lines), "unexpected original formatting"
    res = sanitize(lines)
    open(dst, "w").write("".join(x + "\n" for x in res))
    print(f"{src}: {len(res)} events")
