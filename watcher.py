#!/usr/bin/env python3
"""pocket-tts file-drop watcher.

Watches ~/Desktop/pocket-tts/ for .json files containing
{"text": "...", "language": "english|french|german|italian|portuguese|spanish",
 "voice": "(optional)"}.

For each new file: synthesize via pocket-tts, play via afplay, move the JSON to
queue-done/. Errors get moved to queue-errors/ with a sibling .error.txt.

Models are loaded lazily per language and cached in memory between calls — first
call to a language is ~1–3s, subsequent calls reuse the same TTSModel.

Run via the LaunchAgent installed by setup.sh.
"""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

import scipy.io.wavfile
from pocket_tts import TTSModel
from pocket_tts.default_parameters import get_default_voice_for_language

# ---------- paths ----------

ROOT = Path(__file__).resolve().parent
QUEUE = Path.home() / "Desktop" / "pocket-tts"
DONE = ROOT / "queue-done"
ERRORS = ROOT / "queue-errors"
OUTPUT = ROOT / "output"

POLL_INTERVAL = 0.5  # seconds
MAX_PARSE_RETRIES = 3  # before giving up and moving to errors

# user-facing language -> underlying pocket-tts language id
LANGUAGE_MAP: dict[str, str] = {
    "english": "english",
    "french": "french_24l",
    "german": "german_24l",
    "italian": "italian_24l",
    "portuguese": "portuguese_24l",
    "spanish": "spanish_24l",
}

# ---------- model cache ----------

_models: dict[str, TTSModel] = {}


def get_model(language: str) -> TTSModel:
    if language not in _models:
        logger.info("loading TTSModel for %s", language)
        _models[language] = TTSModel.load_model(language=language)
        logger.info("loaded TTSModel for %s", language)
    return _models[language]


# ---------- core ----------


def synthesize(req: dict) -> Path:
    """Run synthesis from a parsed request dict. Returns the WAV path."""
    text = req.get("text")
    if not text or not isinstance(text, str):
        raise ValueError("'text' is required and must be a non-empty string")

    user_lang = (req.get("language") or "english").strip().lower()
    if user_lang not in LANGUAGE_MAP:
        raise ValueError(
            f"unsupported language '{user_lang}'. "
            f"Use one of: {', '.join(LANGUAGE_MAP.keys())}"
        )
    language = LANGUAGE_MAP[user_lang]

    voice_spec = req.get("voice")
    voice_arg = voice_spec or get_default_voice_for_language(language)

    model = get_model(language)
    state = model.get_state_for_audio_prompt(voice_arg)

    # Cloning paths EOS too early; pad them.
    frames_after_eos = 100 if voice_spec else None
    audio = model.generate_audio(state, text, frames_after_eos=frames_after_eos)

    OUTPUT.mkdir(parents=True, exist_ok=True)
    out = OUTPUT / f"{int(time.time())}-{language}.wav"
    scipy.io.wavfile.write(str(out), model.sample_rate, audio.numpy())
    return out


def process_file(path: Path) -> Path:
    """Synthesize and play a single queue file. Returns the WAV path."""
    req = json.loads(path.read_text())
    wav = synthesize(req)
    subprocess.run(["afplay", str(wav)], check=False)
    return wav


# ---------- main loop ----------


def main() -> int:
    QUEUE.mkdir(parents=True, exist_ok=True)
    DONE.mkdir(parents=True, exist_ok=True)
    ERRORS.mkdir(parents=True, exist_ok=True)
    OUTPUT.mkdir(parents=True, exist_ok=True)

    logger.info("watching %s (poll every %.1fs)", QUEUE, POLL_INTERVAL)

    transient_failures: dict[str, int] = {}

    while True:
        for path in sorted(QUEUE.glob("*.json")):
            name = path.name
            try:
                logger.info("processing %s", name)
                wav = process_file(path)
                logger.info("played %s -> %s", name, wav)
                shutil.move(str(path), DONE / name)
                transient_failures.pop(name, None)
            except json.JSONDecodeError as e:
                # File might still be mid-write. Retry up to MAX_PARSE_RETRIES.
                transient_failures[name] = transient_failures.get(name, 0) + 1
                if transient_failures[name] >= MAX_PARSE_RETRIES:
                    logger.error("invalid JSON after %d retries: %s — moving to errors",
                                 MAX_PARSE_RETRIES, name)
                    move_to_errors(path, e)
                    transient_failures.pop(name, None)
                else:
                    logger.warning("transient JSON parse error on %s (try %d/%d): %s",
                                   name, transient_failures[name], MAX_PARSE_RETRIES, e)
            except Exception as e:
                logger.exception("error processing %s", name)
                move_to_errors(path, e)
                transient_failures.pop(name, None)
        time.sleep(POLL_INTERVAL)

    return 0


def move_to_errors(path: Path, exc: Exception) -> None:
    dest = ERRORS / path.name
    err_log = ERRORS / (path.stem + ".error.txt")
    try:
        shutil.move(str(path), dest)
        err_log.write_text(f"{type(exc).__name__}: {exc}\n\n{traceback.format_exc()}")
    except OSError as e:
        logger.error("could not move failed file %s to errors: %s", path, e)


# ---------- entry ----------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s pocket-tts-watcher %(levelname)s %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("pocket-tts-watcher")


if __name__ == "__main__":
    sys.exit(main())
