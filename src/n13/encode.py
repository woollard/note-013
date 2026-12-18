"""ffmpeg encoding / decoding / probing. All calls are local; nothing touches the network."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np

# Each profile: (container ext, ffmpeg video args). All profiles strip metadata and use
# bit-exact muxing so that nothing non-visual (timestamps, encoder strings) differs by item.
_COMMON_TAIL = ["-map_metadata", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact", "-an"]
PROFILES = {
    # Submission candidate: every frame an IDR/I frame at constant QP; no rate-control state is
    # carried between frames, so identical source frames should encode to identical slices.
    "h264_intra_qp": ("mp4", lambda qp: ["-c:v", "libx264", "-preset", "medium", "-pix_fmt", "yuv420p",
                                         "-profile:v", "high", "-qp", str(qp),
                                         "-x264-params", "keyint=1:min-keyint=1:scenecut=0:bframes=0:threads=1",
                                         "-movflags", "+faststart"]),
    # Intra-only but CRF: rate control (complexity blur / qcomp) looks across neighbouring frames.
    "h264_intra_crf": ("mp4", lambda qp: ["-c:v", "libx264", "-preset", "medium", "-pix_fmt", "yuv420p",
                                          "-profile:v", "high", "-crf", "18",
                                          "-x264-params", "keyint=1:min-keyint=1:scenecut=0:bframes=0:threads=1"]),
    # Mathematically lossless in YUV (High 4:4:4 Predictive profile, even for 4:2:0).
    "h264_lossless_420": ("mp4", lambda qp: ["-c:v", "libx264", "-preset", "medium", "-pix_fmt", "yuv420p",
                                             "-qp", "0", "-x264-params", "threads=1"]),
    "h264_lossless_444": ("mp4", lambda qp: ["-c:v", "libx264", "-preset", "medium", "-pix_fmt", "yuv444p",
                                             "-qp", "0", "-x264-params", "threads=1"]),
    # Typical web delivery: long GOP, B-frames, CRF. Expected to violate decoded equivalence.
    "h264_default": ("mp4", lambda qp: ["-c:v", "libx264", "-preset", "medium", "-pix_fmt", "yuv420p",
                                        "-crf", "23", "-x264-params", "threads=1"]),
}


def encode(frames_iter, n_frames: int, width: int, height: int, fps: int, out: Path,
           profile: str = "h264_intra_qp", qp: int = 10) -> dict:
    ext, args = PROFILES[profile]
    out = Path(out)
    cmd = (["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{width}x{height}", "-r", str(fps), "-i", "-"] + args(qp) + _COMMON_TAIL + ["-r", str(fps), str(out)])
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    count = 0
    for fr in frames_iter:
        p.stdin.write(np.ascontiguousarray(fr, dtype=np.uint8).tobytes())
        count += 1
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError(f"ffmpeg failed for {out}")
    if count != n_frames:
        raise RuntimeError(f"wrote {count} frames, expected {n_frames}")
    return {"profile": profile, "qp": qp, "cmd": cmd[:-1] + [out.name]}


def encode_sequence(seq: list, store, cfg, out: Path) -> dict:
    sc = cfg.scene
    return encode((store.pixels(h) for h in seq), len(seq), sc.width, sc.height, sc.fps, out,
                  cfg.encode.profile, cfg.encode.qp)


def file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def probe(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_format", "-show_streams",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def probe_summary(path: Path) -> dict:
    j = probe(path)
    v = [s for s in j["streams"] if s["codec_type"] == "video"]
    if len(v) != 1:
        raise ValueError("expected exactly one video stream")
    v = v[0]
    num, den = (int(x) for x in v["r_frame_rate"].split("/"))
    return {"codec": v["codec_name"], "profile": v.get("profile"), "pix_fmt": v["pix_fmt"],
            "width": v["width"], "height": v["height"], "fps": num / den,
            "nb_read_frames": int(v["nb_read_frames"]), "duration": float(j["format"]["duration"]),
            "n_streams": len(j["streams"]), "format_tags": j["format"].get("tags", {}),
            "stream_tags": v.get("tags", {}), "size": int(j["format"]["size"])}


def decode_frames(path: Path, width: int, height: int, pix_fmt: str = "rgb24"):
    """Yield decoded frames (no frame-rate conversion, no dropping/duplication)."""
    bpp = {"rgb24": 3}.get(pix_fmt)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(path), "-fps_mode", "passthrough",
           "-f", "rawvideo", "-pix_fmt", pix_fmt, "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    n = width * height * bpp
    while True:
        buf = p.stdout.read(n)
        if not buf:
            break
        if len(buf) != n:
            raise RuntimeError("short frame read")
        yield np.frombuffer(buf, dtype=np.uint8).reshape(height, width, 3)
    if p.wait() != 0:
        raise RuntimeError(f"decode failed: {path}")


def decoded_native_hashes(path: Path) -> list[str]:
    """Per-frame MD5 of the decoder output in the stream's native pixel format (no colour conversion)."""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(path), "-fps_mode", "passthrough",
                          "-f", "framemd5", "-"], capture_output=True, text=True, check=True).stdout
    return [ln.rsplit(",", 1)[1].strip() for ln in out.splitlines() if ln and not ln.startswith("#")]


def decoded_rgb_hashes(path: Path, width: int, height: int) -> list[str]:
    return [hashlib.sha256(f.tobytes()).hexdigest() for f in decode_frames(path, width, height)]
