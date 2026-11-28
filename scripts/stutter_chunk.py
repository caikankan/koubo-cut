"""Chunked, disfluency-preserving transcription + adjacent-repeat finder.
Run with CHUNK=3.5 and CHUNK=5.5 to expose fast stutters Whisper normally hides."""
import json, os, re, subprocess, sys, tempfile, wave
import numpy as np
from faster_whisper import WhisperModel


def main():
    if len(sys.argv) < 2:
        print("Usage: CHUNK=3.5 python stutter_chunk.py <audio16k.wav> [out.json]")
        sys.exit(1)

    src = sys.argv[1]
    out_json = sys.argv[2] if len(sys.argv) >= 3 else "chunks_cut.json"
    chunk_len = float(os.environ.get("CHUNK", "3.5"))

    with wave.open(src, "rb") as w:
        sr = w.getframerate()
        ch = w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        if ch == 2:
            x = x.reshape(-1, 2).mean(1)
    dur = len(x) / sr
    hop = int(sr * 0.01)
    n = len(x) // hop
    db = 20 * np.log10(np.sqrt((x[: n * hop].reshape(n, hop) ** 2).mean(1)) + 1e-9)
    fl, sp = np.percentile(db, 8), np.percentile(db, 70)
    quiet = db < fl + 0.3 * (sp - fl)

    splits, i = [], 0
    while i < n:
        if quiet[i]:
            j = i
            while j < n and quiet[j]:
                j += 1
            if j - i >= 15:
                splits.append((i + j) / 200.0)
            i = j
        else:
            i += 1

    chunks, start = [], 0.0
    for s in splits + [dur]:
        if s - start >= chunk_len or s == dur:
            chunks.append((start, s))
            start = s

    m = WhisperModel("small", device="cpu", compute_type="int8")
    prompt = "当然，如果你要，当然如果你想，切切回英文，我我我觉得，这个这个，就就是。"
    rows = []
    with tempfile.TemporaryDirectory() as td:
        tmp_wav = os.path.join(td, "chunk.wav")
        for a, b in chunks:
            subprocess.run(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{a:.2f}", "-t", f"{b - a:.2f}",
                 "-i", src, "-ac", "1", "-ar", "16000", tmp_wav],
                check=True,
            )
            segs, _ = m.transcribe(
                tmp_wav, language="zh", word_timestamps=True, vad_filter=False,
                initial_prompt=prompt, condition_on_previous_text=False, temperature=0.0,
            )
            ws = [(w.start + a, w.end + a, re.sub(r"[，。,.?？!！、\s]", "", w.word)) for s in segs for w in (s.words or [])]
            ws = [w for w in ws if w[2]]
            rows.append({"a": round(a, 2), "b": round(b, 2), "words": ws})
            print(f"[{a:7.2f}-{b:7.2f}] " + "".join(w[2] for w in ws), flush=True)

    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)

    legit = {"看看", "谢谢", "常常", "试试", "刚刚", "慢慢", "好好", "点点", "往往", "常常", "AA"}
    print(f"\n--- 疑似重复 (CHUNK={chunk_len}s) ---")
    found = 0
    for r in rows:
        chars = []
        for s, e, t in r["words"]:
            d = (e - s) / len(t)
            chars += [(c, s + k * d, s + (k + 1) * d) for k, c in enumerate(t)]
        txt = "".join(c for c, _, _ in chars)
        seen = set()
        for nlen in range(6, 0, -1):
            for i in range(len(txt) - nlen):
                u = txt[i : i + nlen]
                if re.search(r"[0-9A-Za-z%]", u):
                    continue
                for gap in range(0, 4):
                    j = i + nlen + gap
                    if txt[j : j + nlen] == u and not any(k in seen for k in range(i, j + nlen)):
                        if u + u in legit and gap == 0:
                            continue
                        if nlen == 1 and gap > 0:
                            continue
                        print(f"  {chars[i][1]:7.2f}-{chars[j + nlen - 1][2]:7.2f} 「{txt[i : j + nlen]}」 in: {txt}")
                        seen.update(range(i, j + nlen))
                        found += 1
    if found == 0:
        print("  未发现疑似口吃或相邻重复。")


if __name__ == "__main__":
    main()
