# SubberConverter specification

SubberConverter is a small, separate tool that extracts the audio from a video file and writes a file ready to upload to **Subber** (a local web app that makes Japanese subtitles from audio and can translate them). The point: the video stays on the user's machine, and only a small audio file is uploaded to Subber.

This document is self-contained: it is the contract between SubberConverter and Subber. Subber must accept exactly what this spec produces. Written 2026-12-17. The rules and commands below are implemented in Subber (`app/media.py`) and pass the acceptance tests at the end with ffmpeg 8.0.1 (`tests/test_media.py`). SubberConverter must pass the same tests before it is considered done.

## Change policy

This spec is expected to change once the acceptance tests are run.

- **Implementation details may change freely** when tests show they are wrong: exact ffmpeg filters and flags, whether `adelay` padding is needed, tolerances, validation checks. Fix them here.
- **The contract should stay stable**: output file name, audio format, and `SUBBER_*` tag names and meanings. If one of these must change, increase `SUBBER_FORMAT` (1 → 2) and note it in the changelog, because Subber has to be updated to match.
- This file (`subber/docs/subberconverter-spec.md`) is the single source of truth. Edit it in place; don't keep a diverging copy in the converter's project.

### Changelog
- 2026-12-17: first draft (`SUBBER_FORMAT=1`), commands not yet tested.
- 2026-12-17: verified against ffmpeg 8.0.1 via Subber's implementation; `adelay` confirmed required; test 3 expectation corrected for AAC priming (~477 ms); MPEG-TS added to test 3; empty `SUBBER_TRACK_TITLE` is omitted. Contract unchanged (`SUBBER_FORMAT=1`).

## Scope

In scope:
- Read a video (or audio-only container like MKA/M4A), list its audio tracks, pick one, extract it to the Subber upload format, write metadata tags, validate the result.
- Batch mode: several files in one run.

Out of scope:
- No AI, no GPU needed. Audio decoding by ffmpeg runs on the CPU; that is expected.
- No video re-encoding, no subtitle work.
- Uploading to Subber is not required in v1. A later version may upload through Subber's API (endpoint not defined yet).

Requirements: ffmpeg + ffprobe (6.x or newer recommended). Platform and UI form (desktop GUI, local web page, CLI) are left to the implementing session.

## Output file

### Name

```
<video basename>.subber.flac
```

Example: `My Film (2024).mkv` → `My Film (2024).subber.flac`. If the user exports more than one track from the same video, append the language and stream index: `My Film (2024).jpn-2.subber.flac`. The output goes next to the source by default; the user can choose another folder. Never overwrite without asking.

### Format

Two modes. **Standard** is the default.

| Property      | Standard (default)  | Source quality (for vocal separation in Subber) |
|---------------|---------------------|-------------------------------------------------|
| Container/codec | FLAC              | FLAC                                            |
| Sample format | signed 16-bit       | signed 16-bit                                   |
| Sample rate   | 16000 Hz            | same as the source track (usually 48000)        |
| Channels      | 1 (mono)            | `center` mode: 1 (FC only); `downmix` mode: 2 (stereo), or 1 if the source is mono |

Why FLAC: lossless (no extra quality loss on top of the already-lossy source), about half the size of WAV (16 kHz mono WAV is ~115 MB/hour), and it carries metadata tags inside the file.

Never upsample. Never encode to a lossy format.

## Track selection

List every audio stream with: absolute stream index, language tag, title, codec, channels, channel layout, default flag.

```bash
ffprobe -v error -of json \
  -show_entries format=filename,duration,start_time \
  -show_entries stream=index,codec_type,codec_name,start_time,sample_rate,channels,channel_layout:stream_disposition=default:stream_tags=language,title \
  INPUT
```

Automatic pick, in order (the user can always override):
1. The first audio stream whose language tag is `jpn` or `ja`, skipping streams whose title contains "commentary" (case-insensitive).
2. Otherwise, the audio stream with the `default` disposition.
3. Otherwise, the first audio stream.

If there are several Japanese candidates, show the list and let the user choose.

## Channel mode

Films are often 5.1/7.1. Dialogue sits mostly in the **center channel (FC)**, music and effects in the others, so taking only FC gives cleaner speech for speech recognition.

| Mode      | Filter (standard mode)                              | Default when |
|-----------|-----------------------------------------------------|--------------|
| `center`  | `pan=mono\|c0=FC`                                   | layout contains FC (5.1, 5.1(side), 6.1, 7.1, 3.0, 4.0, ...) |
| `downmix` | `aformat=channel_layouts=mono`                      | mono and stereo sources (no FC) |
| `left`    | `pan=mono\|c0=FL`                                   | manual only (e.g. two speakers on separate channels) |
| `right`   | `pan=mono\|c0=FR`                                   | manual only |

The user can override the mode (some mixes also put dialogue in other channels, so `downmix` must be selectable for surround sources).

In source-quality mode: `center` is the same `pan=mono|c0=FC`; `downmix` uses `aformat=channel_layouts=stereo` (keep mono if the source is mono).

## Timeline alignment (important)

The output audio must line up with the video's timeline, otherwise every subtitle made from it will be shifted when played with the video.

- Timeline origin = the container start, `format.start_time` from ffprobe. Players show this point as 00:00:00.
- Offset of the chosen track: `offset = stream.start_time - format.start_time` (treat `N/A` as 0; clamp a negative result to 0 and log a warning).
- MKV files with an audio delay, and MP4 edit lists, produce non-zero offsets.
- The first sample of the output file must correspond to the container start. If `offset > 0`, pad that much silence at the beginning: `adelay=delays=<N>S:all=1`, where `N = round(offset × output_sample_rate)` (the `S` suffix means samples, so the padding is sample-exact).

Verified with ffmpeg 8.0.1 (2026-12-17): ffmpeg does **not** keep the gap on its own (without `adelay` the output starts with the sound and is ~0.5 s short), so `adelay` is required. With it, the first sound lands at 0.500 s in both MKV and MPEG-TS (TS has a non-zero `format.start_time`, e.g. 1.48 s). Acceptance test 3 still guards against a future ffmpeg version that keeps the gap itself (that would double the delay).

Notes from testing:
- With AAC sources, `stream.start_time` already excludes the encoder priming (e.g. 0.477 s instead of 0.5 s for 1024 priming samples at 44.1 kHz). The decoder drops the priming samples, so padding by `stream.start_time - format.start_time` puts the first real sample exactly where the player plays it. `SUBBER_OFFSET_MS` is therefore ~477, not 500, in test 3.
- Don't use `aresample=async=1:first_pts=0` instead of `adelay`: it worked for MKV/MP4 but added no padding for MPEG-TS.

## Reference command

Standard mode, `center` channel mode, offset of N samples at 16 kHz:

```bash
ffmpeg -hide_banner -nostdin -i INPUT \
  -map 0:<stream_index> -vn -sn -dn -map_metadata -1 \
  -af "pan=mono|c0=FC,aresample=16000,adelay=delays=<N>S:all=1" \
  -ar 16000 -ac 1 -sample_fmt s16 -c:a flac \
  -metadata SUBBER_FORMAT=1 \
  -metadata SUBBER_MODE=standard \
  -metadata SUBBER_SOURCE_FILENAME="My Film (2024).mkv" \
  ... (other tags, see below) \
  "My Film (2024).subber.flac"
```

- `-map 0:<stream_index>` uses the absolute stream index from ffprobe.
- `-map_metadata -1` drops the source's tags; only the tags below are written.
- Leave out the `adelay` step when N is 0.
- For `downmix`: replace `pan=mono|c0=FC` with `aformat=channel_layouts=mono`.
- For source-quality mode: drop `aresample=16000`, `-ar 16000` and `-ac 1`, and compute N at the source sample rate.

## Metadata tags

Written as FLAC Vorbis comments with `-metadata KEY=value`. Subber reads them with ffprobe (`format.tags`); readers must treat key names case-insensitively.

| Tag                         | Example                    | Meaning |
|-----------------------------|----------------------------|---------|
| `SUBBER_FORMAT`             | `1`                        | Version of this spec |
| `SUBBER_MODE`               | `standard` / `source`      | Output mode |
| `SUBBER_SOURCE_FILENAME`    | `My Film (2024).mkv`       | Original file name (Subber names subtitles after it, e.g. `My Film (2024).ja.srt`) |
| `SUBBER_SOURCE_DURATION`    | `7214.533`                 | `format.duration` of the source, seconds |
| `SUBBER_TRACK_INDEX`        | `2`                        | Absolute stream index of the chosen track |
| `SUBBER_TRACK_LANGUAGE`     | `jpn`                      | Language tag of the track (`und` if missing) |
| `SUBBER_TRACK_TITLE`        | `Japanese 5.1`             | Track title. ffmpeg drops empty tags, so it is absent when the track has no title; readers treat absent as empty |
| `SUBBER_TRACK_CODEC`        | `eac3`                     | Source codec |
| `SUBBER_TRACK_LAYOUT`       | `5.1(side)`                | Source channel layout |
| `SUBBER_CHANNEL_MODE`       | `center`                   | `center` / `downmix` / `left` / `right` |
| `SUBBER_OFFSET_MS`          | `120.000`                  | Silence padded at the start, milliseconds (0 if none) |
| `SUBBER_CONVERTER`          | `subberconverter 1.0.0`    | Tool name and version |
| `SUBBER_CREATED`            | `2026-12-17T14:03:00+07:00`| Creation time, ISO 8601 |

## Validation after conversion

Run ffprobe on the output and check:
- `codec_name=flac`, the expected `sample_rate` and `channels`, sample format s16 (`sample_fmt=s16`, or `bits_per_raw_sample=16`).
- All `SUBBER_*` tags are present.
- Output duration ≈ source duration: within 2 s of `SUBBER_SOURCE_DURATION`. Show a warning (not an error) otherwise, because an audio track can legitimately be shorter than the video.

Report the output path, size, and duration to the user.

## How Subber treats these files

- A file with `SUBBER_FORMAT` tags is a converter file: Subber uses `SUBBER_SOURCE_FILENAME` for naming, shows the track info, and skips extraction. A standard-mode file goes straight to VAD/ASR (FLAC decoding only, no resampling). A source-mode file is used for vocal separation, then resampled to 16 kHz mono.
- A file without the tags is treated as ordinary audio, with offset 0.
- Using SubberConverter is optional. Subber can also take the video directly and does the same extraction itself, following the same rules (track pick, channel mode, offset).

## Acceptance tests

Test media can be generated with ffmpeg (no real content needed):

1. **Stereo MP4 (AAC)**: `ffmpeg -f lavfi -i testsrc=duration=20:rate=25 -f lavfi -i "sine=frequency=440:duration=20" -ac 2 -c:v libx264 -c:a aac t1.mp4`. Expect: `downmix` mode, standard output passes validation, duration ≈ 20 s.
2. **5.1 MKV with two tracks**: one English and one Japanese track, both 6 channels (e.g. `-f lavfi -i "sine=f=440:d=20"` upmixed with `aformat=channel_layouts=5.1`, plus `-metadata:s:a:0 language=eng -metadata:s:a:1 language=jpn`). Expect: the `jpn` track is picked automatically, `center` mode by default.
3. **Audio delay**: `ffmpeg -f lavfi -i testsrc=duration=10:rate=25 -itsoffset 0.5 -f lavfi -i "sine=frequency=1000:duration=9.5" -c:v libx264 -c:a aac t3.mkv`. Expect: `SUBBER_OFFSET_MS` between 450 and 510 (~477 with AAC priming, see Timeline alignment), and the output starts with ~0.5 s of silence. Check with `ffmpeg -i out.subber.flac -af silencedetect=noise=-50dB:d=0.1 -f null -`: the first `silence_end` should be 0.5 s ± 0.03 s (AAC priming can shift it slightly).
   - 2b. **Center really is FC**: a 5.1 track with the tone in every channel except FC (`pan=5.1(side)|FL=c0|FR=c0|SL=c0|SR=c0`). `center` output must be silent (`volumedetect` max below -60 dB), `downmix` output must not.
   - 2c. **Commentary skipped**: a Japanese track titled "Director commentary" before the real Japanese track. The second one is picked.
   - 3b. **MPEG-TS**: test 3's file remuxed with `-c copy t3.ts` (non-zero container start). Same expectations.
4. **Audio-only container** (e.g. `.mka`, `.m4a`): works the same, offset relative to the container start.
5. **No audio track**: clear error message, no output file.
6. **Existing output file**: asks before overwriting.
