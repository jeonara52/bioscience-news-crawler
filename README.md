# Bioscience News Crawler

PubMed 초록, ClinicalTrials.gov 최신 업데이트, 전문 뉴스 RSS를 수집하고 로컬 Ollama로 한국어 번역해 검색/열람하는 뉴스 아카이브입니다. 짧은 메타데이터나 오래된 record는 제외하고, 데이터는 SQLite에 저장되어 로컬 웹앱과 Hermes agent가 같은 DB를 읽습니다.

## 1. Pre-install

### Python 앱 설치

Python 3.12 이상과 `uv`가 필요합니다.

앱 실행만 할 때:

```bash
make sync
```

테스트까지 실행할 때:

```bash
make sync-test
```

DB를 처음 만들 때는 한 번 실행합니다.

```bash
make init-db
```

### Ollama 번역 모델 준비

이 프로젝트의 기본 번역 모델은 속도/품질 비교 결과가 가장 좋았던 `gemma4:e4b`입니다.

```bash
make ollama
```

Ollama 서버가 떠 있는지 확인합니다.

```bash
ollama list
```

`gemma4:e4b`가 목록에 보이면 준비 완료입니다. Ollama 기본 API endpoint는 아래 주소입니다.

```text
http://127.0.0.1:11434/api/generate
```

### `.env` 설정

프로젝트 루트에 `.env`를 만듭니다.

```bash
cat > .env <<'EOF'
BIOSCIENCE_TRANSLATION_PROVIDER=ollama
BIOSCIENCE_TRANSLATION_MODEL=gemma4:e4b
BIOSCIENCE_TRANSLATION_ENDPOINT=http://127.0.0.1:11434/api/generate
EOF
```

`.env`는 `.gitignore`에 포함되어 있어 git에 커밋되지 않습니다. 환경변수로 직접 지정하면 `.env`보다 우선합니다.

지원 provider:

- `ollama`: 로컬 Ollama 모델 사용. 기본 추천입니다.
- `google`: Google Cloud Translation API 사용. 별도 API key 필요.
- `llm`: OpenAI Responses API 사용. 별도 API key 필요.
- `mock`: 테스트용 가짜 번역 (`[KO] ...`).
- `none` 또는 미설정: 번역 없이 원문만 저장.

Codex/ChatGPT CLI OAuth 로그인은 번역 API 인증으로 사용하지 않습니다. 무료 로컬 운영은 `ollama` provider를 사용합니다.

## Makefile 명령 요약

```bash
make help                    # 사용 가능한 명령 보기
make sync                    # 앱 의존성 설치
make sync-test               # 테스트 의존성까지 설치
make init-db                 # DB 초기화
make ollama                  # 추천 Ollama 모델 다운로드
make collect LIMIT=50        # 최신 뉴스 수집
make refresh LIMIT=50        # 기존 DB 삭제 후 최신 뉴스 재수집
make collect-query QUERY=biomarker LIMIT=50
make backfill                # 기존 미번역 항목 번역
make retranslate             # 현재 번역 프롬프트로 기존 항목 재번역
make search QUERY=oncology   # CLI 검색
make serve                   # 로컬 웹앱 실행
make hermes                  # Hermes view 검증
make quality                 # DB 품질 검증
make test                    # 테스트 실행
```

기본 DB 경로는 `data/news.db`입니다. 필요하면 `DB=...`, `LIMIT=...`, `QUERY=...`, `PORT=...`를 붙여 덮어쓸 수 있습니다.

## 2. 수집 커맨드

기본 수집 대상:

- PubMed / NCBI E-utilities API: ESearch + ESummary + EFetch로 최신 초록이 있는 항목만 저장
- ClinicalTrials.gov API: 최근 90일 이내 업데이트되고 읽을 만한 요약이 있는 항목만 저장
- 전문 뉴스 RSS: NCI Cancer Currents, ScienceDaily Health/Cancer, Fierce Biotech/Pharma, Endpoints News, STAT News처럼 실제 XML RSS feed만 유지

기본 수집은 키워드 없이 최신 뉴스 기준으로 실행합니다.

```bash
make collect LIMIT=50
```

기존 데이터를 비우고 최신 뉴스로 다시 수집:

```bash
make refresh LIMIT=50
```

특정 키워드로 좁혀서 수집하고 싶을 때만 `--query`를 사용합니다.

```bash
make collect-query QUERY=biomarker LIMIT=50
```

자주 쓰는 옵션:

- `--query`: 선택 수집 키워드. 생략하면 최신 뉴스 기준으로 수집합니다. 예: `oncology`, `cancer`, `biomarker`, `immunotherapy`
- `--limit`: 소스별 최대 수집 개수
- `--replace`: 기존 아카이브 삭제 후 재수집

번역 provider가 실패해도 수집은 중단되지 않습니다. 다만 웹앱 main feed에는 짧은 메타데이터, 저널명뿐인 요약, 90일보다 오래된 record, 번역 품질 실패 항목이 노출되지 않도록 필터링합니다.

이미 수집된 기존 DB 항목을 나중에 번역하려면 backfill을 실행합니다.

```bash
make backfill
```

번역 프롬프트를 바꾼 뒤 기존 항목 전체를 다시 번역하려면:

```bash
make retranslate
```

수집 결과를 CLI에서 확인합니다.

```bash
make search QUERY=oncology
```

## 3. 로컬 웹앱 실행

앱 실행 명령어입니다. Flask 개발 서버 경고와 요청 로그가 나오지 않도록 조용한 로컬 WSGI 서버로 실행됩니다.

```bash
make serve
```

수집 후 위 명령으로 웹앱을 실행합니다.

브라우저에서 접속합니다.

```text
http://127.0.0.1:5000
```

웹앱 기능:

- 키워드로 뉴스 검색
- 한국어 번역 제목/요약 우선 표시
- 번역이 없으면 원문 제목/요약 fallback
- 상세 페이지에서 원문 링크, PMID, NCT ID 확인

## 4. Hermes 연동방법

Hermes는 같은 SQLite DB 파일을 직접 읽으면 됩니다.

DB 경로:

```text
data/news.db
```

연동 전 contract를 확인합니다.

```bash
make hermes
```

Hermes에서 사용할 view:

```sql
SELECT *
FROM v_hermes_items
WHERE keywords_text LIKE '%oncology%'
ORDER BY latest_at DESC
LIMIT 20;
```

주요 컬럼:

- `display_title`: 한국어 번역 제목 우선, 없으면 원문 제목
- `display_summary`: 한국어 번역 요약 우선, 없으면 원문 요약
- `title`, `summary`: 원문 제목/요약
- `title_ko`, `summary_ko`, `detail_ko`: 한국어 필드
- `source_family`, `source_name`: 출처
- `published_at`, `updated_at`, `latest_at`: 날짜
- `canonical_url`: 원문 링크
- `pmid`, `nct_id`: PubMed / ClinicalTrials 식별자
- `keywords_text`: 검색용 텍스트

Hermes 쪽에서는 `display_title`, `display_summary`, `canonical_url`, `source_name`, `latest_at` 위주로 사용하면 됩니다.

## 모델 선택 참고

현재 로컬 비교 결과 기본값은 `gemma4:e4b`입니다.

- `gemma4:e4b`: 기본 운영 추천. 빠르고 형식 안정성이 좋음.
- `translategemma:12b`: 번역 전용이라 자연스럽지만 더 느림.
- `gemma4:26b`: 품질 잠재력은 있으나 일부 출력 형식 오류가 있어 기본값으로는 비추천.

Ollama 호출은 내부적으로 `think: false`를 사용해 thinking 출력이 번역 결과에 섞이지 않게 처리합니다.
