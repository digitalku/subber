"""Build synthetic "film" samples from FLEURS clips into testdata/samples/.

film-ja.mkv: test video + track 1 English (stereo tone, default) + track 2 Japanese 5.1
(FLEURS speech in FC, a quiet music-like tone in the other channels).
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from asr_eval import load_clips  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "testdata" / "samples"


def main(n: int = 20, gap: float = 1.2) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    clips = load_clips(n, seed=7)
    silence = np.zeros(int(gap * 16000), dtype=np.float32)
    speech = np.concatenate([silence] + [x for a, _ in clips for x in (a, silence)])
    dur = len(speech) / 16000
    refs = "\n".join(r for _, r in clips)
    (OUT / "film-ja.reference.txt").write_text(refs + "\n", encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "speech.wav"
        sf.write(wav, speech, 16000, subtype="PCM_16")
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"testsrc=duration={dur:.2f}:rate=24:size=640x360",
            "-i", str(wav),
            "-f", "lavfi", "-i", f"sine=frequency=220:duration={dur:.2f}",
            "-f", "lavfi", "-i", f"sine=frequency=330:duration={dur:.2f}",
            "-filter_complex",
            "[1]aresample=48000[sp];[2]aresample=48000,volume=0.15[mu];"
            "[mu]asplit=5[m1][m2][m3][m4][m5];"
            "[m1][m2][sp][m3][m4][m5]join=inputs=6:channel_layout=5.1(side):map=0.0-FL|1.0-FR|2.0-FC|3.0-LFE|4.0-SL|5.0-SR[ja];"
            "[3]aresample=48000,volume=0.3,aformat=channel_layouts=stereo[en]",
            "-map", "0", "-map", "[en]", "-map", "[ja]",
            "-c:v", "libx264", "-preset", "veryfast", "-c:a:0", "aac", "-c:a:1", "ac3",
            "-metadata:s:a:0", "language=eng", "-metadata:s:a:0", "title=English",
            "-metadata:s:a:1", "language=jpn", "-metadata:s:a:1", "title=Japanese 5.1",
            "-disposition:a:0", "default", "-disposition:a:1", "0",
            str(OUT / "film-ja.mkv"),
        ]
        subprocess.run(cmd, check=True)
    print(f"{OUT / 'film-ja.mkv'}: {dur / 60:.1f} min, {n} FLEURS clips")


if __name__ == "__main__":
    main()
