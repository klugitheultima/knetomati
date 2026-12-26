"""Hilfsskript für Knet-O-MatI: Qwen3-TTS VoiceDesign (Apache-2.0) in seiner eigenen Python-Umgebung ausführen.

Wird nie in die App importiert, sondern als eigener Prozess gestartet:
    <qwentts>/.venv/bin/python qwen_sprechen.py <auftrag.json>
auftrag.json = {"modell": <Ordner>, "seed": <int|null>, "auftraege": [{"text", "instruct", "sprache", "ziel"}]}
Schreibt je Auftrag eine WAV-Datei (24 kHz). Fortschritt als Zeilen „SCHRITT i/n“ auf stdout."""
import json
import sys
import time


def main(pfad: str) -> int:
    with open(pfad, encoding="utf-8") as f:
        job = json.load(f)
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    t0 = time.time()
    modell = Qwen3TTSModel.from_pretrained(job["modell"], device_map="cuda:0", dtype=torch.bfloat16,
                                           attn_implementation="sdpa")
    print(f"GELADEN {time.time() - t0:.1f} s", flush=True)
    auftraege = job.get("auftraege") or []
    for i, a in enumerate(auftraege, 1):
        if job.get("seed") is not None:
            torch.manual_seed(int(job["seed"]))
        wavs, sr = modell.generate_voice_design(text=a["text"], language=a.get("sprache") or "German",
                                                instruct=a.get("instruct") or "")
        sf.write(a["ziel"], wavs[0], sr)
        print(f"SCHRITT {i}/{len(auftraege)} {len(wavs[0]) / sr:.1f} s", flush=True)
    print(f"FERTIG {time.time() - t0:.1f} s, VRAM-Spitze {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
