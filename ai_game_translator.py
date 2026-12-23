#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI Game Translator (Open Multi-Game / Multi-Language / Multi-API Edition)
Zero external dependencies - runs on Python 3.8+ standard library.

Features:
- Multi-game library with auto engine/executable detection
- Multi-language support with tag/escape-code protection & context memory
- Multi-API management (DeepSeek official, DeepSeek Reasoner, SiliconFlow,
  OpenRouter, Ollama, any OpenAI-compatible endpoint) with live in-app switching
  and optional automatic failover
- Local HTTP translation bridge (JSON API + XUnity.AutoTranslator compatible GET API)
- Reversible Ren'Py (Py2/Py3) & RPG Maker MV/MZ runtime hooks (Alt+T toggle)
- Clipboard monitor + always-on-top floating subtitle overlay for any other engine
- Per-game SQLite cache, glossary injection, and Ren'Py tl/ static batch translator
"""

from __future__ import annotations

import collections
import ctypes
import hashlib
import json
import os
import queue
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk


# ---------------------------------------------------------------------------
# Constants & Paths
# ---------------------------------------------------------------------------

APP_NAME = "AI 游戏多语言翻译器 (Multi-API Bridge)"
APP_VERSION = "1.0.0"

BASE_DIR = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

CONFIG_PATH = DATA_DIR / "config.json"
GAMES_PATH = DATA_DIR / "games.json"
CACHE_DB_PATH = DATA_DIR / "cache.db"

LANGUAGES: List[Tuple[str, str]] = [
    ("auto", "自动检测 (Auto)"),
    ("en", "英语 (English)"),
    ("ja", "日语 (日本語)"),
    ("zh-CN", "简体中文 (zh-CN)"),
    ("zh-TW", "繁體中文 (zh-TW)"),
    ("ko", "韩语 (한국어)"),
    ("ru", "俄语 (Русский)"),
    ("fr", "法语 (Français)"),
    ("de", "德语 (Deutsch)"),
    ("es", "西班牙语 (Español)"),
    ("pt", "葡萄牙语 (Português)"),
    ("it", "意大利语 (Italiano)"),
    ("vi", "越南语 (Tiếng Việt)"),
    ("th", "泰语 (ไทย)"),
    ("id", "印尼语 (Bahasa Indonesia)"),
]

LANG_NAME_MAP: Dict[str, str] = {
    "auto": "the original source language (auto-detect)",
    "en": "English",
    "ja": "Japanese",
    "zh-CN": "Simplified Chinese (简体中文)",
    "zh-TW": "Traditional Chinese (繁體中文)",
    "ko": "Korean",
    "ru": "Russian",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
    "pt": "Portuguese",
    "it": "Italian",
    "vi": "Vietnamese",
    "th": "Thai",
    "id": "Indonesian",
}

DEFAULT_API_PROFILES: List[Dict[str, Any]] = [
    {
        "id": "deepseek_chat",
        "name": "DeepSeek Chat (官方)",
        "base_url": "https://api.deepseek.com/v1",
        "api_key": "",
        "model": "deepseek-chat",
        "temperature": 0.3,
        "max_tokens": 1024,
        "timeout": 20,
        "system_prompt": "",
        "extra_headers": "",
        "allow_failover": True,
    },
    {
        "id": "deepseek_reasoner",
        "name": "DeepSeek Reasoner / R1 (官方)",
        "base_url": "https://api.deepseek.com/v1",
        "api_key": "",
        "model": "deepseek-reasoner",
        "temperature": 0.0,
        "max_tokens": 2048,
        "timeout": 45,
        "system_prompt": "",
        "extra_headers": "",
        "allow_failover": False,
    },
    {
        "id": "siliconflow_ds",
        "name": "硅基流动 SiliconFlow (DeepSeek-V3)",
        "base_url": "https://api.siliconflow.cn/v1",
        "api_key": "",
        "model": "deepseek-ai/DeepSeek-V3",
        "temperature": 0.3,
        "max_tokens": 1024,
        "timeout": 25,
        "system_prompt": "",
        "extra_headers": "",
        "allow_failover": True,
    },
    {
        "id": "openrouter_ds",
        "name": "OpenRouter (聚合多模型)",
        "base_url": "https://openrouter.ai/api/v1",
        "api_key": "",
        "model": "deepseek/deepseek-chat",
        "temperature": 0.3,
        "max_tokens": 1024,
        "timeout": 25,
        "system_prompt": "",
        "extra_headers": "",
        "allow_failover": True,
    },
    {
        "id": "ollama_local",
        "name": "本地 Ollama (离线)",
        "base_url": "http://127.0.0.1:11434/v1",
        "api_key": "ollama",
        "model": "qwen2.5:7b",
        "temperature": 0.3,
        "max_tokens": 1024,
        "timeout": 60,
        "system_prompt": "",
        "extra_headers": "",
        "allow_failover": False,
    },
]

DEFAULT_CONFIG: Dict[str, Any] = {
    "active_api_id": "deepseek_chat",
    "bridge_port": 18765,
    "auto_start_bridge": True,
    "enable_failover": True,
    "context_window": 6,
    "max_cache_log": 300,
    "overlay_font_size": 16,
    "overlay_alpha": 0.90,
    "overlay_show_orig": True,
    "clipboard_src": "auto",
    "clipboard_tgt": "zh-CN",
    "api_profiles": DEFAULT_API_PROFILES,
}

# Catppuccin Mocha-inspired dark palette
THEME = {
    "bg": "#1e1e2e",
    "panel": "#262638",
    "card": "#2e2e44",
    "input": "#181825",
    "fg": "#cdd6f4",
    "muted": "#9399b2",
    "accent": "#89b4fa",
    "accent_hover": "#b4befe",
    "success": "#a6e3a1",
    "warning": "#f9e2af",
    "danger": "#f38ba8",
    "border": "#45475a",
    "select": "#3b4261",
}

RENPY_HOOK_FILENAME = "zz_ai_bridge.rpy"
RENPY_HOOK_COMPILED = "zz_ai_bridge.rpyc"
RPGMAKER_PLUGIN_NAME = "AITranslatorBridge"


# ---------------------------------------------------------------------------
# Utility Functions
# ---------------------------------------------------------------------------

def atomic_write_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def normalize_chat_url(base_url: str) -> str:
    url = (base_url or "").strip().rstrip("/")
    if not url:
        return "https://api.deepseek.com/v1/chat/completions"
    if url.endswith("/chat/completions"):
        return url
    # Handle URLs ending with /v1, /v2, /v4, /api/v1, /openai etc.
    if re.search(r"/v\d+$", url):
        return f"{url}/chat/completions"
    return f"{url}/v1/chat/completions"


def strip_think_tags(text: str) -> str:
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE)
    return cleaned.strip()


def contains_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text))


def contains_kana(text: str) -> bool:
    return bool(re.search(r"[\u3040-\u30ff]", text))


def contains_hangul(text: str) -> bool:
    return bool(re.search(r"[\uac00-\ud7af\u1100-\u11ff]", text))


def contains_latin(text: str) -> bool:
    return bool(re.search(r"[A-Za-z]", text))


def contains_cyrillic(text: str) -> bool:
    return bool(re.search(r"[\u0400-\u04ff]", text))


def should_skip_text(text: str, src_lang: str, tgt_lang: str) -> bool:
    if not text:
        return True
    s = text.strip()
    if not s:
        return True
    if len(s) <= 1 and not contains_cjk(s) and not contains_kana(s) and not contains_hangul(s):
        return True
    # Pure numbers, punctuation, symbols, placeholders
    if re.fullmatch(r"[\d\s\W_]+", s):
        return True
    # URLs, file paths, hex colors, code-like strings
    if re.match(r"^(https?://|www\.|#[0-9a-fA-F]{3,8}$)", s):
        return True
    if re.search(r"\.(png|jpg|jpeg|webp|gif|ogg|mp3|wav|webm|mp4|rpy|rpyc|rpa|ttf|otf|json|js)$", s, re.I):
        return True
    if "/" in s and " " not in s and "\\" not in s and len(s) > 4:
        return True
    if re.fullmatch(r"(\{[^{}]*\}|\[[^\[\]]*\]|<<T\d+>>|\s)+", s):
        return True

    # Avoid re-translating strings already in target language script
    if tgt_lang in ("zh-CN", "zh-TW"):
        if contains_cjk(s) and not contains_kana(s) and not contains_hangul(s) and not contains_latin(s):
            return True
    elif tgt_lang == "en":
        if src_lang in ("ja", "zh-CN", "zh-TW", "ko", "ru"):
            if contains_latin(s) and not (contains_cjk(s) or contains_kana(s) or contains_hangul(s) or contains_cyrillic(s)):
                return True
    elif tgt_lang == "ko":
        if contains_hangul(s) and not contains_kana(s) and not contains_latin(s):
            return True
    return False


_RENPY_TOKEN_RE = re.compile(r"\[\[|\]\]|\{[^{}]*\}|\[[^\[\]]*\]")
_RPGMAKER_TOKEN_RE = re.compile(
    r"\\[A-Za-z]+\[\d+\]|\\[A-Za-z]+\[[^\]]*\]|\\[.\|^!><{}$\\]|\\n"
)


def protect_tokens(text: str, engine: str) -> Tuple[str, List[str]]:
    tokens: List[str] = []
    if engine == "renpy":
        pattern = _RENPY_TOKEN_RE
    elif engine == "rpgmaker":
        pattern = _RPGMAKER_TOKEN_RE
    else:
        return text, tokens

    def _repl(match: re.Match) -> str:
        idx = len(tokens)
        tokens.append(match.group(0))
        return f"<<T{idx}>>"

    return pattern.sub(_repl, text), tokens


def restore_tokens(text: str, tokens: List[str]) -> str:
    if not tokens:
        return text
    result = text
    for idx, original in enumerate(tokens):
        pat = re.compile(rf"<<\s*[Tt]\s*{idx}\s*>>")
        result = pat.sub(lambda _m, val=original: val, result)
    # Remove any leftover stray hallucinated <<T99>> tags
    result = re.sub(r"<<\s*[Tt]\s*\d+\s*>>", "", result)
    return result


def parse_glossary(text: str) -> List[Tuple[str, str]]:
    pairs: List[Tuple[str, str]] = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        sep = "=" if "=" in line else ("->" if "->" in line else (":" if ":" in line else None))
        if not sep:
            continue
        k, v = line.split(sep, 1)
        k, v = k.strip(), v.strip()
        if k and v:
            pairs.append((k, v))
    return pairs


def detect_engine(game_dir: Path) -> str:
    if not game_dir.exists():
        return "generic"
    if (game_dir / "renpy").is_dir():
        return "renpy"
    game_sub = game_dir / "game"
    if game_sub.is_dir():
        for pat in ("*.rpa", "*.rpy", "*.rpyc"):
            if any(game_sub.glob(pat)):
                return "renpy"
    if (game_dir / "www" / "js" / "plugins.js").is_file() or (game_dir / "js" / "plugins.js").is_file():
        return "rpgmaker"
    if any(game_dir.glob("*.rpgproject")) or any(game_dir.glob("*.rmmzproject")):
        return "rpgmaker"
    return "generic"


def find_game_exe(game_dir: Path) -> str:
    if not game_dir.exists():
        return ""
    skip_words = ("unins", "crashhandler", "notification_helper", "setup", "redist", "dxsetup")
    candidates: List[Path] = []
    if sys.platform == "win32":
        for exe in game_dir.glob("*.exe"):
            low = exe.name.lower()
            if not any(w in low for w in skip_words):
                candidates.append(exe)
    elif sys.platform == "darwin":
        for app in game_dir.glob("*.app"):
            candidates.append(app)
        for sh in game_dir.glob("*.sh"):
            candidates.append(sh)
    else:
        for sh in game_dir.glob("*.sh"):
            candidates.append(sh)
        for item in game_dir.iterdir():
            if item.is_file() and os.access(item, os.X_OK) and "." not in item.name:
                candidates.append(item)
    if not candidates:
        return ""
    # Prefer exe matching folder name
    folder_low = game_dir.name.lower()
    candidates.sort(key=lambda p: (0 if folder_low in p.stem.lower() else 1, len(p.name)))
    return str(candidates[0])


def lang_display(code: str) -> str:
    for c, label in LANGUAGES:
        if c == code:
            return label
    return code


def lang_code_from_display(display: str) -> str:
    for c, label in LANGUAGES:
        if label == display or c == display:
            return c
    return display.strip() or "auto"


def is_renpy_patched(game_dir: Path) -> bool:
    return (game_dir / "game" / RENPY_HOOK_FILENAME).is_file()


def get_rpgmaker_plugins_js(game_dir: Path) -> Optional[Path]:
    mv = game_dir / "www" / "js" / "plugins.js"
    mz = game_dir / "js" / "plugins.js"
    if mv.is_file():
        return mv
    if mz.is_file():
        return mz
    return None


def is_rpgmaker_patched(game_dir: Path) -> bool:
    p = get_rpgmaker_plugins_js(game_dir)
    if not p:
        return False
    return (p.parent / "plugins" / f"{RPGMAKER_PLUGIN_NAME}.js").is_file()


# ---------------------------------------------------------------------------
# Config & Games Manager
# ---------------------------------------------------------------------------

class ConfigManager:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.config: Dict[str, Any] = {}
        self.games: List[Dict[str, Any]] = []
        self.load()

    def load(self) -> None:
        with self.lock:
            if CONFIG_PATH.is_file():
                try:
                    loaded = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                    self.config = {**DEFAULT_CONFIG, **loaded}
                    if not self.config.get("api_profiles"):
                        self.config["api_profiles"] = json.loads(json.dumps(DEFAULT_API_PROFILES))
                except Exception:
                    self.config = json.loads(json.dumps(DEFAULT_CONFIG))
            else:
                self.config = json.loads(json.dumps(DEFAULT_CONFIG))
                self.save_config()

            if GAMES_PATH.is_file():
                try:
                    self.games = json.loads(GAMES_PATH.read_text(encoding="utf-8"))
                    if not isinstance(self.games, list):
                        self.games = []
                except Exception:
                    self.games = []
            else:
                self.games = []
                self.save_games()

            self._ensure_valid_active_api()

    def _ensure_valid_active_api(self) -> None:
        profiles = self.config.get("api_profiles", [])
        if not profiles:
            return
        ids = {p["id"] for p in profiles}
        if self.config.get("active_api_id") not in ids:
            self.config["active_api_id"] = profiles[0]["id"]

    def save_config(self) -> None:
        with self.lock:
            atomic_write_json(CONFIG_PATH, self.config)

    def save_games(self) -> None:
        with self.lock:
            atomic_write_json(GAMES_PATH, self.games)

    def get_profiles(self) -> List[Dict[str, Any]]:
        with self.lock:
            return [dict(p) for p in self.config.get("api_profiles", [])]

    def get_profile(self, profile_id: str) -> Optional[Dict[str, Any]]:
        with self.lock:
            for p in self.config.get("api_profiles", []):
                if p["id"] == profile_id:
                    return dict(p)
        return None

    def get_active_profile(self) -> Optional[Dict[str, Any]]:
        with self.lock:
            aid = self.config.get("active_api_id", "")
            for p in self.config.get("api_profiles", []):
                if p["id"] == aid:
                    return dict(p)
            profiles = self.config.get("api_profiles", [])
            return dict(profiles[0]) if profiles else None

    def set_active_api(self, profile_id: str) -> None:
        with self.lock:
            if any(p["id"] == profile_id for p in self.config.get("api_profiles", [])):
                self.config["active_api_id"] = profile_id
                self.save_config()

    def upsert_profile(self, profile: Dict[str, Any]) -> None:
        with self.lock:
            profiles = self.config.setdefault("api_profiles", [])
            for i, p in enumerate(profiles):
                if p["id"] == profile["id"]:
                    profiles[i] = dict(profile)
                    self.save_config()
                    return
            profiles.append(dict(profile))
            self.save_config()

    def delete_profile(self, profile_id: str) -> bool:
        with self.lock:
            profiles = self.config.get("api_profiles", [])
            if len(profiles) <= 1:
                return False
            self.config["api_profiles"] = [p for p in profiles if p["id"] != profile_id]
            self._ensure_valid_active_api()
            self.save_config()
            return True

    def get_games(self) -> List[Dict[str, Any]]:
        with self.lock:
            return [dict(g) for g in self.games]

    def get_game(self, game_id: str) -> Optional[Dict[str, Any]]:
        with self.lock:
            for g in self.games:
                if g["id"] == game_id:
                    return dict(g)
        return None

    def upsert_game(self, game: Dict[str, Any]) -> None:
        with self.lock:
            for i, g in enumerate(self.games):
                if g["id"] == game["id"]:
                    self.games[i] = dict(game)
                    self.save_games()
                    return
            self.games.append(dict(game))
            self.save_games()

    def delete_game(self, game_id: str) -> None:
        with self.lock:
            self.games = [g for g in self.games if g["id"] != game_id]
            self.save_games()


# ---------------------------------------------------------------------------
# SQLite Persistent Translation Cache
# ---------------------------------------------------------------------------

class TranslationCache:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.lock = threading.Lock()
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._init_schema()

    def _init_schema(self) -> None:
        with self.lock:
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS translations (
                    cache_key TEXT PRIMARY KEY,
                    game_id TEXT NOT NULL,
                    src_lang TEXT NOT NULL,
                    tgt_lang TEXT NOT NULL,
                    original TEXT NOT NULL,
                    translated TEXT NOT NULL,
                    api_name TEXT,
                    created_at REAL NOT NULL
                )
                """
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_game_id ON translations (game_id)"
            )
            self.conn.commit()

    @staticmethod
    def _make_key(game_id: str, src_lang: str, tgt_lang: str, text: str) -> str:
        raw = f"{game_id}\x00{src_lang}\x00{tgt_lang}\x00{text}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def get(self, game_id: str, src_lang: str, tgt_lang: str, text: str) -> Optional[str]:
        key = self._make_key(game_id, src_lang, tgt_lang, text)
        with self.lock:
            cur = self.conn.execute(
                "SELECT translated FROM translations WHERE cache_key = ?", (key,)
            )
            row = cur.fetchone()
            return row[0] if row else None

    def set(
        self,
        game_id: str,
        src_lang: str,
        tgt_lang: str,
        original: str,
        translated: str,
        api_name: str = "",
    ) -> None:
        key = self._make_key(game_id, src_lang, tgt_lang, original)
        with self.lock:
            self.conn.execute(
                """
                INSERT OR REPLACE INTO translations
                (cache_key, game_id, src_lang, tgt_lang, original, translated, api_name, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (key, game_id, src_lang, tgt_lang, original, translated, api_name, time.time()),
            )
            self.conn.commit()

    def count(self, game_id: Optional[str] = None) -> int:
        with self.lock:
            if game_id is None:
                cur = self.conn.execute("SELECT COUNT(*) FROM translations")
            else:
                cur = self.conn.execute(
                    "SELECT COUNT(*) FROM translations WHERE game_id = ?", (game_id,)
                )
            return int(cur.fetchone()[0])

    def clear(self, game_id: str) -> int:
        with self.lock:
            cur = self.conn.execute("DELETE FROM translations WHERE game_id = ?", (game_id,))
            self.conn.commit()
            return cur.rowcount

    def export_json(self, game_id: str, out_path: Path) -> int:
        with self.lock:
            cur = self.conn.execute(
                """
                SELECT src_lang, tgt_lang, original, translated, api_name, created_at
                FROM translations WHERE game_id = ? ORDER BY created_at ASC
                """,
                (game_id,),
            )
            rows = cur.fetchall()
        data = [
            {
                "src_lang": r[0],
                "tgt_lang": r[1],
                "original": r[2],
                "translated": r[3],
                "api_name": r[4],
                "created_at": r[5],
            }
            for r in rows
        ]
        atomic_write_json(out_path, data)
        return len(data)


# ---------------------------------------------------------------------------
# Multi-API OpenAI-Compatible Translator Engine (DeepSeek-first)
# ---------------------------------------------------------------------------

class LLMTranslator:
    def __init__(
        self,
        cfg: ConfigManager,
        cache: TranslationCache,
        on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        self.cfg = cfg
        self.cache = cache
        self.on_event = on_event

        self._context_lock = threading.Lock()
        self._contexts: Dict[str, Deque[Tuple[str, str]]] = {}

        self._inflight_lock = threading.Lock()
        self._inflight: Dict[str, threading.Event] = {}
        self._inflight_result: Dict[str, Tuple[str, str]] = {}

        self._stats_lock = threading.Lock()
        self.stats = {
            "cache_hits": 0,
            "api_calls": 0,
            "errors": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "last_latency_ms": 0,
        }

    def _emit(self, payload: Dict[str, Any]) -> None:
        if self.on_event:
            try:
                self.on_event(payload)
            except Exception:
                pass

    def _get_context(self, game_id: str) -> List[Tuple[str, str]]:
        max_len = int(self.cfg.config.get("context_window", 6))
        if max_len <= 0:
            return []
        with self._context_lock:
            dq = self._contexts.get(game_id)
            if not dq:
                return []
            return list(dq)[-max_len:]

    def _push_context(self, game_id: str, orig: str, trans: str) -> None:
        max_len = max(1, int(self.cfg.config.get("context_window", 6)))
        with self._context_lock:
            dq = self._contexts.get(game_id)
            if dq is None or dq.maxlen != max_len:
                old = list(dq) if dq else []
                dq = collections.deque(old[-max_len:], maxlen=max_len)
                self._contexts[game_id] = dq
            dq.append((orig[:200], trans[:200]))

    def _resolve_profile_chain(self, game: Optional[Dict[str, Any]], override_api_id: Optional[str]) -> List[Dict[str, Any]]:
        primary: Optional[Dict[str, Any]] = None
        if override_api_id:
            primary = self.cfg.get_profile(override_api_id)
        elif game and game.get("api_id") and game.get("api_id") != "__global__":
            primary = self.cfg.get_profile(game["api_id"])
        if not primary:
            primary = self.cfg.get_active_profile()
        if not primary:
            raise RuntimeError("没有可用的 API 配置，请在「API 管理」中添加并启用。")

        chain = [primary]
        if self.cfg.config.get("enable_failover", True):
            for p in self.cfg.get_profiles():
                if p["id"] != primary["id"] and p.get("allow_failover", False):
                    # Skip profiles that clearly have no API key unless local ollama/127.0.0.1
                    is_local = "127.0.0.1" in p.get("base_url", "") or "localhost" in p.get("base_url", "")
                    if p.get("api_key", "").strip() or is_local:
                        chain.append(p)
        return chain

    @staticmethod
    def _build_messages(
        text: str,
        src_lang: str,
        tgt_lang: str,
        engine: str,
        profile: Dict[str, Any],
        glossary_pairs: List[Tuple[str, str]],
        context_pairs: List[Tuple[str, str]],
    ) -> List[Dict[str, str]]:
        src_name = LANG_NAME_MAP.get(src_lang, src_lang)
        tgt_name = LANG_NAME_MAP.get(tgt_lang, tgt_lang)

        custom_sys = (profile.get("system_prompt") or "").strip()
        if custom_sys:
            system_prompt = custom_sys.replace("{source}", src_name).replace("{target}", tgt_name)
        else:
            system_prompt = (
                f"You are a professional video game localization translator.\n"
                f"Translate the user's game text from {src_name} into {tgt_name}.\n"
                f"Rules:\n"
                f"1. Output ONLY the translated text. No explanations, no quotes added around it, no prefixes.\n"
                f"2. Keep dialogue natural, expressive, and faithful to character tone.\n"
                f"3. Strictly preserve every placeholder such as <<T0>>, <<T1>> and line breaks verbatim.\n"
                f"4. Do NOT invent new braces {{}}, square brackets [], or extra placeholders."
            )

        if engine == "renpy":
            system_prompt += "\n5. This is a Ren'Py visual novel script line."
        elif engine == "rpgmaker":
            system_prompt += "\n5. This is an RPG Maker dialogue or menu line."

        matched_glossary = [
            f"{k} => {v}" for k, v in glossary_pairs if k.lower() in text.lower()
        ]
        if matched_glossary:
            system_prompt += "\nTerminology (must follow):\n" + "\n".join(matched_glossary[:40])

        messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]

        if context_pairs:
            ctx_lines = [f"- {o} -> {t}" for o, t in context_pairs]
            messages.append(
                {
                    "role": "user",
                    "content": "Recent dialogue context for pronoun/tone consistency (do NOT translate):\n"
                    + "\n".join(ctx_lines),
                }
            )
            messages.append({"role": "assistant", "content": "Understood."})

        messages.append({"role": "user", "content": text})
        return messages

    def _call_chat_api(
        self, profile: Dict[str, Any], messages: List[Dict[str, str]]
    ) -> Tuple[str, int, int, int]:
        url = normalize_chat_url(profile.get("base_url", ""))
        model = (profile.get("model") or "deepseek-chat").strip()
        api_key = (profile.get("api_key") or "").strip()
        timeout = max(5, int(profile.get("timeout", 20)))
        max_tokens = max(64, int(profile.get("max_tokens", 1024)))
        is_reasoner = ("reasoner" in model.lower()) or ("-r1" in model.lower())
        if is_reasoner and max_tokens < 2048:
            max_tokens = 2048

        body: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if not is_reasoner:
            body["temperature"] = float(profile.get("temperature", 0.3))

        headers: Dict[str, str] = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"AIGameTranslator/{APP_VERSION}",
        }
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        extra_raw = (profile.get("extra_headers") or "").strip()
        if extra_raw:
            try:
                extra_dict = json.loads(extra_raw)
                if isinstance(extra_dict, dict):
                    for hk, hv in extra_dict.items():
                        headers[str(hk)] = str(hv)
            except Exception as exc:
                raise RuntimeError(f"自定义 Header JSON 格式错误: {exc}")

        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")

        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_bytes = resp.read()
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")[:400]
            except Exception:
                pass
            raise RuntimeError(f"HTTP {e.code} ({url}): {err_body}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"网络错误 ({url}): {e.reason}") from e
        latency_ms = int((time.perf_counter() - t0) * 1000)

        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except Exception as e:
            raise RuntimeError(f"API 返回非 JSON 内容: {raw_bytes[:200]!r}") from e

        choices = payload.get("choices") or []
        if not choices:
            raise RuntimeError(f"API 返回缺少 choices: {str(payload)[:300]}")
        msg = choices[0].get("message") or {}
        content = msg.get("content") or ""
        content = strip_think_tags(content).strip()
        if not content:
            raise RuntimeError("API 返回空译文（如使用 reasoner 模型，可尝试调大 max_tokens）")

        usage = payload.get("usage") or {}
        p_tok = int(usage.get("prompt_tokens") or 0)
        c_tok = int(usage.get("completion_tokens") or 0)
        return content, p_tok, c_tok, latency_ms

    def test_profile(self, profile: Dict[str, Any]) -> Tuple[bool, str]:
        msgs = [
            {"role": "system", "content": "Translate English to Simplified Chinese. Output only the translation."},
            {"role": "user", "content": "The night is quiet, let's begin our adventure."},
        ]
        try:
            text, p_tok, c_tok, latency = self._call_chat_api(profile, msgs)
            return True, f"连接成功！耗时 {latency} ms\nTokens: {p_tok}+{c_tok}\n测试译文: {text}"
        except Exception as exc:
            return False, f"测试失败：{exc}"

    def translate(
        self,
        text: str,
        game_id: str = "global",
        source_lang: Optional[str] = None,
        target_lang: Optional[str] = None,
        engine: str = "generic",
        use_cache: bool = True,
        use_context: bool = True,
        override_api_id: Optional[str] = None,
        is_ui: bool = False,
    ) -> Dict[str, Any]:
        game = self.cfg.get_game(game_id) if game_id and game_id != "global" else None
        src = source_lang or (game.get("source_lang") if game else None) or "auto"
        tgt = target_lang or (game.get("target_lang") if game else None) or "zh-CN"
        eff_engine = engine if engine != "generic" else (game.get("engine", "generic") if game else "generic")

        if should_skip_text(text, src, tgt):
            return {
                "translation": text,
                "cached": False,
                "skipped": True,
                "api": "skip",
                "latency_ms": 0,
            }

        # Preserve leading/trailing whitespace
        m_lead = re.match(r"^\s*", text)
        m_trail = re.search(r"\s*$", text)
        lead = m_lead.group(0) if m_lead else ""
        trail = m_trail.group(0) if m_trail else ""
        core = text.strip()

        if use_cache:
            cached = self.cache.get(game_id, src, tgt, core)
            if cached is not None:
                with self._stats_lock:
                    self.stats["cache_hits"] += 1
                res = lead + cached + trail
                self._emit({
                    "type": "translation",
                    "game_name": game["name"] if game else "通用/剪贴板",
                    "orig": core,
                    "trans": cached,
                    "api": "SQLite缓存",
                    "cached": True,
                    "latency_ms": 0,
                    "engine": eff_engine,
                })
                return {
                    "translation": res,
                    "cached": True,
                    "skipped": False,
                    "api": "cache",
                    "latency_ms": 0,
                }

        # Deduplicate concurrent identical requests
        inflight_key = f"{game_id}|{src}|{tgt}|{core}"
        is_owner = False
        with self._inflight_lock:
            ev = self._inflight.get(inflight_key)
            if ev is None:
                ev = threading.Event()
                self._inflight[inflight_key] = ev
                is_owner = True

        if not is_owner:
            ev.wait(timeout=35)
            with self._inflight_lock:
                got = self._inflight_result.get(inflight_key)
            if got:
                return {
                    "translation": lead + got[0] + trail,
                    "cached": True,
                    "skipped": False,
                    "api": got[1],
                    "latency_ms": 0,
                }
            return {
                "translation": text,
                "cached": False,
                "skipped": False,
                "api": "timeout",
                "latency_ms": 0,
            }

        try:
            protected, tokens = protect_tokens(core, eff_engine)
            glossary_pairs = parse_glossary(game.get("glossary", "") if game else "")
            ctx_pairs = self._get_context(game_id) if (use_context and not is_ui) else []

            profiles = self._resolve_profile_chain(game, override_api_id)
            last_error: Optional[Exception] = None
            translated_core: Optional[str] = None
            used_api_name = ""
            latency_ms = 0

            for profile in profiles:
                try:
                    msgs = self._build_messages(
                        protected, src, tgt, eff_engine, profile, glossary_pairs, ctx_pairs
                    )
                    raw_out, p_tok, c_tok, latency_ms = self._call_chat_api(profile, msgs)
                    translated_core = restore_tokens(raw_out, tokens).strip()
                    used_api_name = profile["name"]
                    with self._stats_lock:
                        self.stats["api_calls"] += 1
                        self.stats["prompt_tokens"] += p_tok
                        self.stats["completion_tokens"] += c_tok
                        self.stats["last_latency_ms"] = latency_ms
                    break
                except Exception as exc:
                    last_error = exc
                    self._emit({
                        "type": "log",
                        "level": "warn",
                        "message": f"[API失败] {profile['name']}: {exc}",
                    })

            if translated_core is None:
                with self._stats_lock:
                    self.stats["errors"] += 1
                raise last_error or RuntimeError("所有 API 均调用失败")

            # Avoid returning outer quotes that the original line didn't have
            if (
                len(translated_core) >= 2
                and translated_core[0] in ('"', "“", "'")
                and translated_core[-1] in ('"', "”", "'")
                and core[0] not in ('"', "“", "'")
            ):
                translated_core = translated_core[1:-1].strip()

            if use_cache:
                self.cache.set(game_id, src, tgt, core, translated_core, used_api_name)
            if use_context and not is_ui:
                self._push_context(game_id, core, translated_core)

            with self._inflight_lock:
                self._inflight_result[inflight_key] = (translated_core, used_api_name)

            self._emit({
                "type": "translation",
                "game_name": game["name"] if game else "通用/剪贴板",
                "orig": core,
                "trans": translated_core,
                "api": used_api_name,
                "cached": False,
                "latency_ms": latency_ms,
                "engine": eff_engine,
            })

            return {
                "translation": lead + translated_core + trail,
                "cached": False,
                "skipped": False,
                "api": used_api_name,
                "latency_ms": latency_ms,
            }
        finally:
            with self._inflight_lock:
                ev.set()
                self._inflight.pop(inflight_key, None)
                # Delay result cleanup briefly for simultaneous waiters
                threading.Timer(2.0, lambda k=inflight_key: self._inflight_result.pop(k, None)).start()


# ---------------------------------------------------------------------------
# Local HTTP Bridge Server (Ren'Py / RPG Maker / XUnity.AutoTranslator)
# ---------------------------------------------------------------------------

class BridgeServer:
    def __init__(self, translator: LLMTranslator, log_cb: Callable[[str], None]) -> None:
        self.translator = translator
        self.log_cb = log_cb
        self.server: Optional[ThreadingHTTPServer] = None
        self.thread: Optional[threading.Thread] = None
        self.port: int = 18765

    @property
    def running(self) -> bool:
        return self.server is not None

    def start(self, port: int) -> None:
        self.stop()
        self.port = port
        translator = self.translator

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return  # silence noisy stderr logs

            def _send_cors(self) -> None:
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")

            def _send_json(self, code: int, obj: Dict[str, Any]) -> None:
                raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self._send_cors()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _send_text(self, code: int, text: str) -> None:
                raw = text.encode("utf-8")
                self.send_response(code)
                self._send_cors()
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_OPTIONS(self) -> None:
                self.send_response(204)
                self._send_cors()
                self.end_headers()

            def do_GET(self) -> None:
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path == "/health":
                    active = translator.cfg.get_active_profile()
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "app": APP_NAME,
                            "active_api": active["name"] if active else "",
                            "port": port,
                        },
                    )
                    return

                # XUnity.AutoTranslator / generic HTTP compatible endpoint:
                # GET /api/translate?from=en&to=zh-CN&text=Hello
                if parsed.path in ("/api/translate", "/translate"):
                    qs = urllib.parse.parse_qs(parsed.query)
                    text = (qs.get("text") or [""])[0]
                    src = (qs.get("from") or qs.get("src") or [None])[0]
                    tgt = (qs.get("to") or qs.get("tgt") or [None])[0]
                    game_id = (qs.get("game_id") or ["global"])[0]
                    engine = (qs.get("engine") or ["generic"])[0]
                    if not text:
                        self._send_text(400, "")
                        return
                    try:
                        res = translator.translate(
                            text=text,
                            game_id=game_id,
                            source_lang=src,
                            target_lang=tgt,
                            engine=engine,
                        )
                        self._send_text(200, res["translation"])
                    except Exception as exc:
                        self._send_text(500, f"{text}")
                        translator._emit({"type": "log", "level": "warn", "message": f"[HTTP翻译失败] {exc}"})
                    return

                self._send_json(404, {"error": "Not found"})

            def do_POST(self) -> None:
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path != "/translate":
                    self._send_json(404, {"error": "Not found"})
                    return
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    data = json.loads(raw.decode("utf-8"))
                except Exception:
                    self._send_json(400, {"error": "Invalid JSON"})
                    return

                text = data.get("text", "")
                if not isinstance(text, str) or not text.strip():
                    self._send_json(200, {"translation": text, "skipped": True})
                    return

                try:
                    res = translator.translate(
                        text=text,
                        game_id=data.get("game_id") or "global",
                        source_lang=data.get("source_lang"),
                        target_lang=data.get("target_lang"),
                        engine=data.get("engine") or "generic",
                        is_ui=bool(data.get("is_ui", False)),
                    )
                    self._send_json(200, res)
                except Exception as exc:
                    self._send_json(500, {"error": str(exc), "translation": text})
                    translator._emit({"type": "log", "level": "warn", "message": f"[桥接错误] {exc}"})

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.log_cb(f"本地翻译桥接服务已启动: http://127.0.0.1:{port}")

    def stop(self) -> None:
        if self.server is not None:
            try:
                self.server.shutdown()
                self.server.server_close()
            except Exception:
                pass
            self.server = None
            self.thread = None
            self.log_cb("本地翻译桥接服务已停止。")


# ---------------------------------------------------------------------------
# Reversible Runtime Patch Generators (Ren'Py & RPG Maker MV/MZ)
# ---------------------------------------------------------------------------

RENPY_HOOK_TEMPLATE = r'''# Auto-generated by AI Game Translator. Safe to remove via Uninstall button.
init -999 python:
    import json as _ai_json
    import sys as _ai_sys
    import time as _ai_time

    try:
        import urllib.request as _ai_urlreq
    except ImportError:
        import urllib2 as _ai_urlreq

    _ai_text_type = str if _ai_sys.version_info[0] >= 3 else unicode

    _ai_bridge_state = {
        "url": "http://127.0.0.1:__PORT__/translate",
        "game_id": "__GAME_ID__",
        "source_lang": "__SRC_LANG__",
        "target_lang": "__TGT_LANG__",
        "translate_ui": __TRANSLATE_UI__,
        "enabled": True,
        "in_hook": False,
        "orig_to_trans": {},
        "trans_to_orig": {},
        "skip_texts": set(),
        "fail_until": 0.0,
    }

    def _ai_register_skip(text):
        if not text:
            return
        st = _ai_bridge_state["skip_texts"]
        if len(st) > 8000:
            st.clear()
        st.add(text)
        # Also register tag-stripped chunks so replace_text won't re-translate dialogue pieces
        import re as _re
        for chunk in _re.split(r"\{[^{}]*\}|\[[^\[\]]*\]", text):
            c = chunk.strip()
            if c:
                st.add(c)

    def _ai_http_translate(text, is_ui=False):
        if _ai_time.time() < _ai_bridge_state["fail_until"]:
            return None
        try:
            payload = _ai_json.dumps({
                "text": text,
                "game_id": _ai_bridge_state["game_id"],
                "source_lang": _ai_bridge_state["source_lang"],
                "target_lang": _ai_bridge_state["target_lang"],
                "engine": "renpy",
                "is_ui": is_ui,
            }).encode("utf-8")
            req = _ai_urlreq.Request(
                _ai_bridge_state["url"],
                data=payload,
                headers={"Content-Type": "application/json"},
            )
            timeout = 4.0 if is_ui else 18.0
            resp = _ai_urlreq.urlopen(req, timeout=timeout)
            raw = resp.read().decode("utf-8")
            data = _ai_json.loads(raw)
            out = data.get("translation")
            if isinstance(out, _ai_text_type) and out:
                return out
        except Exception:
            # Back off briefly if bridge app is closed or unreachable
            _ai_bridge_state["fail_until"] = _ai_time.time() + 4.0
        return None

    def _ai_toggle_translation():
        _ai_bridge_state["enabled"] = not _ai_bridge_state["enabled"]
        msg = u"AI译文: 开启" if _ai_bridge_state["enabled"] else u"AI译文: 显示原文"
        _ai_register_skip(msg)
        try:
            renpy.notify(msg)
        except Exception:
            pass
        try:
            renpy.restart_interaction()
        except Exception:
            pass

init 999 python:
    _ai_prev_say_filter = config.say_menu_text_filter
    _ai_prev_replace_text = config.replace_text

    def _ai_say_menu_filter(s):
        if _ai_prev_say_filter is not None:
            try:
                s = _ai_prev_say_filter(s)
            except Exception:
                pass
        if not s or not isinstance(s, _ai_text_type):
            return s
        if _ai_bridge_state["in_hook"]:
            return s
        if not _ai_bridge_state["enabled"]:
            return s
        key = s.strip()
        if not key or key in _ai_bridge_state["skip_texts"]:
            return s
        if s in _ai_bridge_state["orig_to_trans"]:
            return _ai_bridge_state["orig_to_trans"][s]
        _ai_bridge_state["in_hook"] = True
        try:
            translated = _ai_http_translate(s, is_ui=False)
            if translated and translated != s:
                _ai_bridge_state["orig_to_trans"][s] = translated
                _ai_bridge_state["trans_to_orig"][translated] = s
                _ai_register_skip(translated)
                return translated
            else:
                _ai_register_skip(s)
        finally:
            _ai_bridge_state["in_hook"] = False
        return s

    def _ai_replace_text_hook(s):
        if _ai_prev_replace_text is not None:
            try:
                s = _ai_prev_replace_text(s)
            except Exception:
                pass
        if not s or not isinstance(s, _ai_text_type):
            return s
        if _ai_bridge_state["in_hook"]:
            return s

        # Live toggle support for already translated text
        if not _ai_bridge_state["enabled"]:
            if s in _ai_bridge_state["trans_to_orig"]:
                return _ai_bridge_state["trans_to_orig"][s]
            return s

        if s in _ai_bridge_state["orig_to_trans"]:
            return _ai_bridge_state["orig_to_trans"][s]

        if not _ai_bridge_state["translate_ui"]:
            return s

        key = s.strip()
        if not key or key in _ai_bridge_state["skip_texts"] or key in _ai_bridge_state["trans_to_orig"]:
            return s

        _ai_bridge_state["in_hook"] = True
        try:
            translated = _ai_http_translate(s, is_ui=True)
            if translated and translated != s:
                _ai_bridge_state["orig_to_trans"][s] = translated
                _ai_bridge_state["trans_to_orig"][translated] = s
                _ai_register_skip(translated)
                return translated
            else:
                _ai_register_skip(s)
        finally:
            _ai_bridge_state["in_hook"] = False
        return s

    config.say_menu_text_filter = _ai_say_menu_filter
    config.replace_text = _ai_replace_text_hook

    # Hotkey Alt+T to switch between Original and AI translation
    try:
        config.keymap["zz_ai_toggle_trans"] = ["alt_K_t", "alt_shift_K_t"]
        config.underlay.append(renpy.Keymap(zz_ai_toggle_trans=_ai_toggle_translation))
        if hasattr(renpy, "clear_keymap_cache"):
            renpy.clear_keymap_cache()
    except Exception:
        pass

    # Optional CJK font override so Chinese/Japanese/Korean don't render as boxes
    _ai_font_file = "__FONT_FILE__"
    if _ai_font_file:
        try:
            style.default.font = _ai_font_file
        except Exception:
            pass
        try:
            if "gui" in globals() or hasattr(store, "gui"):
                for _attr in (
                    "text_font",
                    "name_text_font",
                    "interface_text_font",
                    "button_text_font",
                    "choice_button_text_font",
                    "system_font",
                ):
                    if hasattr(gui, _attr):
                        setattr(gui, _attr, _ai_font_file)
        except Exception:
            pass
'''


RPGMAKER_PLUGIN_TEMPLATE = r'''/*:
 * @plugindesc AI Game Translator Local Bridge (Alt+T toggle)
 * @author AI Game Translator
 */
(function() {
    "use strict";
    var BRIDGE_URL = "http://127.0.0.1:__PORT__/translate";
    var GAME_ID = "__GAME_ID__";
    var SRC_LANG = "__SRC_LANG__";
    var TGT_LANG = "__TGT_LANG__";
    var enabled = true;
    var failUntil = 0;
    var origToTrans = Object.create(null);
    var transToOrig = Object.create(null);

    function syncTranslate(text) {
        if (!enabled || !text || !text.trim()) return text;
        if (origToTrans[text]) return origToTrans[text];
        if (Date.now() < failUntil) return text;
        try {
            var xhr = new XMLHttpRequest();
            xhr.open("POST", BRIDGE_URL, false);
            xhr.setRequestHeader("Content-Type", "application/json");
            xhr.send(JSON.stringify({
                text: text,
                game_id: GAME_ID,
                source_lang: SRC_LANG,
                target_lang: TGT_LANG,
                engine: "rpgmaker",
                is_ui: false
            }));
            if (xhr.status >= 200 && xhr.status < 300) {
                var data = JSON.parse(xhr.responseText);
                if (data && data.translation) {
                    origToTrans[text] = data.translation;
                    transToOrig[data.translation] = text;
                    return data.translation;
                }
            }
        } catch (e) {
            failUntil = Date.now() + 4000;
        }
        return text;
    }

    var _origAdd = Game_Message.prototype.add;
    Game_Message.prototype.add = function(text) {
        if (typeof text === "string") {
            text = enabled ? syncTranslate(text) : (transToOrig[text] || text);
        }
        return _origAdd.call(this, text);
    };

    var _origSetChoices = Game_Message.prototype.setChoices;
    Game_Message.prototype.setChoices = function(choices, defaultType, cancelType) {
        if (Array.isArray(choices)) {
            choices = choices.map(function(c) {
                if (typeof c !== "string") return c;
                return enabled ? syncTranslate(c) : (transToOrig[c] || c);
            });
        }
        return _origSetChoices.call(this, choices, defaultType, cancelType);
    };

    window.addEventListener("keydown", function(ev) {
        if (ev.altKey && (ev.key === "t" || ev.key === "T")) {
            enabled = !enabled;
            console.log("[AI Bridge] enabled =", enabled);
        }
    });
})();
'''


class PatchManager:
    @staticmethod
    def inject_renpy(game: Dict[str, Any], port: int) -> str:
        game_dir = Path(game["path"])
        target_dir = game_dir / "game"
        if not target_dir.is_dir():
            raise RuntimeError(f"未找到 Ren'Py game 目录: {target_dir}")

        copied_font_name = ""
        font_path_str = (game.get("font_path") or "").strip()
        # Clean previous copied font first
        for old_f in target_dir.glob("zz_ai_bridge_font.*"):
            try:
                old_f.unlink()
            except Exception:
                pass
        if font_path_str:
            fp = Path(font_path_str)
            if fp.is_file():
                copied_font_name = f"zz_ai_bridge_font{fp.suffix.lower()}"
                shutil.copy2(fp, target_dir / copied_font_name)

        code = (
            RENPY_HOOK_TEMPLATE
            .replace("__PORT__", str(port))
            .replace("__GAME_ID__", game["id"])
            .replace("__SRC_LANG__", game.get("source_lang", "auto"))
            .replace("__TGT_LANG__", game.get("target_lang", "zh-CN"))
            .replace("__TRANSLATE_UI__", "True" if game.get("translate_ui", False) else "False")
            .replace("__FONT_FILE__", copied_font_name)
        )
        hook_file = target_dir / RENPY_HOOK_FILENAME
        hook_file.write_text(code, encoding="utf-8")

        # Remove stale compiled hook so Ren'Py recompiles fresh code
        rpyc_file = target_dir / RENPY_HOOK_COMPILED
        if rpyc_file.exists():
            rpyc_file.unlink()
        msg = f"已挂载 Ren'Py 实时翻译补丁: {hook_file}"
        if copied_font_name:
            msg += f"\n已注入字体: {copied_font_name}"
        return msg

    @staticmethod
    def remove_renpy(game: Dict[str, Any]) -> str:
        target_dir = Path(game["path"]) / "game"
        removed = []
        for name in (RENPY_HOOK_FILENAME, RENPY_HOOK_COMPILED):
            p = target_dir / name
            if p.exists():
                p.unlink()
                removed.append(name)
        for old_f in target_dir.glob("zz_ai_bridge_font.*"):
            old_f.unlink()
            removed.append(old_f.name)
        if not removed:
            return "未检测到已挂载的 Ren'Py 补丁文件。"
        return "已卸载并还原，移除文件: " + ", ".join(removed)

    @staticmethod
    def inject_rpgmaker(game: Dict[str, Any], port: int) -> str:
        game_dir = Path(game["path"])
        plugins_js = get_rpgmaker_plugins_js(game_dir)
        if not plugins_js:
            raise RuntimeError("未找到 RPG Maker MV/MZ 的 plugins.js 文件。")

        backup = plugins_js.with_suffix(".js.ai_bridge_bak")
        if not backup.exists():
            shutil.copy2(plugins_js, backup)

        plugin_dir = plugins_js.parent / "plugins"
        plugin_dir.mkdir(parents=True, exist_ok=True)
        plugin_file = plugin_dir / f"{RPGMAKER_PLUGIN_NAME}.js"

        js_code = (
            RPGMAKER_PLUGIN_TEMPLATE
            .replace("__PORT__", str(port))
            .replace("__GAME_ID__", game["id"])
            .replace("__SRC_LANG__", game.get("source_lang", "auto"))
            .replace("__TGT_LANG__", game.get("target_lang", "zh-CN"))
        )
        plugin_file.write_text(js_code, encoding="utf-8")

        raw = plugins_js.read_text(encoding="utf-8")
        m = re.search(r"(\[[\s\S]*\])", raw)
        if not m:
            raise RuntimeError("无法解析 plugins.js 内容。")
        plugins_list = json.loads(m.group(1))
        plugins_list = [p for p in plugins_list if p.get("name") != RPGMAKER_PLUGIN_NAME]
        plugins_list.append(
            {
                "name": RPGMAKER_PLUGIN_NAME,
                "status": True,
                "description": "AI Game Translator Local Bridge (Alt+T toggle)",
                "parameters": {},
            }
        )
        new_array = json.dumps(plugins_list, ensure_ascii=False, indent=2)
        new_raw = raw[: m.start(1)] + new_array + raw[m.end(1) :]
        plugins_js.write_text(new_raw, encoding="utf-8")
        return f"已挂载 RPG Maker 实时补丁: {plugin_file}\n已备份原配置至: {backup.name}"

    @staticmethod
    def remove_rpgmaker(game: Dict[str, Any]) -> str:
        game_dir = Path(game["path"])
        plugins_js = get_rpgmaker_plugins_js(game_dir)
        removed = []
        if plugins_js:
            backup = plugins_js.with_suffix(".js.ai_bridge_bak")
            if backup.exists():
                shutil.copy2(backup, plugins_js)
                backup.unlink()
                removed.append("还原 plugins.js")
            pf = plugins_js.parent / "plugins" / f"{RPGMAKER_PLUGIN_NAME}.js"
            if pf.exists():
                pf.unlink()
                removed.append(pf.name)
        if not removed:
            return "未检测到已挂载的 RPG Maker 补丁。"
        return "已卸载并还原: " + ", ".join(removed)


# ---------------------------------------------------------------------------
# Ren'Py Static tl/<lang>/ Batch Translator
# ---------------------------------------------------------------------------

def _unescape_rpy_str(s: str) -> str:
    return (
        s.replace(r"\\", "\x00BACKSLASH\x00")
        .replace(r"\"", '"')
        .replace(r"\n", "\n")
        .replace(r"\t", "\t")
        .replace("\x00BACKSLASH\x00", "\\")
    )


def _escape_rpy_str(s: str) -> str:
    return (
        s.replace("\\", r"\\")
        .replace('"', r'\"')
        .replace("\r\n", r"\n")
        .replace("\n", r"\n")
        .replace("\r", "")
    )


_RPY_OLD_RE = re.compile(r'^(\s*)old\s+"((?:\\.|[^"\\])*)"\s*$')
_RPY_NEW_RE = re.compile(r'^(\s*)new\s+"((?:\\.|[^"\\])*)"\s*$')
_RPY_COMMENT_DLG_RE = re.compile(r'^\s*#\s*(?:[A-Za-z_]\w*\s+)?"((?:\\.|[^"\\])*)"\s*$')
_RPY_DLG_TARGET_RE = re.compile(r'^(\s*(?:[A-Za-z_]\w*\s+)?)"((?:\\.|[^"\\])*)"(.*)$')


def translate_renpy_tl_folder(
    tl_dir: Path,
    translator: LLMTranslator,
    game_id: str,
    src_lang: str,
    tgt_lang: str,
    max_workers: int,
    stop_event: threading.Event,
    progress_cb: Callable[[int, int, str], None],
) -> Tuple[int, int]:
    files = sorted(tl_dir.rglob("*.rpy"))
    if not files:
        raise RuntimeError(f"在 {tl_dir} 中未找到 .rpy 文件。")

    # Pass 1: Collect pending items across all files
    file_lines_map: Dict[Path, List[str]] = {}
    tasks: List[Tuple[Path, int, str, str, str, str]] = []  # path, idx, kind, prefix, orig, suffix

    for fp in files:
        lines = fp.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        file_lines_map[fp] = lines
        i = 0
        while i < len(lines):
            raw = lines[i].rstrip("\r\n")
            m_old = _RPY_OLD_RE.match(raw)
            if m_old and i + 1 < len(lines):
                m_new = _RPY_NEW_RE.match(lines[i + 1].rstrip("\r\n"))
                if m_new and m_new.group(2) == "":
                    orig = _unescape_rpy_str(m_old.group(2))
                    if not should_skip_text(orig, src_lang, tgt_lang):
                        tasks.append((fp, i + 1, "new", m_new.group(1) + 'new "', orig, '"'))
                    i += 2
                    continue
            m_cmt = _RPY_COMMENT_DLG_RE.match(raw)
            if m_cmt and i + 1 < len(lines):
                next_raw = lines[i + 1].rstrip("\r\n")
                m_tgt = _RPY_DLG_TARGET_RE.match(next_raw)
                if m_tgt and m_tgt.group(2) == "":
                    orig = _unescape_rpy_str(m_cmt.group(1))
                    if not should_skip_text(orig, src_lang, tgt_lang):
                        tasks.append((fp, i + 1, "dlg", m_tgt.group(1) + '"', orig, '"' + m_tgt.group(3)))
                    i += 2
                    continue
            i += 1

    total = len(tasks)
    if total == 0:
        progress_cb(0, 0, "没有发现待翻译的空白条目（可能已全部翻译）。")
        return 0, 0

    done = 0
    errors = 0
    modified_files = set()

    def _run_task(item: Tuple[Path, int, str, str, str, str]) -> Tuple[Path, int, str, str, str]:
        fp, idx, _kind, prefix, orig, suffix = item
        if stop_event.is_set():
            return fp, idx, prefix, "", suffix
        res = translator.translate(
            text=orig,
            game_id=game_id,
            source_lang=src_lang,
            target_lang=tgt_lang,
            engine="renpy",
            use_cache=True,
            use_context=False,
        )
        return fp, idx, prefix, res["translation"], suffix

    with ThreadPoolExecutor(max_workers=max(1, min(8, max_workers))) as ex:
        futures = {ex.submit(_run_task, t): t for t in tasks}
        for fut in as_completed(futures):
            if stop_event.is_set():
                break
            try:
                fp, idx, prefix, trans, suffix = fut.result()
                if trans:
                    nl = "\r\n" if file_lines_map[fp][idx].endswith("\r\n") else "\n"
                    file_lines_map[fp][idx] = f"{prefix}{_escape_rpy_str(trans)}{suffix}{nl}"
                    modified_files.add(fp)
            except Exception as exc:
                errors += 1
                progress_cb(done, total, f"翻译出错: {exc}")
            done += 1
            if done % 3 == 0 or done == total:
                progress_cb(done, total, f"进度 {done}/{total} (错误 {errors})")

    # Save modified files (with .bak backup once)
    for fp in modified_files:
        bak = fp.with_suffix(fp.suffix + ".ai_bak")
        if not bak.exists():
            shutil.copy2(fp, bak)
        fp.write_text("".join(file_lines_map[fp]), encoding="utf-8")

    return done - errors, errors


# ---------------------------------------------------------------------------
# Always-On-Top Floating Subtitle Overlay Window
# ---------------------------------------------------------------------------

class FloatingSubtitleWindow(tk.Toplevel):
    def __init__(self, parent: tk.Tk, cfg: ConfigManager, on_retranslate: Callable[[str], None]) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.on_retranslate = on_retranslate
        self._drag_x = 0
        self._drag_y = 0
        self._last_orig = ""

        self.title("悬浮字幕窗")
        self.geometry("760x145+200+560")
        self.configure(bg="#11111b")
        self.attributes("-topmost", True)
        self.attributes("-alpha", float(cfg.config.get("overlay_alpha", 0.90)))
        self.minsize(380, 90)
        self.protocol("WM_DELETE_WINDOW", self.withdraw)

        # Compact toolbar
        bar = tk.Frame(self, bg="#1e1e2e", height=26)
        bar.pack(fill=tk.X)
        bar.bind("<ButtonPress-1>", self._start_drag)
        bar.bind("<B1-Motion>", self._on_drag)

        lbl_title = tk.Label(
            bar, text="  ⋮⋮ 悬浮字幕窗 (可拖动)", bg="#1e1e2e", fg=THEME["muted"], font=("Microsoft YaHei UI", 9)
        )
        lbl_title.pack(side=tk.LEFT)
        lbl_title.bind("<ButtonPress-1>", self._start_drag)
        lbl_title.bind("<B1-Motion>", self._on_drag)

        def _mini_btn(text: str, cmd: Callable[[], None]) -> tk.Button:
            b = tk.Button(
                bar,
                text=text,
                command=cmd,
                bg="#1e1e2e",
                fg=THEME["fg"],
                activebackground=THEME["select"],
                activeforeground=THEME["fg"],
                bd=0,
                padx=6,
                font=("Microsoft YaHei UI", 9),
                cursor="hand2",
            )
            b.pack(side=tk.RIGHT, padx=1)
            return b

        _mini_btn("✕", self.withdraw)
        _mini_btn("重译", self._retranslate)
        _mini_btn("A+", lambda: self._adj_font(2))
        _mini_btn("A-", lambda: self._adj_font(-2))
        _mini_btn("原文", self._toggle_orig)

        self.font_size = int(cfg.config.get("overlay_font_size", 16))
        self.show_orig = bool(cfg.config.get("overlay_show_orig", True))

        self.orig_lbl = tk.Label(
            self,
            text="等待文本输入（剪贴板监听 / 实时桥接）...",
            bg="#11111b",
            fg="#a6adc8",
            font=("Microsoft YaHei UI", max(9, self.font_size - 5)),
            wraplength=730,
            justify=tk.LEFT,
            anchor="w",
        )
        if self.show_orig:
            self.orig_lbl.pack(fill=tk.X, padx=12, pady=(8, 2))

        self.trans_lbl = tk.Label(
            self,
            text="",
            bg="#11111b",
            fg="#f5e0dc",
            font=("Microsoft YaHei UI", self.font_size, "bold"),
            wraplength=730,
            justify=tk.LEFT,
            anchor="nw",
        )
        self.trans_lbl.pack(fill=tk.BOTH, expand=True, padx=12, pady=(2, 8))

        self.bind("<Configure>", self._on_resize)
        self.withdraw()

    def _start_drag(self, event: tk.Event) -> None:
        self._drag_x = event.x
        self._drag_y = event.y

    def _on_drag(self, event: tk.Event) -> None:
        x = self.winfo_x() + (event.x - self._drag_x)
        y = self.winfo_y() + (event.y - self._drag_y)
        self.geometry(f"+{x}+{y}")

    def _on_resize(self, _event: tk.Event) -> None:
        w = max(250, self.winfo_width() - 30)
        self.orig_lbl.configure(wraplength=w)
        self.trans_lbl.configure(wraplength=w)

    def _adj_font(self, delta: int) -> None:
        self.font_size = max(11, min(36, self.font_size + delta))
        self.trans_lbl.configure(font=("Microsoft YaHei UI", self.font_size, "bold"))
        self.orig_lbl.configure(font=("Microsoft YaHei UI", max(9, self.font_size - 5)))
        self.cfg.config["overlay_font_size"] = self.font_size
        self.cfg.save_config()

    def _toggle_orig(self) -> None:
        self.show_orig = not self.show_orig
        if self.show_orig:
            self.orig_lbl.pack(before=self.trans_lbl, fill=tk.X, padx=12, pady=(8, 2))
        else:
            self.orig_lbl.pack_forget()
        self.cfg.config["overlay_show_orig"] = self.show_orig
        self.cfg.save_config()

    def _retranslate(self) -> None:
        if self._last_orig:
            self.on_retranslate(self._last_orig)

    def update_text(self, orig: str, trans: str) -> None:
        self._last_orig = orig
        self.orig_lbl.configure(text=orig)
        self.trans_lbl.configure(text=trans)


# ---------------------------------------------------------------------------
# Game Editor Dialog
# ---------------------------------------------------------------------------

class GameDialog(tk.Toplevel):
    def __init__(
        self,
        parent: tk.Tk,
        cfg: ConfigManager,
        game: Optional[Dict[str, Any]] = None,
        on_save: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.on_save = on_save
        self.editing = game is not None
        self.game_id = game["id"] if game else uuid.uuid4().hex[:10]

        self.title("编辑游戏" if self.editing else "添加游戏")
        self.configure(bg=THEME["bg"])
        self.geometry("700x600")
        self.resizable(True, True)
        self.grab_set()

        g = game or {}
        pad = {"padx": 12, "pady": 6}

        frm = tk.Frame(self, bg=THEME["bg"])
        frm.pack(fill=tk.BOTH, expand=True, padx=14, pady=12)
        frm.columnconfigure(1, weight=1)

        def _row(r: int, label: str) -> None:
            tk.Label(frm, text=label, bg=THEME["bg"], fg=THEME["fg"], anchor="e").grid(
                row=r, column=0, sticky="e", padx=(0, 8), pady=6
            )

        _row(0, "游戏目录：")
        dir_box = tk.Frame(frm, bg=THEME["bg"])
        dir_box.grid(row=0, column=1, sticky="ew", pady=6)
        self.dir_var = tk.StringVar(value=g.get("path", ""))
        tk.Entry(dir_box, textvariable=self.dir_var, bg=THEME["input"], fg=THEME["fg"], insertbackground=THEME["fg"], relief="flat").pack(
            side=tk.LEFT, fill=tk.X, expand=True, ipady=4
        )
        ttk.Button(dir_box, text="浏览...", command=self._browse_dir).pack(side=tk.LEFT, padx=(6, 0))

        _row(1, "游戏名称：")
        self.name_var = tk.StringVar(value=g.get("name", ""))
        tk.Entry(frm, textvariable=self.name_var, bg=THEME["input"], fg=THEME["fg"], insertbackground=THEME["fg"], relief="flat").grid(
            row=1, column=1, sticky="ew", ipady=4, pady=6
        )

        _row(2, "启动程序：")
        exe_box = tk.Frame(frm, bg=THEME["bg"])
        exe_box.grid(row=2, column=1, sticky="ew", pady=6)
        self.exe_var = tk.StringVar(value=g.get("exe", ""))
        tk.Entry(exe_box, textvariable=self.exe_var, bg=THEME["input"], fg=THEME["fg"], insertbackground=THEME["fg"], relief="flat").pack(
            side=tk.LEFT, fill=tk.X, expand=True, ipady=4
        )
        ttk.Button(exe_box, text="选择...", command=self._browse_exe).pack(side=tk.LEFT, padx=(6, 0))

        _row(3, "游戏引擎：")
        self.engine_var = tk.StringVar(value=g.get("engine", "renpy"))
        ttk.Combobox(
            frm,
            textvariable=self.engine_var,
            values=["renpy", "rpgmaker", "generic"],
            state="readonly",
        ).grid(row=3, column=1, sticky="w", pady=6)

        _row(4, "源语言：")
        lang_labels = [lbl for _, lbl in LANGUAGES]
        self.src_var = tk.StringVar(value=lang_display(g.get("source_lang", "auto")))
        ttk.Combobox(frm, textvariable=self.src_var, values=lang_labels).grid(
            row=4, column=1, sticky="ew", pady=6
        )

        _row(5, "目标语言：")
        self.tgt_var = tk.StringVar(value=lang_display(g.get("target_lang", "zh-CN")))
        ttk.Combobox(frm, textvariable=self.tgt_var, values=lang_labels[1:]).grid(
            row=5, column=1, sticky="ew", pady=6
        )

        _row(6, "绑定 API：")
        profiles = cfg.get_profiles()
        self._api_choices = [("__global__", "跟随全局切换 (推荐)")] + [
            (p["id"], p["name"]) for p in profiles
        ]
        cur_api_id = g.get("api_id", "__global__")
        cur_api_label = next((lbl for aid, lbl in self._api_choices if aid == cur_api_id), self._api_choices[0][1])
        self.api_var = tk.StringVar(value=cur_api_label)
        ttk.Combobox(
            frm,
            textvariable=self.api_var,
            values=[lbl for _, lbl in self._api_choices],
            state="readonly",
        ).grid(row=6, column=1, sticky="ew", pady=6)

        _row(7, "中文字体 (可选)：")
        font_box = tk.Frame(frm, bg=THEME["bg"])
        font_box.grid(row=7, column=1, sticky="ew", pady=6)
        self.font_var = tk.StringVar(value=g.get("font_path", ""))
        tk.Entry(font_box, textvariable=self.font_var, bg=THEME["input"], fg=THEME["fg"], insertbackground=THEME["fg"], relief="flat").pack(
            side=tk.LEFT, fill=tk.X, expand=True, ipady=4
        )
        ttk.Button(font_box, text="选字体", command=self._browse_font).pack(side=tk.LEFT, padx=(6, 0))

        self.ui_var = tk.BooleanVar(value=bool(g.get("translate_ui", False)))
        tk.Checkbutton(
            frm,
            text="Ren'Py 尝试翻译菜单/UI文本（实验性，可能略增 API 调用量）",
            variable=self.ui_var,
            bg=THEME["bg"],
            fg=THEME["muted"],
            selectcolor=THEME["input"],
            activebackground=THEME["bg"],
            activeforeground=THEME["fg"],
        ).grid(row=8, column=1, sticky="w", pady=(6, 2))

        tk.Label(
            frm,
            text="提示：欧美 Ren'Py 游戏建议指定一个 .ttf/.otf 中文字体（如微软雅黑/思源黑体），否则中文可能显示为 □□□。",
            bg=THEME["bg"],
            fg=THEME["warning"],
            font=("Microsoft YaHei UI", 8),
            wraplength=460,
            justify=tk.LEFT,
        ).grid(row=9, column=0, columnspan=2, sticky="w", pady=(8, 4))

        self.glossary = g.get("glossary", "")

        btns = tk.Frame(self, bg=THEME["bg"])
        btns.pack(side=tk.BOTTOM, fill=tk.X, before=frm, **pad)
        ttk.Button(btns, text="取消", command=self.destroy).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(btns, text="保存", command=self._save).pack(side=tk.RIGHT)

    def _browse_dir(self) -> None:
        d = filedialog.askdirectory(title="选择游戏根目录")
        if not d:
            return
        p = Path(d)
        self.dir_var.set(str(p))
        if not self.name_var.get().strip():
            self.name_var.set(p.name)
        eng = detect_engine(p)
        self.engine_var.set(eng)
        exe = find_game_exe(p)
        if exe:
            self.exe_var.set(exe)

    def _browse_exe(self) -> None:
        f = filedialog.askopenfilename(title="选择游戏启动程序")
        if f:
            self.exe_var.set(f)
            if not self.dir_var.get().strip():
                p = Path(f).parent
                self.dir_var.set(str(p))
                self.engine_var.set(detect_engine(p))
                if not self.name_var.get().strip():
                    self.name_var.set(p.name)

    def _browse_font(self) -> None:
        f = filedialog.askopenfilename(
            title="选择 CJK 字体文件",
            filetypes=[("Font files", "*.ttf *.otf *.ttc"), ("All files", "*.*")],
        )
        if f:
            self.font_var.set(f)

    def _save(self) -> None:
        path = self.dir_var.get().strip()
        name = self.name_var.get().strip()
        if not path or not Path(path).is_dir():
            messagebox.showwarning("提示", "请选择有效的游戏目录。", parent=self)
            return
        if not name:
            name = Path(path).name
        api_label = self.api_var.get()
        api_id = next((aid for aid, lbl in self._api_choices if lbl == api_label), "__global__")
        game = {
            "id": self.game_id,
            "name": name,
            "path": path,
            "exe": self.exe_var.get().strip(),
            "engine": self.engine_var.get(),
            "source_lang": lang_code_from_display(self.src_var.get()),
            "target_lang": lang_code_from_display(self.tgt_var.get()),
            "api_id": api_id,
            "font_path": self.font_var.get().strip(),
            "translate_ui": bool(self.ui_var.get()),
            "glossary": self.glossary,
        }
        if self.on_save:
            self.on_save(game)
        self.destroy()


# ---------------------------------------------------------------------------
# Main GUI Application
# ---------------------------------------------------------------------------

class TranslatorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"{APP_NAME} v{APP_VERSION}")
        self.root.geometry("1160x760")
        self.root.minsize(980, 650)
        self.root.configure(bg=THEME["bg"])

        self.ui_queue: queue.Queue = queue.Queue()
        self.cfg = ConfigManager()
        self.cache = TranslationCache(CACHE_DB_PATH)
        self.translator = LLMTranslator(self.cfg, self.cache, on_event=self._on_translator_event)
        self.bridge = BridgeServer(self.translator, log_cb=self._log)
        self.overlay = FloatingSubtitleWindow(root, self.cfg, on_retranslate=self._manual_retranslate_from_overlay)

        self.clipboard_enabled = False
        self._last_clipboard = ""
        self._selected_api_id: Optional[str] = None
        self._batch_stop = threading.Event()

        self._setup_style()
        self._build_header()
        self._build_tabs()
        self._build_statusbar()

        self._refresh_global_api_combo()
        self._refresh_games_tree()
        self._refresh_api_list()
        self._refresh_glossary_game_combo()

        if self.cfg.config.get("auto_start_bridge", True):
            self._start_bridge(silent=True)

        self.root.after(100, self._poll_ui_queue)
        self.root.after(400, self._poll_clipboard)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------------- Styling ----------------

    def _setup_style(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        default_font = ("Microsoft YaHei UI", 10) if sys.platform == "win32" else ("Helvetica", 11)
        self.root.option_add("*Font", default_font)

        style.configure(".", background=THEME["bg"], foreground=THEME["fg"], bordercolor=THEME["border"])
        style.configure("TFrame", background=THEME["bg"])
        style.configure("Card.TFrame", background=THEME["card"], relief="flat")
        style.configure("TLabel", background=THEME["bg"], foreground=THEME["fg"])
        style.configure("Muted.TLabel", background=THEME["bg"], foreground=THEME["muted"])
        style.configure("TButton", background=THEME["card"], foreground=THEME["fg"], padding=(10, 5), borderwidth=0)
        style.map("TButton", background=[("active", THEME["select"]), ("pressed", THEME["accent"])])
        style.configure("Accent.TButton", background=THEME["accent"], foreground="#11111b", padding=(12, 6))
        style.map("Accent.TButton", background=[("active", THEME["accent_hover"])])
        style.configure("Danger.TButton", background="#5c2b3c", foreground=THEME["danger"], padding=(10, 5))
        style.map("Danger.TButton", background=[("active", "#7a354d")])

        style.configure("TNotebook", background=THEME["bg"], borderwidth=0)
        style.configure("TNotebook.Tab", background=THEME["panel"], foreground=THEME["muted"], padding=(16, 8), borderwidth=0)
        style.map("TNotebook.Tab", background=[("selected", THEME["card"])], foreground=[("selected", THEME["accent"])])

        style.configure(
            "Treeview",
            background=THEME["input"],
            fieldbackground=THEME["input"],
            foreground=THEME["fg"],
            rowheight=28,
            borderwidth=0,
        )
        style.configure("Treeview.Heading", background=THEME["card"], foreground=THEME["accent"], padding=(6, 6))
        style.map("Treeview", background=[("selected", THEME["select"])], foreground=[("selected", "#ffffff")])

        style.configure(
            "TCombobox",
            fieldbackground=THEME["input"],
            background=THEME["card"],
            foreground=THEME["fg"],
            arrowcolor=THEME["fg"],
        )
        style.map("TCombobox", fieldbackground=[("readonly", THEME["input"])], selectbackground=[("readonly", THEME["input"])])
        style.configure("Horizontal.TProgressbar", background=THEME["accent"], troughcolor=THEME["input"])

    # ---------------- Header (Global Live API Switcher) ----------------

    def _build_header(self) -> None:
        hdr = tk.Frame(self.root, bg=THEME["panel"], height=56)
        hdr.pack(fill=tk.X)

        left = tk.Frame(hdr, bg=THEME["panel"])
        left.pack(side=tk.LEFT, padx=14, pady=10)
        tk.Label(
            left,
            text="🎮 AI 游戏翻译器",
            bg=THEME["panel"],
            fg=THEME["accent"],
            font=("Microsoft YaHei UI", 13, "bold"),
        ).pack(side=tk.LEFT)
        tk.Label(
            left,
            text="  多游戏 · 多语言 · 多API热切换",
            bg=THEME["panel"],
            fg=THEME["muted"],
            font=("Microsoft YaHei UI", 9),
        ).pack(side=tk.LEFT)

        right = tk.Frame(hdr, bg=THEME["panel"])
        right.pack(side=tk.RIGHT, padx=14, pady=8)

        tk.Label(right, text="当前全局 API:", bg=THEME["panel"], fg=THEME["fg"]).pack(side=tk.LEFT, padx=(0, 6))
        self.global_api_var = tk.StringVar()
        self.global_api_combo = ttk.Combobox(right, textvariable=self.global_api_var, state="readonly", width=30)
        self.global_api_combo.pack(side=tk.LEFT, padx=(0, 10))
        self.global_api_combo.bind("<<ComboboxSelected>>", self._on_global_api_switch)

        self.bridge_btn = ttk.Button(right, text="启动桥接", style="Accent.TButton", command=self._toggle_bridge)
        self.bridge_btn.pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(right, text="悬浮字幕窗", command=self._toggle_overlay).pack(side=tk.LEFT)

    # ---------------- Tabs ----------------

    def _build_tabs(self) -> None:
        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill=tk.BOTH, expand=True, padx=10, pady=(8, 4))

        self.tab_games = ttk.Frame(self.nb)
        self.tab_apis = ttk.Frame(self.nb)
        self.tab_live = ttk.Frame(self.nb)
        self.tab_glossary = ttk.Frame(self.nb)
        self.tab_guide = ttk.Frame(self.nb)

        self.nb.add(self.tab_games, text="  🎮 游戏库  ")
        self.nb.add(self.tab_apis, text="  🔑 API 管理与切换  ")
        self.nb.add(self.tab_live, text="  📡 实时监视 / 剪贴板  ")
        self.nb.add(self.tab_glossary, text="  📖 术语表与批量  ")
        self.nb.add(self.tab_guide, text="  ❓ 使用指南  ")

        self._build_games_tab()
        self._build_apis_tab()
        self._build_live_tab()
        self._build_glossary_tab()
        self._build_guide_tab()

    # ---------------- Tab 1: Games Library ----------------

    def _build_games_tab(self) -> None:
        top = tk.Frame(self.tab_games, bg=THEME["bg"])
        top.pack(fill=tk.X, padx=12, pady=(10, 6))

        ttk.Button(top, text="➕ 添加游戏", style="Accent.TButton", command=self._add_game).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(top, text="✏️ 编辑", command=self._edit_game).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(top, text="🗑 删除", style="Danger.TButton", command=self._delete_game).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Button(top, text="🚀 挂载并启动游戏", style="Accent.TButton", command=self._inject_and_launch).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(top, text="🔌 仅挂载补丁", command=self._inject_only).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(top, text="↩️ 卸载还原", command=self._remove_patch).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(top, text="刷新状态", command=self._refresh_games_tree).pack(side=tk.RIGHT)

        cols = ("name", "engine", "langs", "api", "patch", "cache")
        tree_wrap = tk.Frame(self.tab_games, bg=THEME["bg"])
        tree_wrap.pack(fill=tk.BOTH, expand=True, padx=12, pady=4)

        self.games_tree = ttk.Treeview(tree_wrap, columns=cols, show="headings", selectmode="browse")
        self.games_tree.heading("name", text="游戏名称")
        self.games_tree.heading("engine", text="引擎")
        self.games_tree.heading("langs", text="语言方向")
        self.games_tree.heading("api", text="API 绑定")
        self.games_tree.heading("patch", text="补丁状态")
        self.games_tree.heading("cache", text="缓存条数")

        self.games_tree.column("name", width=250)
        self.games_tree.column("engine", width=110, anchor="center")
        self.games_tree.column("langs", width=150, anchor="center")
        self.games_tree.column("api", width=210)
        self.games_tree.column("patch", width=130, anchor="center")
        self.games_tree.column("cache", width=90, anchor="center")

        sb = ttk.Scrollbar(tree_wrap, orient=tk.VERTICAL, command=self.games_tree.yview)
        self.games_tree.configure(yscrollcommand=sb.set)
        self.games_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.games_tree.bind("<Double-1>", lambda _e: self._edit_game())

        bot = tk.Frame(self.tab_games, bg=THEME["panel"])
        bot.pack(fill=tk.X, padx=12, pady=(4, 10))
        ttk.Button(bot, text="📂 打开游戏目录", command=self._open_game_dir).pack(side=tk.LEFT, padx=8, pady=6)
        ttk.Button(bot, text="💾 导出译文缓存 (JSON)", command=self._export_game_cache).pack(side=tk.LEFT, padx=4, pady=6)
        ttk.Button(bot, text="🧹 清空该游戏缓存", command=self._clear_game_cache).pack(side=tk.LEFT, padx=4, pady=6)

        tk.Label(
            bot,
            text="游戏内快捷键：Alt + T 实时切换原文 / 译文",
            bg=THEME["panel"],
            fg=THEME["warning"],
            font=("Microsoft YaHei UI", 9),
        ).pack(side=tk.RIGHT, padx=12)

    # ---------------- Tab 2: Multi-API Management ----------------

    def _build_apis_tab(self) -> None:
        paned = tk.PanedWindow(self.tab_apis, orient=tk.HORIZONTAL, bg=THEME["bg"], sashwidth=6, bd=0)
        paned.pack(fill=tk.BOTH, expand=True, padx=12, pady=10)

        # Left list
        left = tk.Frame(paned, bg=THEME["bg"])
        paned.add(left, minsize=280, width=320)

        tk.Label(left, text="已配置 API 接口（可无限添加 DeepSeek 多账号 / 兼容接口）", bg=THEME["bg"], fg=THEME["muted"], wraplength=290, justify=tk.LEFT).pack(anchor="w", pady=(0, 6))

        self.api_listbox = tk.Listbox(
            left,
            bg=THEME["input"],
            fg=THEME["fg"],
            selectbackground=THEME["select"],
            selectforeground="#ffffff",
            relief="flat",
            bd=4,
            exportselection=False,
        )
        self.api_listbox.pack(fill=tk.BOTH, expand=True)
        self.api_listbox.bind("<<ListboxSelect>>", self._on_api_select)

        lbtns = tk.Frame(left, bg=THEME["bg"])
        lbtns.pack(fill=tk.X, pady=(8, 0))
        ttk.Button(lbtns, text="➕ 新建", command=self._api_new).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(lbtns, text="📋 复制", command=self._api_duplicate).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(lbtns, text="🗑 删除", style="Danger.TButton", command=self._api_delete).pack(side=tk.LEFT)

        # Right form
        right = tk.Frame(paned, bg=THEME["card"], padx=16, pady=12)
        paned.add(right, minsize=500)
        right.columnconfigure(1, weight=1)

        def _entry_row(r: int, label: str, var: tk.StringVar, show: str = "") -> tk.Entry:
            tk.Label(right, text=label, bg=THEME["card"], fg=THEME["fg"], anchor="e").grid(row=r, column=0, sticky="e", padx=(0, 10), pady=5)
            e = tk.Entry(right, textvariable=var, bg=THEME["input"], fg=THEME["fg"], insertbackground=THEME["fg"], relief="flat", show=show)
            e.grid(row=r, column=1, sticky="ew", ipady=4, pady=5)
            return e

        self.api_name_var = tk.StringVar()
        self.api_url_var = tk.StringVar()
        self.api_key_var = tk.StringVar()
        self.api_model_var = tk.StringVar()
        self.api_temp_var = tk.StringVar(value="0.3")
        self.api_maxtok_var = tk.StringVar(value="1024")
        self.api_timeout_var = tk.StringVar(value="20")
        self.api_headers_var = tk.StringVar()
        self.api_failover_var = tk.BooleanVar(value=True)
        self.api_show_key = tk.BooleanVar(value=False)

        _entry_row(0, "配置名称：", self.api_name_var)
        _entry_row(1, "Base URL：", self.api_url_var)

        tk.Label(right, text="API Key：", bg=THEME["card"], fg=THEME["fg"], anchor="e").grid(row=2, column=0, sticky="e", padx=(0, 10), pady=5)
        key_box = tk.Frame(right, bg=THEME["card"])
        key_box.grid(row=2, column=1, sticky="ew", pady=5)
        self.api_key_entry = tk.Entry(key_box, textvariable=self.api_key_var, bg=THEME["input"], fg=THEME["fg"], insertbackground=THEME["fg"], relief="flat", show="*")
        self.api_key_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=4)
        tk.Checkbutton(
            key_box,
            text="显示",
            variable=self.api_show_key,
            command=lambda: self.api_key_entry.configure(show="" if self.api_show_key.get() else "*"),
            bg=THEME["card"],
            fg=THEME["muted"],
            selectcolor=THEME["input"],
            activebackground=THEME["card"],
        ).pack(side=tk.LEFT, padx=(6, 0))

        _entry_row(3, "模型名称 (Model)：", self.api_model_var)

        num_box = tk.Frame(right, bg=THEME["card"])
        num_box.grid(row=4, column=1, sticky="ew", pady=5)
        tk.Label(right, text="参数设置：", bg=THEME["card"], fg=THEME["fg"], anchor="e").grid(row=4, column=0, sticky="e", padx=(0, 10), pady=5)
        tk.Label(num_box, text="Temperature", bg=THEME["card"], fg=THEME["muted"]).pack(side=tk.LEFT)
        tk.Entry(num_box, textvariable=self.api_temp_var, width=6, bg=THEME["input"], fg=THEME["fg"], relief="flat").pack(side=tk.LEFT, padx=(4, 12), ipady=3)
        tk.Label(num_box, text="Max Tokens", bg=THEME["card"], fg=THEME["muted"]).pack(side=tk.LEFT)
        tk.Entry(num_box, textvariable=self.api_maxtok_var, width=7, bg=THEME["input"], fg=THEME["fg"], relief="flat").pack(side=tk.LEFT, padx=(4, 12), ipady=3)
        tk.Label(num_box, text="Timeout(秒)", bg=THEME["card"], fg=THEME["muted"]).pack(side=tk.LEFT)
        tk.Entry(num_box, textvariable=self.api_timeout_var, width=6, bg=THEME["input"], fg=THEME["fg"], relief="flat").pack(side=tk.LEFT, padx=(4, 0), ipady=3)

        _entry_row(5, "自定义 Headers JSON：", self.api_headers_var)

        tk.Label(right, text="自定义系统提示词：", bg=THEME["card"], fg=THEME["fg"], anchor="ne").grid(row=6, column=0, sticky="ne", padx=(0, 10), pady=5)
        self.api_sys_text = tk.Text(right, height=4, bg=THEME["input"], fg=THEME["fg"], insertbackground=THEME["fg"], relief="flat", wrap=tk.WORD)
        self.api_sys_text.grid(row=6, column=1, sticky="ew", pady=5)
        tk.Label(right, text="留空则使用默认游戏本地化提示词（可包含 {source} / {target} 占位符）", bg=THEME["card"], fg=THEME["muted"], font=("Microsoft YaHei UI", 8)).grid(row=7, column=1, sticky="w")

        tk.Checkbutton(
            right,
            text="允许作为自动故障转移 (Failover) 备用节点",
            variable=self.api_failover_var,
            bg=THEME["card"],
            fg=THEME["fg"],
            selectcolor=THEME["input"],
            activebackground=THEME["card"],
        ).grid(row=8, column=1, sticky="w", pady=(8, 4))

        action_box = tk.Frame(right, bg=THEME["card"])
        action_box.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(10, 6))
        ttk.Button(action_box, text="💾 保存当前配置", style="Accent.TButton", command=self._api_save).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(action_box, text="✅ 设为当前全局使用", command=self._api_set_active).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(action_box, text="🧪 测试连接", command=self._api_test).pack(side=tk.LEFT)

        # Global settings footer inside API tab
        sep = ttk.Separator(right, orient=tk.HORIZONTAL)
        sep.grid(row=10, column=0, columnspan=2, sticky="ew", pady=(14, 10))

        gset = tk.Frame(right, bg=THEME["card"])
        gset.grid(row=11, column=0, columnspan=2, sticky="ew")

        self.global_failover_var = tk.BooleanVar(value=bool(self.cfg.config.get("enable_failover", True)))
        tk.Checkbutton(
            gset,
            text="启用故障自动切换",
            variable=self.global_failover_var,
            command=self._save_global_opts,
            bg=THEME["card"],
            fg=THEME["fg"],
            selectcolor=THEME["input"],
            activebackground=THEME["card"],
        ).pack(side=tk.LEFT, padx=(0, 14))

        tk.Label(gset, text="上下文句数:", bg=THEME["card"], fg=THEME["muted"]).pack(side=tk.LEFT)
        self.ctx_win_var = tk.StringVar(value=str(self.cfg.config.get("context_window", 6)))
        tk.Entry(gset, textvariable=self.ctx_win_var, width=4, bg=THEME["input"], fg=THEME["fg"], relief="flat").pack(side=tk.LEFT, padx=(4, 14), ipady=2)

        tk.Label(gset, text="桥接端口:", bg=THEME["card"], fg=THEME["muted"]).pack(side=tk.LEFT)
        self.port_var = tk.StringVar(value=str(self.cfg.config.get("bridge_port", 18765)))
        tk.Entry(gset, textvariable=self.port_var, width=7, bg=THEME["input"], fg=THEME["fg"], relief="flat").pack(side=tk.LEFT, padx=(4, 10), ipady=2)

        ttk.Button(gset, text="应用全局选项", command=self._save_global_opts).pack(side=tk.LEFT)

    # ---------------- Tab 3: Live Monitor / Clipboard / Quick Test ----------------

    def _build_live_tab(self) -> None:
        ctrl = tk.Frame(self.tab_live, bg=THEME["panel"])
        ctrl.pack(fill=tk.X, padx=12, pady=(10, 6))

        self.clip_btn = ttk.Button(ctrl, text="📋 开启剪贴板实时监听 (通用模式)", style="Accent.TButton", command=self._toggle_clipboard)
        self.clip_btn.pack(side=tk.LEFT, padx=8, pady=8)

        lang_labels = [lbl for _, lbl in LANGUAGES]
        tk.Label(ctrl, text="源语言:", bg=THEME["panel"], fg=THEME["muted"]).pack(side=tk.LEFT, padx=(10, 2))
        self.clip_src_var = tk.StringVar(value=lang_display(self.cfg.config.get("clipboard_src", "auto")))
        ttk.Combobox(ctrl, textvariable=self.clip_src_var, values=lang_labels, width=16).pack(side=tk.LEFT)

        tk.Label(ctrl, text="→ 目标:", bg=THEME["panel"], fg=THEME["muted"]).pack(side=tk.LEFT, padx=(6, 2))
        self.clip_tgt_var = tk.StringVar(value=lang_display(self.cfg.config.get("clipboard_tgt", "zh-CN")))
        ttk.Combobox(ctrl, textvariable=self.clip_tgt_var, values=lang_labels[1:], width=16).pack(side=tk.LEFT)

        ttk.Button(ctrl, text="清空日志", command=self._clear_live_log).pack(side=tk.RIGHT, padx=8)

        # Manual Quick Translate Box
        test_card = tk.Frame(self.tab_live, bg=THEME["card"], padx=10, pady=8)
        test_card.pack(fill=tk.X, padx=12, pady=(0, 6))
        tk.Label(test_card, text="快速测试翻译（使用右上角当前选中的 API）：", bg=THEME["card"], fg=THEME["muted"]).pack(anchor="w")
        in_row = tk.Frame(test_card, bg=THEME["card"])
        in_row.pack(fill=tk.X, pady=(4, 0))
        self.quick_in = tk.Entry(in_row, bg=THEME["input"], fg=THEME["fg"], insertbackground=THEME["fg"], relief="flat")
        self.quick_in.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=5)
        self.quick_in.bind("<Return>", lambda _e: self._run_quick_translate())
        ttk.Button(in_row, text="立即翻译", style="Accent.TButton", command=self._run_quick_translate).pack(side=tk.LEFT, padx=(8, 0))

        self.live_log = scrolledtext.ScrolledText(
            self.tab_live,
            bg=THEME["input"],
            fg=THEME["fg"],
            insertbackground=THEME["fg"],
            relief="flat",
            wrap=tk.WORD,
            font=("Microsoft YaHei UI", 10),
        )
        self.live_log.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 10))
        self.live_log.tag_config("orig", foreground=THEME["muted"])
        self.live_log.tag_config("trans", foreground=THEME["success"], font=("Microsoft YaHei UI", 10, "bold"))
        self.live_log.tag_config("meta", foreground=THEME["accent"])
        self.live_log.tag_config("warn", foreground=THEME["warning"])

    # ---------------- Tab 4: Glossary & Ren'Py Static Batch ----------------

    def _build_glossary_tab(self) -> None:
        top = tk.Frame(self.tab_glossary, bg=THEME["bg"])
        top.pack(fill=tk.BOTH, expand=True, padx=12, pady=10)

        # Left: Per-game glossary
        left = tk.Frame(top, bg=THEME["card"], padx=12, pady=10)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6))

        tk.Label(left, text="📖 游戏专属术语表（每行一条：原文 = 译文）", bg=THEME["card"], fg=THEME["accent"], font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w")
        g_row = tk.Frame(left, bg=THEME["card"])
        g_row.pack(fill=tk.X, pady=6)
        tk.Label(g_row, text="选择游戏:", bg=THEME["card"], fg=THEME["fg"]).pack(side=tk.LEFT)
        self.glos_game_var = tk.StringVar()
        self.glos_game_combo = ttk.Combobox(g_row, textvariable=self.glos_game_var, state="readonly", width=28)
        self.glos_game_combo.pack(side=tk.LEFT, padx=6)
        self.glos_game_combo.bind("<<ComboboxSelected>>", self._load_glossary_text)
        ttk.Button(g_row, text="💾 保存术语表", style="Accent.TButton", command=self._save_glossary_text).pack(side=tk.RIGHT)

        self.glos_text = scrolledtext.ScrolledText(
            left,
            bg=THEME["input"],
            fg=THEME["fg"],
            insertbackground=THEME["fg"],
            relief="flat",
            wrap=tk.WORD,
            height=18,
        )
        self.glos_text.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
        tk.Label(left, text="示例：Elderwood = 艾尔德森林  /  Senpai = 前辈（# 开头为注释）", bg=THEME["card"], fg=THEME["muted"], font=("Microsoft YaHei UI", 8)).pack(anchor="w", pady=(4, 0))

        # Right: Ren'Py static tl/<lang>/ batch translator
        right = tk.Frame(top, bg=THEME["card"], padx=12, pady=10)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0))

        tk.Label(right, text="📦 Ren'Py 离线批量翻译 (tl/<lang>/ 目录)", bg=THEME["card"], fg=THEME["accent"], font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w")
        tk.Label(right, text="适合先用 Ren'Py SDK 生成 tl 目录后制作永久汉化补丁，自动备份 .ai_bak 并支持断点续翻。", bg=THEME["card"], fg=THEME["muted"], wraplength=420, justify=tk.LEFT).pack(anchor="w", pady=(4, 8))

        tl_row = tk.Frame(right, bg=THEME["card"])
        tl_row.pack(fill=tk.X, pady=4)
        self.tl_dir_var = tk.StringVar()
        tk.Entry(tl_row, textvariable=self.tl_dir_var, bg=THEME["input"], fg=THEME["fg"], relief="flat").pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=4)
        ttk.Button(tl_row, text="选 tl 目录", command=self._browse_tl_dir).pack(side=tk.LEFT, padx=(6, 0))

        opt_row = tk.Frame(right, bg=THEME["card"])
        opt_row.pack(fill=tk.X, pady=6)
        lang_labels = [lbl for _, lbl in LANGUAGES]
        tk.Label(opt_row, text="源:", bg=THEME["card"], fg=THEME["fg"]).pack(side=tk.LEFT)
        self.batch_src_var = tk.StringVar(value=lang_display("en"))
        ttk.Combobox(opt_row, textvariable=self.batch_src_var, values=lang_labels, width=13).pack(side=tk.LEFT, padx=(2, 8))
        tk.Label(opt_row, text="目标:", bg=THEME["card"], fg=THEME["fg"]).pack(side=tk.LEFT)
        self.batch_tgt_var = tk.StringVar(value=lang_display("zh-CN"))
        ttk.Combobox(opt_row, textvariable=self.batch_tgt_var, values=lang_labels[1:], width=13).pack(side=tk.LEFT, padx=(2, 8))
        tk.Label(opt_row, text="并发:", bg=THEME["card"], fg=THEME["fg"]).pack(side=tk.LEFT)
        self.batch_workers_var = tk.StringVar(value="4")
        ttk.Combobox(opt_row, textvariable=self.batch_workers_var, values=["1", "2", "3", "4", "6", "8"], width=3, state="readonly").pack(side=tk.LEFT, padx=2)

        btn_row = tk.Frame(right, bg=THEME["card"])
        btn_row.pack(fill=tk.X, pady=6)
        self.batch_start_btn = ttk.Button(btn_row, text="▶ 开始批量翻译", style="Accent.TButton", command=self._start_batch_tl)
        self.batch_start_btn.pack(side=tk.LEFT, padx=(0, 6))
        self.batch_stop_btn = ttk.Button(btn_row, text="⏹ 停止", style="Danger.TButton", command=self._stop_batch_tl)
        self.batch_stop_btn.pack(side=tk.LEFT)

        self.batch_progress = ttk.Progressbar(right, mode="determinate")
        self.batch_progress.pack(fill=tk.X, pady=(6, 4))
        self.batch_status_lbl = tk.Label(right, text="就绪", bg=THEME["card"], fg=THEME["muted"], anchor="w")
        self.batch_status_lbl.pack(fill=tk.X)

        self.batch_log = scrolledtext.ScrolledText(
            right,
            bg=THEME["input"],
            fg=THEME["fg"],
            relief="flat",
            wrap=tk.WORD,
            height=10,
        )
        self.batch_log.pack(fill=tk.BOTH, expand=True, pady=(6, 0))

    # ---------------- Tab 5: Guide ----------------

    def _build_guide_tab(self) -> None:
        guide = scrolledtext.ScrolledText(
            self.tab_guide,
            bg=THEME["input"],
            fg=THEME["fg"],
            relief="flat",
            wrap=tk.WORD,
            font=("Microsoft YaHei UI", 10),
            padx=16,
            pady=14,
        )
        guide.pack(fill=tk.BOTH, expand=True, padx=12, pady=10)
        port = self.cfg.config.get("bridge_port", 18765)
        content = f"""【快速上手 — 3 步开始翻译】

1. 配置 DeepSeek API（可添加多个 Key 随时切换）
   - 打开「🔑 API 管理与切换」标签页。
   - 选中「DeepSeek Chat (官方)」，填入你的 API Key（如 sk-...），点击「保存当前配置」与「测试连接」。
   - 若有多个 DeepSeek 账号、硅基流动、OpenRouter 或本地 Ollama，可点击「复制」或「新建」分别保存。
   - 在程序右上角下拉框即可【实时切换 API】，游戏无需重启，下一句台词即刻生效。

2. 添加游戏并一键挂载
   - 切换到「🎮 游戏库」→「添加游戏」→ 选择游戏根目录，工具会自动识别引擎与启动程序。
   - Ren'Py 游戏：点击「🚀 挂载并启动游戏」，会在 game/ 下放入可逆补丁 zz_ai_bridge.rpy。
     * 强烈建议欧美 Ren'Py 游戏在编辑窗口选择一份中文字体 (.ttf/.otf)，避免中文显示为 □□□。
     * 游戏内按 【Alt + T】 可随时切换原文 / AI 译文。
     * 点击「↩️ 卸载还原」会彻底删除补丁、.rpyc 缓存及拷贝的字体，不影响原存档。
   - RPG Maker MV / MZ 游戏：点击「🚀 挂载并启动游戏」会自动备份 plugins.js 并加载桥接插件，同样支持 Alt + T 切换与一键还原。

3. 其他引擎游戏（Unity / Godot / KiriKiri / Tyrano / UE4 / UE5）
   - 方式 A（万能悬浮窗 + 剪贴板监听）：打开「📡 实时监视 / 剪贴板」，开启剪贴板监听并打开「悬浮字幕窗」。
     搭配 Textractor、LunaTranslator、截图 OCR 或手动复制台词，即可实时调用 DeepSeek 翻译并置顶显示。
   - 方式 B（Unity XUnity.AutoTranslator 桥接）：将 XUnity 的自定义 HTTP 翻译端点指向：
     http://127.0.0.1:{port}/api/translate?from=en&to=zh-CN&text={{text}}
     本工具同样支持你在界面内热切换 DeepSeek / 其他模型并复用 SQLite 缓存。

【数据存储位置】
- 所有配置与缓存保存在本脚本同级 data/ 目录下：
  * data/config.json  (API 配置、端口、全局选项)
  * data/games.json   (多游戏列表与术语表)
  * data/cache.db     (SQLite 译文持久化缓存)

"""
        guide.insert("1.0", content)
        guide.configure(state=tk.DISABLED)

    # ---------------- Status Bar ----------------

    def _build_statusbar(self) -> None:
        bar = tk.Frame(self.root, bg=THEME["panel"], height=28)
        bar.pack(fill=tk.X, side=tk.BOTTOM)

        self.status_lbl = tk.Label(bar, text="就绪", bg=THEME["panel"], fg=THEME["muted"], anchor="w")
        self.status_lbl.pack(side=tk.LEFT, padx=12)

        self.stats_lbl = tk.Label(
            bar,
            text="缓存命中: 0 | API调用: 0 | Tokens: 0+0 | 错误: 0",
            bg=THEME["panel"],
            fg=THEME["accent"],
            anchor="e",
        )
        self.stats_lbl.pack(side=tk.RIGHT, padx=12)

    # ---------------- UI Event Queue & Polling ----------------

    def _on_translator_event(self, payload: Dict[str, Any]) -> None:
        self.ui_queue.put(payload)

    def _log(self, message: str, level: str = "meta") -> None:
        self.ui_queue.put({"type": "log", "level": level, "message": message})

    def _poll_ui_queue(self) -> None:
        try:
            while True:
                ev = self.ui_queue.get_nowait()
                etype = ev.get("type")
                if etype == "translation":
                    self._append_translation_log(ev)
                    self.overlay.update_text(ev["orig"], ev["trans"])
                elif etype == "log":
                    lvl = ev.get("level", "meta")
                    msg = ev.get("message", "")
                    self.live_log.insert(tk.END, f"[{time.strftime('%H:%M:%S')}] {msg}\n", lvl)
                    self.live_log.see(tk.END)
                    self.status_lbl.configure(text=msg[:120])
                elif etype == "api_test_done":
                    ok, msg = ev["ok"], ev["msg"]
                    if ok:
                        messagebox.showinfo("API 测试成功", msg, parent=self.root)
                    else:
                        messagebox.showerror("API 测试失败", msg, parent=self.root)
                elif etype == "batch_progress":
                    done, total, msg = ev["done"], ev["total"], ev["msg"]
                    if total > 0:
                        self.batch_progress.configure(maximum=total, value=done)
                    self.batch_status_lbl.configure(text=msg)
                    if done % 10 == 0 or done == total or "出错" in msg:
                        self.batch_log.insert(tk.END, msg + "\n")
                        self.batch_log.see(tk.END)
                elif etype == "batch_done":
                    self.batch_start_btn.configure(state=tk.NORMAL)
                    self.batch_status_lbl.configure(text=ev["msg"])
                    self.batch_log.insert(tk.END, ev["msg"] + "\n")
                    self.batch_log.see(tk.END)
                    self._refresh_games_tree()
        except queue.Empty:
            pass

        st = self.translator.stats
        self.stats_lbl.configure(
            text=(
                f"缓存命中: {st['cache_hits']} | API调用: {st['api_calls']} | "
                f"Tokens: {st['prompt_tokens']}+{st['completion_tokens']} | "
                f"最近耗时: {st['last_latency_ms']}ms | 错误: {st['errors']}"
            )
        )
        self.root.after(120, self._poll_ui_queue)

    def _append_translation_log(self, ev: Dict[str, Any]) -> None:
        tag = "缓存" if ev.get("cached") else f"{ev.get('latency_ms', 0)}ms"
        header = f"[{time.strftime('%H:%M:%S')}] [{ev.get('game_name','')}] [{ev.get('api','')}] ({tag})\n"
        self.live_log.insert(tk.END, header, "meta")
        self.live_log.insert(tk.END, f"  原: {ev['orig']}\n", "orig")
        self.live_log.insert(tk.END, f"  译: {ev['trans']}\n\n", "trans")
        self.live_log.see(tk.END)

        # Keep log bounded
        line_count = int(self.live_log.index("end-1c").split(".")[0])
        if line_count > 1200:
            self.live_log.delete("1.0", "300.0")

    # ---------------- Bridge Control ----------------

    def _start_bridge(self, silent: bool = False) -> None:
        port = int(self.cfg.config.get("bridge_port", 18765))
        try:
            self.bridge.start(port)
            self.bridge_btn.configure(text=f"桥接运行中 :{port}")
        except OSError as exc:
            self._log(f"端口 {port} 启动失败: {exc}", "warn")
            if not silent:
                messagebox.showerror("启动失败", f"无法监听端口 {port}：\n{exc}\n可在「API 管理」修改端口。", parent=self.root)

    def _toggle_bridge(self) -> None:
        if self.bridge.running:
            self.bridge.stop()
            self.bridge_btn.configure(text="启动桥接")
        else:
            self._start_bridge()

    def _toggle_overlay(self) -> None:
        if self.overlay.winfo_viewable():
            self.overlay.withdraw()
        else:
            self.overlay.deiconify()
            self.overlay.lift()

    # ---------------- Global API Switching ----------------

    def _refresh_global_api_combo(self) -> None:
        profiles = self.cfg.get_profiles()
        self._global_api_map = {f"{p['name']} [{p['model']}]": p["id"] for p in profiles}
        labels = list(self._global_api_map.keys())
        self.global_api_combo.configure(values=labels)
        active = self.cfg.get_active_profile()
        if active:
            cur_label = f"{active['name']} [{active['model']}]"
            if cur_label in labels:
                self.global_api_var.set(cur_label)

    def _on_global_api_switch(self, _event: tk.Event) -> None:
        label = self.global_api_var.get()
        pid = self._global_api_map.get(label)
        if pid:
            self.cfg.set_active_api(pid)
            self._refresh_api_list()
            self._log(f"已实时切换全局 API 为: {label}")

    # ---------------- Games Library Actions ----------------

    def _selected_game(self) -> Optional[Dict[str, Any]]:
        sel = self.games_tree.selection()
        if not sel:
            return None
        return self.cfg.get_game(sel[0])

    def _refresh_games_tree(self) -> None:
        selected = self.games_tree.selection()
        prev_id = selected[0] if selected else None
        for item in self.games_tree.get_children():
            self.games_tree.delete(item)

        profiles_map = {p["id"]: p["name"] for p in self.cfg.get_profiles()}
        for g in self.cfg.get_games():
            eng = g.get("engine", "generic")
            pdir = Path(g.get("path", ""))
            if eng == "renpy":
                patch_str = "已挂载" if is_renpy_patched(pdir) else "未挂载"
            elif eng == "rpgmaker":
                patch_str = "已挂载" if is_rpgmaker_patched(pdir) else "未挂载"
            else:
                patch_str = "剪贴板/HTTP"

            api_id = g.get("api_id", "__global__")
            api_str = "跟随全局切换" if api_id == "__global__" else profiles_map.get(api_id, "未知(已删除)")
            langs = f"{g.get('source_lang', 'auto')} → {g.get('target_lang', 'zh-CN')}"
            cnt = self.cache.count(g["id"])
            self.games_tree.insert("", tk.END, iid=g["id"], values=(g["name"], eng, langs, api_str, patch_str, cnt))

        if prev_id and self.games_tree.exists(prev_id):
            self.games_tree.selection_set(prev_id)

    def _add_game(self) -> None:
        def _on_save(game: Dict[str, Any]) -> None:
            self.cfg.upsert_game(game)
            self._refresh_games_tree()
            self._refresh_glossary_game_combo()
            self._log(f"已添加游戏: {game['name']} ({game['engine']})")

        GameDialog(self.root, self.cfg, None, _on_save)

    def _edit_game(self) -> None:
        g = self._selected_game()
        if not g:
            messagebox.showinfo("提示", "请先选择一款游戏。", parent=self.root)
            return

        def _on_save(game: Dict[str, Any]) -> None:
            self.cfg.upsert_game(game)
            self._refresh_games_tree()
            self._refresh_glossary_game_combo()
            self._log(f"已更新游戏配置: {game['name']}")

        GameDialog(self.root, self.cfg, g, _on_save)

    def _delete_game(self) -> None:
        g = self._selected_game()
        if not g:
            return
        if not messagebox.askyesno("确认删除", f"确定从列表移除「{g['name']}」？（不会删除游戏本体文件）", parent=self.root):
            return
        self.cfg.delete_game(g["id"])
        self._refresh_games_tree()
        self._refresh_glossary_game_combo()

    def _inject_only(self) -> Optional[Dict[str, Any]]:
        g = self._selected_game()
        if not g:
            messagebox.showinfo("提示", "请先选择一款游戏。", parent=self.root)
            return None
        if not self.bridge.running:
            self._start_bridge(silent=True)
        port = self.bridge.port
        try:
            if g["engine"] == "renpy":
                msg = PatchManager.inject_renpy(g, port)
            elif g["engine"] == "rpgmaker":
                msg = PatchManager.inject_rpgmaker(g, port)
            else:
                msg = "通用引擎无需修改游戏文件。\n请开启「剪贴板监听」或将 XUnity 指向本地 HTTP 桥接端口。"
            self._refresh_games_tree()
            self._log(msg)
            messagebox.showinfo("完成", msg, parent=self.root)
            return g
        except Exception as exc:
            messagebox.showerror("挂载失败", str(exc), parent=self.root)
            return None

    def _inject_and_launch(self) -> None:
        g = self._inject_only()
        if not g:
            return
        exe = (g.get("exe") or "").strip()
        if not exe or not Path(exe).exists():
            messagebox.showinfo("提示", "未配置有效的游戏启动程序，请手动启动游戏。", parent=self.root)
            return
        try:
            if sys.platform == "darwin" and exe.endswith(".app"):
                subprocess.Popen(["open", exe])
            else:
                subprocess.Popen([exe], cwd=str(Path(exe).parent))
            self._log(f"已启动游戏: {exe}")
        except Exception as exc:
            messagebox.showerror("启动失败", str(exc), parent=self.root)

    def _remove_patch(self) -> None:
        g = self._selected_game()
        if not g:
            messagebox.showinfo("提示", "请先选择一款游戏。", parent=self.root)
            return
        try:
            if g["engine"] == "renpy":
                msg = PatchManager.remove_renpy(g)
            elif g["engine"] == "rpgmaker":
                msg = PatchManager.remove_rpgmaker(g)
            else:
                msg = "通用引擎未写入任何补丁文件。"
            self._refresh_games_tree()
            self._log(msg)
            messagebox.showinfo("卸载完成", msg, parent=self.root)
        except Exception as exc:
            messagebox.showerror("卸载失败", str(exc), parent=self.root)

    def _open_game_dir(self) -> None:
        g = self._selected_game()
        if not g:
            return
        p = g["path"]
        if sys.platform == "win32":
            os.startfile(p)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", p])
        else:
            subprocess.Popen(["xdg-open", p])

    def _export_game_cache(self) -> None:
        g = self._selected_game()
        if not g:
            return
        out = filedialog.asksaveasfilename(
            title="导出译文缓存",
            defaultextension=".json",
            initialfile=f"{g['name']}_translations.json",
            filetypes=[("JSON", "*.json")],
        )
        if not out:
            return
        cnt = self.cache.export_json(g["id"], Path(out))
        messagebox.showinfo("导出成功", f"已导出 {cnt} 条译文到:\n{out}", parent=self.root)

    def _clear_game_cache(self) -> None:
        g = self._selected_game()
        if not g:
            return
        if not messagebox.askyesno("确认清空", f"确定清空「{g['name']}」的所有缓存译文？", parent=self.root):
            return
        cnt = self.cache.clear(g["id"])
        self._refresh_games_tree()
        messagebox.showinfo("已清空", f"共删除 {cnt} 条缓存。", parent=self.root)

    # ---------------- API Profile Manager ----------------

    def _refresh_api_list(self) -> None:
        profiles = self.cfg.get_profiles()
        active_id = self.cfg.config.get("active_api_id")
        self._api_list_ids = [p["id"] for p in profiles]
        self.api_listbox.delete(0, tk.END)
        select_idx = 0
        for idx, p in enumerate(profiles):
            mark = "★ " if p["id"] == active_id else "   "
            key_hint = "✓Key" if (p.get("api_key", "").strip() or "127.0.0.1" in p.get("base_url", "")) else "无Key"
            self.api_listbox.insert(tk.END, f"{mark}{p['name']}  ({key_hint})")
            if p["id"] == (self._selected_api_id or active_id):
                select_idx = idx
        if profiles:
            self.api_listbox.selection_clear(0, tk.END)
            self.api_listbox.selection_set(select_idx)
            self._selected_api_id = profiles[select_idx]["id"]
            self._load_api_to_form(profiles[select_idx])

    def _load_api_to_form(self, p: Dict[str, Any]) -> None:
        self.api_name_var.set(p.get("name", ""))
        self.api_url_var.set(p.get("base_url", ""))
        self.api_key_var.set(p.get("api_key", ""))
        self.api_model_var.set(p.get("model", ""))
        self.api_temp_var.set(str(p.get("temperature", 0.3)))
        self.api_maxtok_var.set(str(p.get("max_tokens", 1024)))
        self.api_timeout_var.set(str(p.get("timeout", 20)))
        self.api_headers_var.set(p.get("extra_headers", ""))
        self.api_failover_var.set(bool(p.get("allow_failover", True)))
        self.api_sys_text.delete("1.0", tk.END)
        self.api_sys_text.insert("1.0", p.get("system_prompt", ""))

    def _read_api_from_form(self, profile_id: str) -> Dict[str, Any]:
        return {
            "id": profile_id,
            "name": self.api_name_var.get().strip() or "未命名 API",
            "base_url": self.api_url_var.get().strip() or "https://api.deepseek.com/v1",
            "api_key": self.api_key_var.get().strip(),
            "model": self.api_model_var.get().strip() or "deepseek-chat",
            "temperature": float(self.api_temp_var.get() or 0.3),
            "max_tokens": int(self.api_maxtok_var.get() or 1024),
            "timeout": int(self.api_timeout_var.get() or 20),
            "extra_headers": self.api_headers_var.get().strip(),
            "allow_failover": bool(self.api_failover_var.get()),
            "system_prompt": self.api_sys_text.get("1.0", tk.END).strip(),
        }

    def _on_api_select(self, _event: tk.Event) -> None:
        sel = self.api_listbox.curselection()
        if not sel:
            return
        pid = self._api_list_ids[sel[0]]
        self._selected_api_id = pid
        p = self.cfg.get_profile(pid)
        if p:
            self._load_api_to_form(p)

    def _api_save(self) -> None:
        if not self._selected_api_id:
            return
        try:
            prof = self._read_api_from_form(self._selected_api_id)
        except ValueError as exc:
            messagebox.showwarning("参数错误", f"数字参数格式有误: {exc}", parent=self.root)
            return
        self.cfg.upsert_profile(prof)
        self._refresh_api_list()
        self._refresh_global_api_combo()
        self._refresh_games_tree()
        self._log(f"已保存 API 配置: {prof['name']}")

    def _api_new(self) -> None:
        pid = "api_" + uuid.uuid4().hex[:8]
        prof = {
            "id": pid,
            "name": "新 DeepSeek / 兼容 API",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "",
            "model": "deepseek-chat",
            "temperature": 0.3,
            "max_tokens": 1024,
            "timeout": 20,
            "extra_headers": "",
            "allow_failover": True,
            "system_prompt": "",
        }
        self.cfg.upsert_profile(prof)
        self._selected_api_id = pid
        self._refresh_api_list()
        self._refresh_global_api_combo()

    def _api_duplicate(self) -> None:
        if not self._selected_api_id:
            return
        src = self.cfg.get_profile(self._selected_api_id)
        if not src:
            return
        pid = "api_" + uuid.uuid4().hex[:8]
        src["id"] = pid
        src["name"] = src["name"] + " (副本)"
        self.cfg.upsert_profile(src)
        self._selected_api_id = pid
        self._refresh_api_list()
        self._refresh_global_api_combo()

    def _api_delete(self) -> None:
        if not self._selected_api_id:
            return
        if not messagebox.askyesno("确认删除", "确定删除当前选中的 API 配置？", parent=self.root):
            return
        if not self.cfg.delete_profile(self._selected_api_id):
            messagebox.showwarning("提示", "至少保留一个 API 配置。", parent=self.root)
            return
        self._selected_api_id = self.cfg.config.get("active_api_id")
        self._refresh_api_list()
        self._refresh_global_api_combo()
        self._refresh_games_tree()

    def _api_set_active(self) -> None:
        if not self._selected_api_id:
            return
        self._api_save()
        self.cfg.set_active_api(self._selected_api_id)
        self._refresh_api_list()
        self._refresh_global_api_combo()
        self._log("已切换当前全局默认 API。")

    def _api_test(self) -> None:
        if not self._selected_api_id:
            return
        try:
            prof = self._read_api_from_form(self._selected_api_id)
        except ValueError as exc:
            messagebox.showwarning("参数错误", str(exc), parent=self.root)
            return

        self._log(f"正在测试 API: {prof['name']} ({prof['model']})...")

        def _worker() -> None:
            ok, msg = self.translator.test_profile(prof)
            self.ui_queue.put({"type": "api_test_done", "ok": ok, "msg": msg})

        threading.Thread(target=_worker, daemon=True).start()

    def _save_global_opts(self) -> None:
        try:
            ctx = max(0, min(20, int(self.ctx_win_var.get())))
            port = max(1024, min(65535, int(self.port_var.get())))
        except ValueError:
            messagebox.showwarning("提示", "上下文句数和端口必须是整数。", parent=self.root)
            return
        old_port = self.cfg.config.get("bridge_port")
        self.cfg.config["enable_failover"] = bool(self.global_failover_var.get())
        self.cfg.config["context_window"] = ctx
        self.cfg.config["bridge_port"] = port
        self.cfg.save_config()
        if port != old_port and self.bridge.running:
            self._start_bridge()
        self._log(f"全局选项已保存（自动故障转移={self.global_failover_var.get()}, 上下文={ctx}, 端口={port}）")

    # ---------------- Clipboard Monitor & Quick Translate ----------------

    def _toggle_clipboard(self) -> None:
        self.clipboard_enabled = not self.clipboard_enabled
        if self.clipboard_enabled:
            try:
                self._last_clipboard = self.root.clipboard_get()
            except Exception:
                self._last_clipboard = ""
            self.clip_btn.configure(text="⏹ 停止剪贴板实时监听")
            self._log("已开启剪贴板监听，复制任意台词或配合 Textractor/OCR 即可自动翻译。")
            if not self.overlay.winfo_viewable():
                self.overlay.deiconify()
        else:
            self.clip_btn.configure(text="📋 开启剪贴板实时监听 (通用模式)")
            self._log("已停止剪贴板监听。")

    def _poll_clipboard(self) -> None:
        if self.clipboard_enabled:
            try:
                cur = self.root.clipboard_get()
            except Exception:
                cur = ""
            if cur and cur != self._last_clipboard:
                self._last_clipboard = cur
                src = lang_code_from_display(self.clip_src_var.get())
                tgt = lang_code_from_display(self.clip_tgt_var.get())
                self.cfg.config["clipboard_src"] = src
                self.cfg.config["clipboard_tgt"] = tgt
                self.cfg.save_config()
                threading.Thread(
                    target=self._async_translate_generic,
                    args=(cur, src, tgt, True),
                    daemon=True,
                ).start()
        self.root.after(350, self._poll_clipboard)

    def _async_translate_generic(self, text: str, src: str, tgt: str, use_cache: bool) -> None:
        try:
            self.translator.translate(
                text=text,
                game_id="global",
                source_lang=src,
                target_lang=tgt,
                engine="generic",
                use_cache=use_cache,
            )
        except Exception as exc:
            self._log(f"翻译失败: {exc}", "warn")

    def _run_quick_translate(self) -> None:
        txt = self.quick_in.get().strip()
        if not txt:
            return
        src = lang_code_from_display(self.clip_src_var.get())
        tgt = lang_code_from_display(self.clip_tgt_var.get())
        threading.Thread(
            target=self._async_translate_generic,
            args=(txt, src, tgt, False),
            daemon=True,
        ).start()

    def _manual_retranslate_from_overlay(self, orig_text: str) -> None:
        src = lang_code_from_display(self.clip_src_var.get())
        tgt = lang_code_from_display(self.clip_tgt_var.get())
        threading.Thread(
            target=self._async_translate_generic,
            args=(orig_text, src, tgt, False),
            daemon=True,
        ).start()

    def _clear_live_log(self) -> None:
        self.live_log.delete("1.0", tk.END)

    # ---------------- Glossary & Ren'Py Static Batch ----------------

    def _refresh_glossary_game_combo(self) -> None:
        games = self.cfg.get_games()
        self._glos_map = {g["name"]: g["id"] for g in games}
        labels = list(self._glos_map.keys())
        self.glos_game_combo.configure(values=labels)
        if labels and self.glos_game_var.get() not in labels:
            self.glos_game_var.set(labels[0])
            self._load_glossary_text()

    def _load_glossary_text(self, _event: Optional[tk.Event] = None) -> None:
        gid = self._glos_map.get(self.glos_game_var.get())
        self.glos_text.delete("1.0", tk.END)
        if not gid:
            return
        g = self.cfg.get_game(gid)
        if g:
            self.glos_text.insert("1.0", g.get("glossary", ""))

    def _save_glossary_text(self) -> None:
        gid = self._glos_map.get(self.glos_game_var.get())
        if not gid:
            messagebox.showinfo("提示", "请先在游戏库添加并选择一款游戏。", parent=self.root)
            return
        g = self.cfg.get_game(gid)
        if not g:
            return
        g["glossary"] = self.glos_text.get("1.0", tk.END).strip()
        self.cfg.upsert_game(g)
        self._log(f"已保存「{g['name']}」的专属术语表。")
        messagebox.showinfo("保存成功", "术语表已保存，实时翻译将自动应用命中词条。", parent=self.root)

    def _browse_tl_dir(self) -> None:
        d = filedialog.askdirectory(title="选择 Ren'Py tl/<语言> 目录")
        if d:
            self.tl_dir_var.set(d)

    def _start_batch_tl(self) -> None:
        d = self.tl_dir_var.get().strip()
        if not d or not Path(d).is_dir():
            messagebox.showwarning("提示", "请选择有效的 tl/<语言> 目录。", parent=self.root)
            return
        src = lang_code_from_display(self.batch_src_var.get())
        tgt = lang_code_from_display(self.batch_tgt_var.get())
        workers = int(self.batch_workers_var.get() or 4)
        gid = self._glos_map.get(self.glos_game_var.get(), "global")

        self._batch_stop.clear()
        self.batch_start_btn.configure(state=tk.DISABLED)
        self.batch_progress.configure(value=0)
        self.batch_log.delete("1.0", tk.END)
        self.batch_log.insert(tk.END, f"开始扫描并批量翻译: {d}\n")

        def _worker() -> None:
            try:
                ok_cnt, err_cnt = translate_renpy_tl_folder(
                    tl_dir=Path(d),
                    translator=self.translator,
                    game_id=gid,
                    src_lang=src,
                    tgt_lang=tgt,
                    max_workers=workers,
                    stop_event=self._batch_stop,
                    progress_cb=lambda done, total, msg: self.ui_queue.put(
                        {"type": "batch_progress", "done": done, "total": total, "msg": msg}
                    ),
                )
                status = "已停止" if self._batch_stop.is_set() else "全部完成"
                self.ui_queue.put(
                    {"type": "batch_done", "msg": f"{status}：成功写入 {ok_cnt} 条，失败 {err_cnt} 条。"}
                )
            except Exception as exc:
                self.ui_queue.put({"type": "batch_done", "msg": f"批量翻译中断：{exc}"})

        threading.Thread(target=_worker, daemon=True).start()

    def _stop_batch_tl(self) -> None:
        self._batch_stop.set()
        self.batch_status_lbl.configure(text="正在停止，等待当前请求完成...")

    # ---------------- Shutdown ----------------

    def _on_close(self) -> None:
        self._batch_stop.set()
        self.bridge.stop()
        self.root.destroy()


# ---------------------------------------------------------------------------
# Entry Point
# ---------------------------------------------------------------------------

def main() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    TranslatorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()