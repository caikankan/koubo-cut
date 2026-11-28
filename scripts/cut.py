"""Cut retakes + compress ALL pauses above threshold with adaptive noise floor,
midpoint snapping, and 8ms anti-click fades. Supports audio-only and video+audio MP4."""
import argparse, json, os, subprocess, wave
from pathlib import Path
import numpy as np


def read_wav(path):
    with wave.open(path, "rb") as w:
        sr = w.getframerate()
        ch = w.getnchannels()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    return a.reshape(-1, ch) / 32768.0, sr, ch


def detect_silences(a, sr):
    hop = int(sr * 0.01)
    mono = a.mean(axis=1)
    n = len(mono) // hop
    rms = np.sqrt((mono[: n * hop].reshape(n, hop) ** 2).mean(axis=1) + 1e-12)
    db = 20 * np.log10(rms)
    floor = float(np.percentile(db, 8))
    speech = float(np.percentile(db, 70))
    thr = floor + (speech - floor) * 0.30
    quiet = db < thr
    runs, i = [], 0
    while i < n:
        if quiet[i]:
            j = i
            while j < n and quiet[j]:
                j += 1
            runs.append((i * 0.01, j * 0.01))
            i = j
        else:
            i += 1
    return runs, floor, speech, thr


def snap(t, runs, win=0.35):
    best = None
    for s, e in runs:
        if s - win <= t <= e + win and e - s >= 0.06:
            m = (s + e) / 2.0
            if best is None or abs(m - t) < abs(best - t):
                best = m
    return best if best is not None else t


def build_pieces(dur, runs, deletes, min_gap, gap_keep, pad):
    dels = []
    for item in deletes:
        s0, e0 = float(item["start"]), float(item["end"])
        reason = item.get("reason", "")
        s = s0 if item.get("nosnap_start") else snap(s0, runs)
        e = e0 if item.get("nosnap_end") else snap(e0, runs)
        dels.append((s, e, reason))

    keeps, cur = [], 0.0
    for s, e, _ in sorted(dels):
        if s > cur:
            keeps.append((cur, s))
        cur = max(cur, e)
    if cur < dur:
        keeps.append((cur, dur))

    pieces, n_comp = [], 0
    for ks, ke in keeps:
        t = ks
        for s, e in runs:
            if e <= ks or s >= ke:
                continue
            s2, e2 = max(s, ks), min(e, ke)
            if e2 - s2 < min_gap:
                continue
            at_start = abs(s2 - ks) < 1e-6
            at_end = abs(e2 - ke) < 1e-6
            if at_start and at_end:
                continue
            half = gap_keep / 2.0
            cut_s = s2 + (0.0 if at_start else half)
            cut_e = e2 - (0.0 if at_end else half)
            if cut_e > cut_s:
                if cut_s > t:
                    pieces.append((t, cut_s))
                t = cut_e
                n_comp += 1
        if ke > t:
            pieces.append((t, ke))

    pieces = [(round(s, 4), round(e, 4)) for s, e in pieces if e - s > 0.02]
    if pieces and runs and runs[0][0] <= 0.01:
        pieces[0] = (round(max(pieces[0][0], runs[0][1] - pad), 4), pieces[0][1])
    if pieces and runs and runs[-1][1] >= dur - 0.02:
        pieces[-1] = (pieces[-1][0], round(min(pieces[-1][1], runs[-1][0] + 0.30), 4))
    pieces = [(s, e) for s, e in pieces if e - s > 0.02]
    return dels, pieces, n_comp


def export_audio(a, sr, ch, pieces, out_wav, fade_ms=8.0):
    fade = int(sr * (fade_ms / 1000.0))
    segs = []
    for s, e in pieces:
        seg = a[int(s * sr) : int(e * sr)].copy()
        if len(seg) > 2 * fade and fade > 0:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)[:, None]
            seg[:fade] *= ramp
            seg[-fade:] *= ramp[::-1]
        segs.append(seg)
    y = np.concatenate(segs)
    pcm = (np.clip(y, -1.0, 1.0) * 32767).astype(np.int16)
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return len(y) / sr


def export_video(src_video, pieces, out_mp4, speed=1.0, fade_s=0.008):
    # Use ffmpeg filter_complex_script to avoid command-line length limits when there are 50+ cuts
    fc = []
    ins = []
    for i, (s, e) in enumerate(pieces):
        dur = e - s
        f = min(fade_s, dur / 4.0)
        fc.append(f"[0:v]trim=start={s:.4f}:end={e:.4f},setpts=PTS-STARTPTS[v{i}]")
        fc.append(
            f"[0:a]atrim=start={s:.4f}:end={e:.4f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d={f:.4f},afade=t=out:st={max(0.0, dur - f):.4f}:d={f:.4f}[a{i}]"
        )
        ins.append(f"[v{i}][a{i}]")
    fc.append(f"{''.join(ins)}concat=n={len(pieces)}:v=1:a=1[cv][ca]")
    if abs(speed - 1.0) > 1e-3:
        fc.append(f"[cv]setpts=PTS/{speed:.4f}[outv]")
        fc.append(f"[ca]atempo={speed:.4f}[outa]")
        vmap, amap = "[outv]", "[outa]"
    else:
        vmap, amap = "[cv]", "[ca]"

    script_path = Path(out_mp4).with_suffix(".ffscript")
    script_path.write_text(";\n".join(fc), encoding="utf-8")
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src_video),
        "-filter_complex_script", str(script_path),
        "-map", vmap, "-map", amap,
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True)
    script_path.unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="original video or audio path")
    ap.add_argument("--audio", required=True, help="48k/44.1k wav extracted from src")
    ap.add_argument("--deletes", required=True, help="JSON list of {start, end, reason}")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--mode", choices=["audio", "video"], default="video")
    ap.add_argument("--min-gap", type=float, default=0.30)
    ap.add_argument("--gap-keep", type=float, default=0.22)
    ap.add_argument("--pad", type=float, default=0.05)
    ap.add_argument("--speeds", default="1.0", help="comma-separated speeds, e.g. 1.0,1.2")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    a, sr, ch = read_wav(args.audio)
    dur = len(a) / sr
    runs, floor, speech, thr = detect_silences(a, sr)
    deletes = json.loads(Path(args.deletes).read_text(encoding="utf-8"))
    dels, pieces, n_comp = build_pieces(dur, runs, deletes, args.min_gap, args.gap_keep, args.pad)

    wav_1x = out_dir / "cut_1.0x.wav"
    new_dur = export_audio(a, sr, ch, pieces, wav_1x)

    # Record cumulative timeline mapping for easy stutter back-projection
    mapped = []
    acc = 0.0
    for s, e in pieces:
        mapped.append({"orig_s": s, "orig_e": e, "cut_s": round(acc, 4), "cut_e": round(acc + (e - s), 4)})
        acc += (e - s)

    (out_dir / "cutlist.json").write_text(
        json.dumps(
            {
                "orig_dur": round(dur, 3),
                "cut_dur": round(new_dur, 3),
                "floor_db": round(floor, 1),
                "speech_db": round(speech, 1),
                "thr_db": round(thr, 1),
                "min_gap": args.min_gap,
                "gap_keep": args.gap_keep,
                "deletes_count": len(dels),
                "pauses_compressed": n_comp,
                "dels": dels,
                "pieces": pieces,
                "map": mapped,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"floor={floor:.1f}dB speech={speech:.1f}dB thr={thr:.1f}dB | silences={len(runs)}")
    print(f"原长 {dur:.2f}s -> 剪后 {new_dur:.2f}s (省 {dur - new_dur:.2f}s) | 删重说 {len(dels)} 处，压缩停顿 {n_comp} 处，拼接段数 {len(pieces)}")
    for s, e, r in dels:
        print(f"  DEL {s:7.2f}-{e:7.2f} ({e-s:5.2f}s) {r}")

    speeds = [float(x.strip()) for x in args.speeds.split(",") if x.strip()]
    for sp in speeds:
        tag = f"{sp:.1f}x"
        mp3_out = out_dir / f"cut_{tag}.mp3"
        af = [] if abs(sp - 1.0) < 1e-3 else ["-af", f"atempo={sp:.4f}"]
        subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(wav_1x), *af, "-b:a", "192k", str(mp3_out)],
            check=True,
        )
        if args.mode == "video":
            mp4_out = out_dir / f"cut_{tag}.mp4"
            export_video(args.src, pieces, mp4_out, speed=sp)
            print(f"Exported video: {mp4_out}")
        else:
            print(f"Exported audio: {mp3_out}")


if __name__ == "__main__":
    main()
