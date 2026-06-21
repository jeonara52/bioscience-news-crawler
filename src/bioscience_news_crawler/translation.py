from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .config import REQUEST_TIMEOUT_SECONDS
from .normalize import normalize_text


@dataclass(frozen=True)
class TranslationConfig:
    provider: str
    api_key: str | None = None
    model: str | None = None
    endpoint: str | None = None


def load_translation_config(env_path: str | Path = ".env") -> TranslationConfig:
    env = load_env_file(env_path)
    return TranslationConfig(
        provider=get_config_value("BIOSCIENCE_TRANSLATION_PROVIDER", env, "none").strip().lower(),
        api_key=get_config_value("BIOSCIENCE_TRANSLATION_API_KEY", env),
        model=get_config_value("BIOSCIENCE_TRANSLATION_MODEL", env),
        endpoint=get_config_value("BIOSCIENCE_TRANSLATION_ENDPOINT", env),
    )


def get_config_value(name: str, env_file: dict[str, str], default: str | None = None) -> str | None:
    value = os.getenv(name)
    if value is not None:
        return value
    return env_file.get(name, default)


def load_env_file(path: str | Path) -> dict[str, str]:
    env_path = Path(path)
    if not env_path.exists():
        return {}
    values: dict[str, str] = {}
    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def translate_items(items: list[dict[str, object]], config: TranslationConfig | None = None) -> list[dict[str, object]]:
    translator = get_translator(config or load_translation_config())
    if translator is None:
        return items
    translated: list[dict[str, object]] = []
    for item in items:
        updated = dict(item)
        try:
            if callable(translator):
                translate_item_fields(updated, translator)
            else:
                updated.update(translator.translate_item(updated))
        except Exception as exc:  # noqa: BLE001 - collection should keep originals when translation is unavailable.
            print(f"[translation] skipped {updated.get('source_name', 'unknown')}: {type(exc).__name__}: {exc}")
        translated.append(updated)
    return translated


def translate_item_fields(item: dict[str, object], translator) -> None:
    title = normalize_text(item.get("title"))
    summary = normalize_text(item.get("summary"))
    if title and not normalize_text(item.get("title_ko")):
        item["title_ko"] = translator(title)
    if summary and not normalize_text(item.get("summary_ko")):
        item["summary_ko"] = translator(summary)


def get_translator(config: TranslationConfig):
    if config.provider in {"", "none", "off"}:
        return None
    if config.provider == "mock":
        return lambda text: f"[KO] {text}"
    if config.provider == "google":
        if not config.api_key:
            raise RuntimeError("BIOSCIENCE_TRANSLATION_API_KEY is required for google translation")
        return lambda text: translate_with_google(text, config.api_key or "")
    if config.provider == "ollama":
        return OllamaTranslator(config.model or "gemma4:e4b", config.endpoint or "http://127.0.0.1:11434/api/generate")
    if config.provider in {"llm", "openai"}:
        if not config.api_key:
            raise RuntimeError("BIOSCIENCE_TRANSLATION_API_KEY is required for llm translation")
        return lambda text: translate_with_openai(text, config.api_key or "", config.model or "gpt-4.1-mini")
    raise RuntimeError(f"unsupported translation provider: {config.provider}")


class OllamaTranslator:
    def __init__(self, model: str, endpoint: str) -> None:
        self.model = model
        self.endpoint = endpoint

    def translate_item(self, item: dict[str, object]) -> dict[str, str]:
        title = normalize_text(item.get("title"))
        summary = normalize_text(item.get("summary"))
        if not title and not summary:
            return {}
        if normalize_text(item.get("title_ko")) and (not summary or normalize_text(item.get("summary_ko"))):
            return {}
        parsed = parse_ollama_translation(translate_with_ollama(title or "", summary or "", self.model, self.endpoint))
        result: dict[str, str] = {}
        if title and not normalize_text(item.get("title_ko")) and parsed.get("title_ko"):
            result["title_ko"] = parsed["title_ko"]
        if summary and not normalize_text(item.get("summary_ko")) and parsed.get("summary_ko"):
            result["summary_ko"] = parsed["summary_ko"]
        return result


def translate_with_ollama(title: str, summary: str, model: str, endpoint: str) -> str:
    prompt = (
        "Translate the original bioscience title and abstract/body into natural Korean for a Korean researcher. Do not summarize, shorten, or omit content.\n"
        "Preserve established biomedical abbreviations, gene names, trial identifiers, and organization names only when they appear in the source text.\n"
        "Return only two lines in this exact format:\n"
        "제목: <Korean title translation>\n"
        "번역: <Full Korean translation of the original abstract/body, preserving all details>\n\n"
        f"Title: {title}\n"
        f"Summary: {summary}"
    )
    payload = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "keep_alive": "10m",
        }
    ).encode()
    request = Request(endpoint, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    with urlopen(request, timeout=max(REQUEST_TIMEOUT_SECONDS, 120)) as response:  # noqa: S310 - local Ollama endpoint is user-configured.
        result = json.loads(response.read().decode("utf-8"))
    translated = result.get("response")
    if not isinstance(translated, str):
        raise RuntimeError("Ollama response did not include text")
    return translated


def parse_ollama_translation(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"\([^)]*생략[^)]*\)", "", cleaned)
    for raw_line in cleaned.splitlines():
        line = normalize_text(raw_line)
        if not line:
            continue
        title_match = re.match(r"^(?:제목|타이틀)\s*[:：]\s*(.+)$", line)
        if title_match:
            fields["title_ko"] = title_match.group(1).strip()
            continue
        summary_match = re.match(r"^(?:번역|요약|요요|요점|설명)\s*[:：]\s*(.+)$", line)
        if summary_match:
            fields["summary_ko"] = summary_match.group(1).strip()
    if not fields and cleaned.strip():
        fields["summary_ko"] = normalize_text(cleaned)
    return fields


def translate_with_google(text: str, api_key: str) -> str:
    body = urlencode({"q": text, "target": "ko", "format": "text", "key": api_key}).encode()
    request = Request("https://translation.googleapis.com/language/translate/v2", data=body, method="POST")
    with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:  # noqa: S310 - fixed provider endpoint.
        payload = json.loads(response.read().decode("utf-8"))
    translated = payload["data"]["translations"][0]["translatedText"]
    return normalize_text(translated) or text


def translate_with_openai(text: str, api_key: str, model: str) -> str:
    payload = json.dumps(
        {
            "model": model,
            "input": [
                {
                    "role": "system",
                    "content": "Translate biomedical news text into natural Korean. Return only the translation.",
                },
                {"role": "user", "content": text},
            ],
        }
    ).encode()
    request = Request(
        "https://api.openai.com/v1/responses",
        data=payload,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:  # noqa: S310 - fixed provider endpoint.
        result = json.loads(response.read().decode("utf-8"))
    translated = result.get("output_text")
    if isinstance(translated, str):
        return normalize_text(translated) or text
    return text
