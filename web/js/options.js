// Job options shown in the New job dialog. Model lists will come from the backend
// once the adapters exist; until then these mirror docs/design.md.

export const ASR_MODELS = [
  { id: "kotoba-whisper-v2", label: "kotoba-whisper v2.0 · general Japanese" },
  { id: "qwen3-asr-1.7b", label: "Qwen3-ASR 1.7B + ForcedAligner · precise timing" },
  { id: "whisper-large-v3", label: "whisper-large-v3" },
  { id: "anime-whisper", label: "anime-whisper · anime / game dialogue" },
];

export const MT_MODELS = [
  { id: "gemma-4-31b", label: "Gemma 4 31B (Q4)" },
  { id: "gemma-4-26b-moe", label: "Gemma 4 26B MoE (Q4)" },
  { id: "hy-mt2-30b-a3b", label: "Hy-MT2 30B-A3B" },
];

export const TARGET_LANGUAGES = [
  { id: "id", label: "Indonesian" },
  { id: "en", label: "English" },
];

export const CHANNEL_MODES = [
  { id: "center", label: "Center", hint: "Dialogue channel of a 5.1 mix, without most music and effects." },
  { id: "downmix", label: "Downmix", hint: "All channels mixed to mono." },
  { id: "left", label: "Left", hint: "Left channel only." },
  { id: "right", label: "Right", hint: "Right channel only." },
];

export const DEFAULT_JOB = {
  asrModel: "kotoba-whisper-v2",
  vocalSeparation: false,
  channelMode: "center",
  translate: true,
  targetLanguage: "id",
  mtModel: "gemma-4-31b",
  honorifics: "localize",
  profanity: "keep",
  condense: false,
  styleNote: "",
};

export const MEDIA_ACCEPT =
  "video/*,audio/*,.mkv,.mka,.mp4,.m4a,.mov,.webm,.ts,.m2ts,.avi,.mp3,.wav,.flac,.ogg,.opus,.aac";
