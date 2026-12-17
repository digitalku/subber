# Test material

Subber is never tested with the user's own media (see CLAUDE.md). This note lists public and synthetic material for development tests. Researched 2026-12-17 (web only, nothing downloaded yet). Licenses were read from the sources' own pages; re-check before redistributing anything.

Downloaded test material goes in `testdata/` (git-ignored). It is not user data, so it may be inspected freely.

## First test set (recommended)

| # | Material | Why | License | Size |
|---|---|---|---|---|
| 1 | **FLEURS ja_jp test**: [google/fleurs](https://huggingface.co/datasets/google/fleurs), `data/ja_jp/audio/test.tar.gz` + `test.tsv` | Clean CER baseline, multiple speakers, 650 utterances | CC-BY-4.0, ungated | 449 MB |
| 2 | **Common Voice 8.0 ja test** (mirror): [japanese-asr/ja_asr.common_voice_8_0](https://huggingface.co/datasets/japanese-asr/ja_asr.common_voice_8_0) | Many voices and microphones, 4,483 short clips | CC0 upstream (mirror card has no license), ungated | 152 MB |
| 3 | **JVNV**: [corpus page](https://sites.google.com/site/shinnosuketakamichi/research-topics/jvnv_corpus), [zip](https://ss-takashi.sakura.ne.jp/corpus/jvnv/jvnv_ver1.zip) | Acted emotional speech (anger, surprise, ...) with laughs/sobs; closest free match to film dialogue; has transcripts | CC BY-SA 4.0 | ~1.7 GB |
| 4 | **LibriVox Japanese audiobooks** (e.g. [Kokoro](https://librivox.org/kokoro-by-soseki-natsume/) 8 h 47 min, Botchan 4 h 26 min, Gon gitsune 16 min) + [Kokoro Speech Dataset](https://github.com/kaiidams/Kokoro-Speech-Dataset) alignments | Long-form tests: VAD chunking, timestamps, progress/ETA, resume. Aozora Bunko text = approximate reference | Public domain | 250 MB per long book |
| 5 | **Humanity and Paper Balloons (1937)** on [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Humanity_%26_Paper_Balloons_(1937).webm) | Real Japanese feature film (old, noisy audio) for an end-to-end smoke test; Commons has an English SRT as a rough JA→EN reference | PD-Japan-film | 230 MB (webm, 82 min) |

More pre-1946 Japanese sound films: [WikiFlix: Films from Japan](https://commons.wikimedia.org/wiki/User:Spinster/WikiFlix/Films_from_Japan). Check each file's license.

## Translation tests

- [japanese-asr/ja2en.s2t_translation](https://huggingface.co/datasets/japanese-asr/ja2en.s2t_translation) (covost2 / fleurs configs, ungated) has Japanese audio + transcript + **English translation**: a reference for JA→EN.
- There is no free JA→ID reference. For the JA→ID model comparison, write our own short neutral dialogue set (casual, polite, rough/profane, honorifics, sentences split over two subtitles) and judge it blind with the user.

## Synthetic files (generated with ffmpeg)

Built from the material above, no extra downloads:
- 5.1 mixes: speech in FC, music in the other channels → tests center-channel extraction.
- Speech with music underneath at several levels → tests VAD, vocal separation, ASR robustness.
- Audio delay (MKV `-itsoffset`), multi-track files (jpn + eng), audio-only containers → the acceptance tests in [subberconverter-spec.md](subberconverter-spec.md).

Background music for mixing: [MUSAN](https://www.openslr.org/17/) (CC-BY-4.0 overall, 11 GB; some tracks may have other CC terms) or [Incompetech](https://incompetech.com/music/royalty-free/faq.html) (CC-BY-4.0, credit required).

## Use with care / not used

| Material | Note |
|---|---|
| JSUT, JVS | Audio is research/personal use only, **no redistribution**. Local use only. JVS has whisper and falsetto subsets if needed. |
| ReazonSpeech test ([mirror](https://huggingface.co/datasets/japanese-asr/ja_asr.reazonspeech_test)) | TV broadcast speech, closest to film audio, but licensed only for "information analysis" (Japanese Copyright Act Art. 30-4). Measuring ASR accuracy arguably qualifies; keep local, don't redistribute. |
| YODAS2 ja ([espnet/yodas2](https://huggingface.co/datasets/espnet/yodas2)) | Long unsegmented YouTube videos with captions, CC-BY; some uploads may be mislabelled, and "manual" captions are not guaranteed human-made. Shards are ~1.2 GB each. |
| Common Voice official (Mozilla Data Collective) | Needs an account and terms acceptance; not needed given the mirror above. |
| Emilia-YODAS, J-CHAT | Gated and/or non-commercial. |
| CSJ, STUDIES | Paid or application only. |
| Blender open movies | No Japanese audio track exists. |

## In use (2026-12-17)
- `testdata/fleurs-ja/`: FLEURS ja_jp test split (CC BY 4.0), 650 clips.
- `testdata/jvnv/`: 160 random clips + transcripts from `litagin/jvnv_corpus_v1_no_nv` (JVNV with the non-verbal parts cut; CC BY-SA 4.0). Emotional acted speech, the closest public proxy to film dialogue so far.
- `testdata/samples/film-ja.mkv`: built by `tools/make_samples.py` (video + English stereo track + Japanese 5.1 track with FLEURS speech in FC).
