from __future__ import annotations

import pytest

from bioscience_news_crawler.translation import TranslationConfig, load_translation_config, parse_ollama_translation, translate_items, translate_with_ollama


def test_mock_translation_populates_missing_korean_fields():
    items = [
        {
            "source_family": "pubmed",
            "source_name": "PubMed E-utilities",
            "external_key": "1",
            "title": "Cancer trial update",
            "summary": "A new biomarker study was published.",
        }
    ]

    translated = translate_items(items, TranslationConfig(provider="mock"))

    assert translated[0]["title_ko"] == "[KO] Cancer trial update"
    assert translated[0]["summary_ko"] == "[KO] A new biomarker study was published."


def test_translation_preserves_existing_korean_fields():
    items = [
        {
            "source_family": "clinicaltrials",
            "source_name": "ClinicalTrials.gov API v2",
            "external_key": "NCT1",
            "title": "Trial update",
            "title_ko": "임상 업데이트",
        }
    ]

    translated = translate_items(items, TranslationConfig(provider="mock"))

    assert translated[0]["title_ko"] == "임상 업데이트"


def test_unsupported_translation_provider_fails_fast():
    with pytest.raises(RuntimeError, match="unsupported translation provider"):
        translate_items([], TranslationConfig(provider="unknown"))


def test_load_translation_config_reads_dotenv(tmp_path, monkeypatch):
    env_path = tmp_path / ".env"
    env_path.write_text(
        "BIOSCIENCE_TRANSLATION_PROVIDER=google\n"
        "BIOSCIENCE_TRANSLATION_API_KEY=dotenv-key\n"
        "BIOSCIENCE_TRANSLATION_MODEL=dotenv-model\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("BIOSCIENCE_TRANSLATION_PROVIDER", raising=False)
    monkeypatch.delenv("BIOSCIENCE_TRANSLATION_API_KEY", raising=False)
    monkeypatch.delenv("BIOSCIENCE_TRANSLATION_MODEL", raising=False)

    config = load_translation_config(env_path)

    assert config.provider == "google"
    assert config.api_key == "dotenv-key"
    assert config.model == "dotenv-model"


def test_environment_variables_override_dotenv(tmp_path, monkeypatch):
    env_path = tmp_path / ".env"
    env_path.write_text("BIOSCIENCE_TRANSLATION_PROVIDER=google\n", encoding="utf-8")
    monkeypatch.setenv("BIOSCIENCE_TRANSLATION_PROVIDER", "mock")

    config = load_translation_config(env_path)

    assert config.provider == "mock"


def test_translation_failure_keeps_original_item(monkeypatch, capsys):
    def fail_translate(text: str) -> str:
        raise RuntimeError(f"failed to translate {text}")

    monkeypatch.setattr("bioscience_news_crawler.translation.get_translator", lambda config: fail_translate)
    items = [{"source_name": "PubMed E-utilities", "title": "Cancer trial update"}]

    translated = translate_items(items, TranslationConfig(provider="mock"))

    assert translated == items
    assert "[translation] skipped PubMed E-utilities" in capsys.readouterr().out


def test_parse_ollama_translation_normalizes_summary_typo():
    parsed = parse_ollama_translation("제목: 신속 유전자 검사\n요요: 뇌종양 수술 중 유전자 변이를 측정합니다.")

    assert parsed == {
        "title_ko": "신속 유전자 검사",
        "summary_ko": "뇌종양 수술 중 유전자 변이를 측정합니다.",
    }


def test_ollama_provider_translates_title_and_summary(monkeypatch):
    monkeypatch.setattr(
        "bioscience_news_crawler.translation.translate_with_ollama",
        lambda title, summary, model, endpoint: "제목: 뇌종양 수술을 돕는 신속 유전자 검사\n번역: 15분 이내에 유전자 변이 결과를 제공합니다.",
    )
    items = [
        {
            "source_name": "NCI Cancer.gov News RSS",
            "title": "Rapid Genetic Test Could Help Guide Brain Cancer Surgery",
            "summary": "Scientists developed a test for use during brain cancer surgery.",
        }
    ]

    translated = translate_items(items, TranslationConfig(provider="ollama", model="gemma4:e4b"))

    assert translated[0]["title_ko"] == "뇌종양 수술을 돕는 신속 유전자 검사"
    assert translated[0]["summary_ko"] == "15분 이내에 유전자 변이 결과를 제공합니다."


def test_translate_with_ollama_sends_thinking_disabled_payload(monkeypatch):
    captured = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            return b'{"response":"\\uc81c\\ubaa9: A\\n\\uc694\\uc57d: B"}'

    def fake_urlopen(request, timeout):
        captured["timeout"] = timeout
        captured["payload"] = request.data
        return Response()

    monkeypatch.setattr("bioscience_news_crawler.translation.urlopen", fake_urlopen)

    output = translate_with_ollama("Title", "Summary", "gemma4:e4b", "http://127.0.0.1:11434/api/generate")

    payload = __import__("json").loads(captured["payload"].decode())
    assert output == "제목: A\n요약: B"
    assert payload["model"] == "gemma4:e4b"
    assert payload["think"] is False
    assert payload["stream"] is False
    assert captured["timeout"] >= 120
