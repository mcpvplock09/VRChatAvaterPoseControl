"""External language packs with pure-English fallbacks."""

from __future__ import annotations

import json
import locale
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from minito_oscpose.paths import get_application_base_dir


class Translator:
    def __init__(self, language: str = "auto", lang_dir: Optional[Path] = None) -> None:
        self.lang_dir = lang_dir or (get_application_base_dir() / "lang")
        self._catalogues: Dict[str, Dict[str, str]] = {}
        self.language = "auto"
        self.set_language(language)

    @staticmethod
    def normalize_language(language: str) -> str:
        value = str(language or "auto").strip().replace("-", "_")
        low = value.lower()
        if low in ("", "auto"):
            return "auto"
        if low.startswith("zh"):
            return "zh_TW"
        if low.startswith("en"):
            return "en_US"
        return value if value in ("zh_TW", "en_US") else "auto"

    @staticmethod
    def detect_system_language() -> str:
        candidates = [
            os.environ.get("LANGUAGE", ""),
            os.environ.get("LC_ALL", ""),
            os.environ.get("LC_MESSAGES", ""),
            os.environ.get("LANG", ""),
        ]
        try:
            candidates.append(str(locale.getlocale()[0] or ""))
        except (TypeError, ValueError):
            pass
        for candidate in candidates:
            low = str(candidate or "").lower()
            if low.startswith("zh"):
                return "zh_TW"
            if low.startswith("en"):
                return "en_US"
        return "zh_TW"

    def set_language(self, language: str) -> None:
        self.language = self.normalize_language(language)

    @property
    def effective_language(self) -> str:
        if self.language == "auto":
            return self.detect_system_language()
        return self.language

    def language_label(self, code: str) -> str:
        normalized = self.normalize_language(code)
        if normalized == "auto":
            labels = {"zh_TW": "自動（繁體中文）", "en_US": "Auto (English)"}
            return labels.get(self.effective_language, "Auto")
        catalogue = self._catalogue(normalized)
        return catalogue.get("meta.lang_name", normalized)

    def available_languages(self) -> List[Tuple[str, str]]:
        result: List[Tuple[str, str]] = []
        for code in ("zh_TW", "en_US"):
            path = self.lang_dir / f"{code}.json"
            if path.is_file():
                result.append((code, self.language_label(code)))
        return result

    def _catalogue(self, code: str) -> Dict[str, str]:
        if code not in self._catalogues:
            path = self.lang_dir / f"{code}.json"
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                self._catalogues[code] = {str(k): str(v) for k, v in raw.items()}
            except (OSError, ValueError, json.JSONDecodeError):
                self._catalogues[code] = {}
        return self._catalogues[code]

    def tr(self, key: str, default_en: str, **kwargs: object) -> str:
        for code in (self.effective_language, "en_US"):
            text = self._catalogue(code).get(key)
            if text:
                try:
                    return str(text).format(**kwargs)
                except (KeyError, IndexError, ValueError):
                    return str(text)
        try:
            return str(default_en).format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return str(default_en)


def tr(key: str, default_en: str, **kwargs: object) -> str:
    return get_default_translator().tr(key, default_en, **kwargs)


_default_translator: Optional[Translator] = None


def get_default_translator() -> Translator:
    global _default_translator
    if _default_translator is None:
        _default_translator = Translator()
    return _default_translator


def set_default_language(language: str) -> None:
    get_default_translator().set_language(language)

