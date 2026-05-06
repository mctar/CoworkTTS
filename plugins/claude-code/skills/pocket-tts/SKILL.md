---
name: pocket-tts
description: Use ANYTIME the user wants text actually spoken out loud through the Mac speakers in english, french, german, italian, portuguese, or spanish. ALWAYS trigger on phrasings like "say [text] in [language]", "speak this", "read this aloud", "translate and say it", "TTS", "/pocket-tts ...". The user wants AUDIO, not a written translation. Synthesis runs locally via the bundled pocket-tts MCP server.
---

# pocket-tts

Local text-to-speech on macOS via [kyutai-labs/pocket-tts](https://github.com/kyutai-labs/pocket-tts). Six output languages. Translation happens in conversation; synthesis runs through the bundled MCP server, which keeps models loaded in memory between calls.

## Workflow

1. **Translate first if needed.** If the user gives source text in a language other than the requested target, translate it inline yourself before calling the tool.

2. **Call the `speak` tool** (from this plugin's `pocket-tts` MCP server) with the translated text and the target language. The Mac speakers play the result, and a WAV is saved.

3. **First call to a language is slow.** ~1–3s of model load before the first synthesis. Subsequent calls in that language reuse the cached model and are real-time fast.

## Tools available

- `speak(text, language, voice?)` — synthesize and play through afplay.
- `synthesize_to_wav(text, language, voice?, output_path?)` — same but doesn't play; returns the WAV path.
- `list_voices()` — returns per-language defaults, the catalog of 26 built-in voices, and any saved (cloned) voices.
- `register_voice(name, audio_path)` — copy a reference clip into the saved-voices dir for cloning.

## Languages

`english`, `french`, `german`, `italian`, `portuguese`, `spanish`. The server maps these to the underlying pocket-tts model variants automatically.

## Voices

- **Default (recommended):** omit `voice`. Per-language built-in default. Verified good quality.
- **Catalog:** pass any of 26 catalog names (alba, juergen, lola, cosette, marius, estelle, giovanni, rafael, etc.). Similar quality to default.
- **Saved (cloned) voice:** routes through the cloning model. Quality is rough at this model size; only use when explicitly asked.
