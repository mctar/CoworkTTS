#!/usr/bin/env python3
"""pocket-tts MCP server.

Long-running stdio MCP server that exposes Kyutai pocket-tts as native tools to
any MCP client (Claude Cowork, Claude Desktop, Claude Code, ...). Models are
loaded lazily per language and cached in memory between calls — first call to a
language is slow (model load), subsequent calls are real-time fast.

Run via an MCP client's mcpServers config (default install dir is ~/.pocket-tts):

    "pocket-tts": {
      "command": "<install-dir>/.venv/bin/python",
      "args": ["<install-dir>/mcp_server.py"]
    }

Or invoke directly with --http to expose as a streamable-http server on
127.0.0.1:7878.
"""
from __future__ import annotations

import datetime as dt
import logging
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Literal, Optional

import scipy.io.wavfile  # transitive dep of pocket-tts
from mcp.server.fastmcp import FastMCP
from pocket_tts import TTSModel
from pocket_tts.default_parameters import get_default_voice_for_language

# ---------- paths and constants ----------

ROOT = Path(__file__).resolve().parent
VOICES_DIR = ROOT / "voices"
OUTPUT_DIR = ROOT / "output"
VOICES_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

UserLanguage = Literal["english", "french", "german", "italian", "portuguese", "spanish"]

# user-facing name -> underlying pocket-tts language id
LANGUAGE_MAP: dict[str, str] = {
    "english": "english",
    "french": "french_24l",
    "german": "german_24l",
    "italian": "italian_24l",
    "portuguese": "portuguese_24l",
    "spanish": "spanish_24l",
}

CATALOG_VOICES: tuple[str, ...] = (
    "cosette", "marius", "javert", "alba", "jean", "anna", "vera", "fantine",
    "charles", "paul", "eponine", "azelma", "george", "mary", "jane", "michael",
    "eve", "bill_boerst", "peter_yearsley", "stuart_bell", "caro_davy",
    "giovanni", "lola", "juergen", "rafael", "estelle",
)
CATALOG_SET = frozenset(CATALOG_VOICES)
VOICE_EXTENSIONS = (".safetensors", ".wav", ".mp3", ".ogg", ".flac")

# Per-language model + lock caches. First call to a language loads (~1–3s),
# subsequent calls reuse the same TTSModel instance.
_models: dict[str, TTSModel] = {}
_model_locks: dict[str, threading.Lock] = {}
_meta_lock = threading.Lock()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s pocket-tts-mcp %(levelname)s %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("pocket-tts-mcp")

mcp = FastMCP("pocket-tts")

# ---------- helpers ----------


def _resolve_language(name: str) -> str:
    key = name.strip().lower()
    if key in LANGUAGE_MAP:
        return LANGUAGE_MAP[key]
    if key in LANGUAGE_MAP.values():
        return key
    raise ValueError(
        f"unsupported language '{name}'. Use one of: "
        + ", ".join(LANGUAGE_MAP.keys())
    )


def _resolve_voice(spec: Optional[str]) -> tuple[Optional[str], bool]:
    """Return (voice_arg_for_pocket_tts, is_cloning_from_arbitrary_audio).

    None => caller wants the per-language default (best quality).
    Catalog name => returns the bare name (still good quality, picks a different speaker).
    Saved name => returns the path to the saved file under voices/ (cloning, rougher quality).
    Absolute path => returns it as-is (cloning, rougher quality).
    """
    if not spec:
        return None, False
    spec = spec.strip()
    p = Path(spec).expanduser()
    if p.is_absolute() or "/" in spec:
        if not p.exists():
            raise FileNotFoundError(f"voice file not found: {p}")
        return str(p), True
    if spec in CATALOG_SET:
        return spec, False
    for ext in VOICE_EXTENSIONS:
        cand = VOICES_DIR / f"{spec}{ext}"
        if cand.exists():
            return str(cand), True
    saved = sorted({p.stem for p in VOICES_DIR.iterdir() if p.is_file()})
    raise ValueError(
        f"voice '{spec}' not found. Saved voices: {saved or '(none)'}. "
        f"Catalog: {list(CATALOG_VOICES)}."
    )


def _get_model(language: str) -> TTSModel:
    with _meta_lock:
        lock = _model_locks.setdefault(language, threading.Lock())
    with lock:
        model = _models.get(language)
        if model is None:
            logger.info("loading TTSModel for %s", language)
            model = TTSModel.load_model(language=language)
            _models[language] = model
            logger.info("loaded TTSModel for %s", language)
        return model


def _synthesize(
    text: str,
    language: str,
    voice_arg: Optional[str],
    is_cloning: bool,
) -> tuple[Path, float, str]:
    """Run synthesis. Returns (wav_path, duration_seconds, effective_voice_label)."""
    model = _get_model(language)
    if voice_arg is None:
        voice_arg = get_default_voice_for_language(language)
        effective_label = f"{voice_arg} (default)"
    elif is_cloning:
        effective_label = f"{Path(voice_arg).stem} (cloned)"
    else:
        effective_label = f"{voice_arg} (catalog)"

    state = model.get_state_for_audio_prompt(voice_arg)
    # Cloning paths EOS too early; pad them.
    frames_after_eos = 100 if is_cloning else None
    audio = model.generate_audio(state, text, frames_after_eos=frames_after_eos)

    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = OUTPUT_DIR / f"{ts}-{language}.wav"
    scipy.io.wavfile.write(str(out), model.sample_rate, audio.numpy())
    duration = float(len(audio)) / float(model.sample_rate)
    return out, duration, effective_label


# ---------- MCP tools ----------


@mcp.tool()
def speak(
    text: str,
    language: UserLanguage = "english",
    voice: Optional[str] = None,
) -> dict:
    """Synthesize text and play it through the Mac speakers.

    Translation is the caller's job — pocket-tts only speaks. Translate the
    source text into the target language BEFORE calling this tool.

    Voice selection (in order of recommendation):
      1. Omit `voice` — uses the per-language built-in default. Best quality.
      2. Pass a catalog name (alba, juergen, lola, cosette, marius, estelle, ...)
         to pick a different built-in speaker. Still good quality.
      3. Pass a saved-voice name (registered via `register_voice`) or an
         absolute audio path for true cloning. Quality is rougher: stutters
         and weak voice resemblance are common at this model size. Only use
         when the user explicitly asks for a cloned voice.

    Returns the saved WAV path, duration in seconds, and effective voice label.
    """
    lang = _resolve_language(language)
    voice_arg, is_cloning = _resolve_voice(voice)
    out, dur, label = _synthesize(text, lang, voice_arg, is_cloning)
    subprocess.run(["afplay", str(out)], check=False)
    return {
        "played": True,
        "wav_path": str(out),
        "duration_seconds": round(dur, 2),
        "language": lang,
        "voice": label,
    }


@mcp.tool()
def synthesize_to_wav(
    text: str,
    language: UserLanguage = "english",
    voice: Optional[str] = None,
    output_path: Optional[str] = None,
) -> dict:
    """Synthesize text to a WAV file without playing it.

    Same translation, voice, and quality semantics as `speak`. Useful when the
    caller wants to attach the file to a message or save it for later.

    If `output_path` is provided, the WAV is written there (parent directories
    are created as needed). Otherwise it lands under
    ~/experiments/pocketTTS/output/<timestamp>-<language>.wav.
    """
    lang = _resolve_language(language)
    voice_arg, is_cloning = _resolve_voice(voice)
    out, dur, label = _synthesize(text, lang, voice_arg, is_cloning)
    if output_path:
        target = Path(output_path).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(out, target)
        out = target
    return {
        "wav_path": str(out),
        "duration_seconds": round(dur, 2),
        "language": lang,
        "voice": label,
    }


@mcp.tool()
def list_voices() -> dict:
    """List available voices for `speak` / `synthesize_to_wav`.

    Returns three groups:
      - default_per_language: the per-language built-in default (used when
        `voice` is omitted). This is the recommended path; quality is good.
      - catalog: 26 named built-in speakers. Pass any of these as `voice` to
        pick a non-default speaker. Quality is similar to default.
      - saved: voices the user registered via `register_voice`. These route
        through the cloning model; quality is rougher (stutters, weak
        resemblance). Use only when explicitly asked.
    """
    saved = sorted({
        p.stem for p in VOICES_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in VOICE_EXTENSIONS
    })
    return {
        "default_per_language": {
            user_name: get_default_voice_for_language(model_name)
            for user_name, model_name in LANGUAGE_MAP.items()
        },
        "catalog": list(CATALOG_VOICES),
        "saved": saved,
        "quality_note": (
            "Default and catalog voices have been verified as good. Saved "
            "(cloned) voices have been judged inadequate at this model size. "
            "Prefer omitting `voice` unless the user explicitly asks for one."
        ),
    }


@mcp.tool()
def register_voice(name: str, audio_path: str) -> dict:
    """Register a reference audio clip as a saved voice for future cloning.

    Copies the file at `audio_path` into ~/experiments/pocketTTS/voices/<name><ext>.
    After this, `speak(voice=name)` and `synthesize_to_wav(voice=name)` will use
    it. A 30–60s clean recording works best.

    Quality reminder: cloning quality on this 100M-param model is rough. Default
    voices remain the recommended path.
    """
    if not name or "/" in name or name.startswith("."):
        raise ValueError(f"voice name must be a simple identifier: got '{name}'")
    src = Path(audio_path).expanduser()
    if not src.exists():
        raise FileNotFoundError(f"audio file not found: {src}")
    ext = src.suffix.lower()
    if ext not in VOICE_EXTENSIONS:
        raise ValueError(
            f"unsupported extension {ext}; use one of {VOICE_EXTENSIONS}"
        )
    dest = VOICES_DIR / f"{name}{ext}"
    shutil.copy2(src, dest)
    return {"name": name, "path": str(dest)}


# ---------- entry ----------

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--http", action="store_true",
                        help="Serve over HTTP (streamable-http transport) instead of stdio. "
                             "Use this when the client sandbox cannot spawn the server as a subprocess "
                             "(e.g. Claude Cowork chat).")
    parser.add_argument("--host", default="127.0.0.1",
                        help="HTTP bind host (default 127.0.0.1).")
    parser.add_argument("--port", type=int, default=7878,
                        help="HTTP bind port (default 7878).")
    args = parser.parse_args()

    if args.http:
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        logger.info("serving streamable-http on http://%s:%d/mcp", args.host, args.port)
        mcp.run(transport="streamable-http")
    else:
        mcp.run()
