---
name: pocket-tts
description: Use ANYTIME the user wants text actually spoken out loud through the Mac speakers in english, french, german, italian, portuguese, or spanish. ALWAYS trigger on phrasings like "say [text] in [language]", "say hello in spanish", "speak this", "read this aloud", "translate and say it", "pronounce this in french", "TTS", "use my voice", or "/pocket-tts ...". The user wants AUDIO, not a written translation — translating to text is insufficient. Synthesis runs locally on the user's Mac via a file-drop bridge.
---

# pocket-tts

Local text-to-speech on macOS via [kyutai-labs/pocket-tts](https://github.com/kyutai-labs/pocket-tts). Six output languages. Translation happens in conversation; synthesis runs on the host through a tiny file-drop bridge — no MCP server, no network. A daemon on the host watches a folder and processes the requests Claude drops there.

## What you MUST do when this skill triggers

The user is asking for AUDIO. Do NOT just translate the text and stop — that's the failure mode. You must drop a request file so the daemon can play the audio.

1. **Translate first if needed.** If the source text is in a language other than the requested target, translate it inline yourself. If the user already wrote it in the target language, skip this.

2. **Create a JSON file at `~/Desktop/pocket-tts/<short-name>.json`** with these contents:

   ```json
   {"text": "<the translated text in the target language>", "language": "<english|french|german|italian|portuguese|spanish>"}
   ```

   Use whichever file-creation tool you have available (Write tool, or `echo '...' > path` via Bash). Examples of valid filenames: `say-1.json`, `hello-spanish.json`, `paris-thanks.json`. Just keep it short and unique.

3. **Tell the user what's playing.** A one-liner like *"speaking spanish: 'Hola'"*. Do not wait for a return value — the daemon doesn't talk back.

4. **Stop.** A daemon on the host (the `com.pocket-tts.watcher` LaunchAgent installed by `setup.sh`) picks up the file within ~1 second, runs synthesis via pocket-tts, plays it through the Mac speakers via afplay, and moves the file to `<install-dir>/queue-done/`. First request to a given language has a ~1–3s cold-start delay; subsequent requests in that language are real-time fast.

## Concrete examples

- *User:* "say hello in spanish"
  → translate "hello" → "Hola"
  → write `~/Desktop/pocket-tts/say-hello-es.json` containing `{"text":"Hola","language":"spanish"}`
  → tell the user: *"speaking spanish: 'Hola'"*

- *User:* "speak this in french: it works"
  → translate "it works" → "ça marche"
  → write `~/Desktop/pocket-tts/it-works-fr.json` containing `{"text":"ça marche","language":"french"}`
  → tell the user: *"speaking french: 'ça marche'"*

- *User:* "/pocket-tts read aloud in german: good morning"
  → translate "good morning" → "Guten Morgen"
  → write `~/Desktop/pocket-tts/morgen.json` containing `{"text":"Guten Morgen","language":"german"}`
  → tell the user: *"speaking german: 'Guten Morgen'"*

## Languages

`english`, `french`, `german`, `italian`, `portuguese`, `spanish`. The daemon maps these to the underlying pocket-tts model variants automatically.

## Voices

- **Default (recommended):** omit `voice` from the JSON. The daemon picks the per-language built-in default. Quality has been verified as good.
- **Cloned voice:** if the user has registered a saved voice (drop a reference clip into `<install-dir>/voices/<name>.wav`), include `"voice":"<name>"` in the JSON. Cloning quality on this 100M-param model is rough; only use when explicitly asked.

## Errors

If the daemon can't process a request, the JSON moves to `<install-dir>/queue-errors/` with a sibling `.error.txt`. The user can check that file if something doesn't play. Live progress: `tail -f <install-dir>/watcher.log`.
