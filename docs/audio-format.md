# Audio input format

This note defines the standard audio format that Subber's ASR pipeline works on, which inputs can skip conversion, and how to produce the format from video.

## Standard format

| Property    | Value                       | ffprobe field        |
|-------------|-----------------------------|----------------------|
| Container   | WAV (RIFF)                  | `format_name=wav`    |
| Codec       | PCM signed 16-bit little-endian | `codec_name=pcm_s16le` |
| Sample rate | 16000 Hz                    | `sample_rate=16000`  |
| Channels    | 1 (mono)                    | `channels=1`         |

Size: 32 KB per second, about 115 MB per hour of audio.

**FLAC, 16-bit, 16 kHz, mono** is accepted as an equivalent: it is lossless, about half the size, and only needs decoding (no resampling). This is the format SubberConverter produces; see [subberconverter-spec.md](subberconverter-spec.md) for the upload format, its metadata tags, and track/channel rules.

Whisper-family models (Whisper, kotoba-whisper, anime-whisper) work at 16 kHz mono internally, so this format is what the model sees anyway.

## Rule: when conversion is skipped

A file skips conversion **only if all four properties above match exactly**. Everything else goes through ffmpeg.

| Input                                    | Converted? | Why |
|------------------------------------------|------------|-----|
| WAV, `pcm_s16le`, 16 kHz, mono           | No         | Already the standard format |
| WAV, `pcm_s24le` / `pcm_s32le` / `pcm_f32le`, 16 kHz, mono | Yes | Readable, but normalized to one format to keep the pipeline simple |
| WAV, 44.1 / 48 kHz and/or stereo         | Yes        | Resample and downmix |
| WAV with ADPCM, μ-law, A-law, etc.       | Yes        | Compressed codecs inside WAV that some libraries can't read |
| FLAC, 16-bit, 16 kHz, mono (e.g. `*.subber.flac`) | No | Lossless equivalent; decoded directly |
| MP3, AAC/M4A, Opus, OGG, other FLAC      | Yes        | Must be decoded and/or resampled anyway |
| Video (MKV, MP4, WebM, ...)              | Yes        | Audio is extracted straight to the standard format (see below) |

Conversion is cheap (a few seconds for an hour of audio), so the rule is deliberately strict.

### Check with ffprobe

```bash
ffprobe -v error -select_streams a:0 \
  -show_entries stream=codec_name,sample_rate,channels \
  -show_entries format=format_name \
  -of default=noprint_wrappers=1 input.wav
```

Expected output for a file that can skip conversion:

```
codec_name=pcm_s16le
sample_rate=16000
channels=1
format_name=wav
```

## Converting

### Any audio file → standard format

```bash
ffmpeg -i input.mp3 -vn -ac 1 -ar 16000 -c:a pcm_s16le output.wav
```

### Video → standard format (one step)

Extract directly from the video. Do **not** go through an intermediate lossy file (e.g. video → MP3 → WAV), because the audio in the video is usually already lossy (AAC/Opus) and every lossy re-encode loses quality.

```bash
# first audio track
ffmpeg -i video.mkv -map 0:a:0 -vn -ac 1 -ar 16000 -c:a pcm_s16le audio.wav

# the Japanese track, chosen by language tag
ffmpeg -i video.mkv -map 0:a:m:language:jpn -vn -ac 1 -ar 16000 -c:a pcm_s16le audio.wav
```

Extracting this way keeps the audio on the same timeline as the video, so subtitle timestamps line up with it.

### Videos with several audio tracks

MKV files often carry more than one track (e.g. Japanese + English dub), and the first track is not always the Japanese one. List the tracks first:

```bash
ffprobe -v error -select_streams a \
  -show_entries stream=index,codec_name,channels:stream_tags=language,title \
  -of compact video.mkv
```

In the UI, Subber shows a track picker (with language tags) when a video has more than one audio track.

### Timeline alignment (audio delay)

In many videos, especially MKV, the audio track starts slightly after the container start (an audio delay), or MP4 edit lists shift it. If the audio is extracted as-is, that gap can be lost and **every subtitle will be early by the delay** when played with the video.

Rule: the first sample of the extracted audio must sit at the container start (`format.start_time`). Compute `offset = stream.start_time - format.start_time` and, if it is positive, pad that much silence at the start (`adelay=delays=<N>S:all=1`, N in samples). The exact procedure and a test for it are in [subberconverter-spec.md](subberconverter-spec.md#timeline-alignment-important). Subber's own extraction follows the same rule.

## Surround sources (5.1 / 7.1), common in films

In film mixes the dialogue sits mostly in the **center channel (FC)**, while music and effects are spread across the other channels. A plain downmix (`-ac 1`) mixes all of that back into the dialogue. Taking only the center channel usually gives cleaner speech for ASR.

Check the layout:

```bash
ffprobe -v error -select_streams a \
  -show_entries stream=index,channels,channel_layout:stream_tags=language \
  -of compact film.mkv
```

If `channel_layout` is `5.1`, `5.1(side)`, `7.1` etc., extract the center channel only:

```bash
ffmpeg -i film.mkv -map 0:a:m:language:jpn -vn \
  -af "pan=mono|c0=FC" -ar 16000 -c:a pcm_s16le audio.wav
```

Stereo and mono sources have no center channel. Use the normal `-ac 1` downmix for those. Some mixes put dialogue partly in other channels too, so the UI should let the user switch between "center only" and "full downmix".

## Vocal separation path (optional)

When the audio has a lot of background music or sound effects (anime, games), separating the vocals first (Demucs / UVR-style models) improves ASR. Those models work best at the source quality (44.1/48 kHz stereo), so the order changes:

```
video → extract audio at source quality → vocal separation → standard format (16 kHz mono) → ASR
```

Extract at source quality without a lossy step:

```bash
ffmpeg -i video.mkv -map 0:a:0 -vn -c:a pcm_s16le -ar 48000 -ac 2 source.wav
# (keep the source sample rate; 48000 is typical for video)
```

## Notes

- **Never upsample.** 8 kHz audio converted to 16 kHz does not gain any detail.
- **Stereo with different content per channel** (e.g. two speakers on separate channels): downmixing to mono overlaps them. This is rare; handle it case by case (e.g. `-af "pan=mono|c0=c0"` to keep only the left channel).
- ffmpeg/ffprobe are **not installed system-wide yet** (checked 2026-12-17). Options: `sudo apt install ffmpeg` (user runs it), or a portable static build in `subber/bin/`, like `uv` in `comfylinux/bin/`.
