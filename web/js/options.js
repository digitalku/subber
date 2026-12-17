// Static choices for the New job dialog. Model lists and their languages come from /api/options.

export const CHANNEL_MODES = [
  { id: "center", label: "Center", hint: "Dialogue channel of a 5.1 mix, without most music and effects." },
  { id: "downmix", label: "Downmix", hint: "All channels mixed to mono." },
  { id: "left", label: "Left", hint: "Left channel only." },
  { id: "right", label: "Right", hint: "Right channel only." },
];

export const DEFAULT_JOB = {
  asr_model: "whisper-large-v3",
  source_language: "auto",
  vocal_separation: false,
};

export const DEFAULT_TRANSLATION = {
  target_language: "id",
  mt_model: "gemma-4-31b",
  honorifics: "localize",
  profanity: "keep",
  condense: false,
  style_note: "",
};

export const HONORIFICS = [
  { id: "localize", label: "Localize", hint: "Tanaka-san becomes Pak Tanaka (or just Tanaka)." },
  { id: "keep", label: "Keep (fansub)", hint: "Tanaka-san stays Tanaka-san." },
];

export const PROFANITY = [
  { id: "keep", label: "Keep", hint: "Rude speech stays rude, with natural swear words." },
  { id: "soften", label: "Soften", hint: "Strong swearing becomes milder words." },
];

export const MEDIA_ACCEPT =
  "video/*,audio/*,.mkv,.mka,.mp4,.m4a,.mov,.webm,.ts,.m2ts,.avi,.mp3,.wav,.flac,.ogg,.opus,.aac,.srt,.vtt,.ass,.ssa";
