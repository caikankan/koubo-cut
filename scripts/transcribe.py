"""Word-timestamped local transcription with vad_filter=False to preserve pauses."""
import argparse, json, os
from faster_whisper import WhisperModel


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True, help="16kHz mono wav path")
    ap.add_argument("--out", required=True, help="output transcript json path")
    ap.add_argument("--model", default="small", help="faster-whisper model name")
    ap.add_argument("--lang", default="zh")
    ap.add_argument(
        "--prompt",
        default="嗯，呃，那个，就是说，然后呢，这个这个，我我我觉得。",
    )
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args()

    if args.offline:
        os.environ["HF_HUB_OFFLINE"] = "1"

    model = WhisperModel(args.model, device="cpu", compute_type="int8")
    segs, _ = model.transcribe(
        args.audio,
        language=args.lang,
        word_timestamps=True,
        vad_filter=False,
        condition_on_previous_text=False,
        initial_prompt=args.prompt,
    )
    out = []
    for i, s in enumerate(segs):
        words = [
            {"s": round(w.start, 3), "e": round(w.end, 3), "w": w.word, "p": round(w.probability, 2)}
            for w in (s.words or [])
        ]
        out.append({"id": i, "s": round(s.start, 3), "e": round(s.end, 3), "text": s.text.strip(), "words": words})
        print(f"[{s.start:7.2f}-{s.end:7.2f}] {s.text.strip()}", flush=True)

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
