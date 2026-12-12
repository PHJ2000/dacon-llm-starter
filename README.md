# Cliproom · 클립룸 1.0

자동차 관련 뉴스의 포함·제외 기준을 비교하고 오분류를 검수하는 로컬 웹앱과 명령행 도구입니다. API 키 없이 시작합니다. 두 로컬 규칙, 기존 예측 열, 선택적으로 실행한 OpenAI 결과를 같은 기사에서 확인할 수 있습니다.

![가상 자동차 기사 36건의 분류 성능과 판정 분포, 기사 목록](docs/board.png)

## 바로 실행

Python 3.11~3.14에서 사용할 수 있습니다. 단일 실행 파일을 받은 경우 `python Cliproom-1.0.0.pyz`를 실행하고 [클립룸](http://127.0.0.1:8053)을 여세요. 소스에서 설치할 때는 아래와 같이 시작합니다.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python src/dashboard.py
```

Windows PowerShell에서는 `.venv\Scripts\Activate.ps1`로 가상환경을 켭니다. 서버는 이 컴퓨터에서만 열립니다. 종료는 터미널에서 Ctrl+C입니다. Docker라면 `docker compose up -d --build --wait`로 시작하고 `docker compose down`으로 종료합니다. 기본 서비스는 127.0.0.1:8053에 바인딩합니다. 브라우저에서 쓰는 자료를 마운트할 필요가 없습니다.

1. **가상 기사** 36건에서 A는 문맥 우선, B는 키워드 우선입니다. 문맥 우선은 제목·첫 문장의 차량 신호, 제조사와 차량 맥락, 다른 산업에 대한 언급을 구분합니다. 키워드 우선은 넓은 단어 목록을 씁니다. 둘 다 고정 규칙입니다.
2. **개선**과 **악화**를 번갈아 누르세요. 예시에서 문맥 방식은 잘못 포함된 13건을 고쳤지만 차체 검사 로봇에 관한 기사 1건을 새로 놓쳤습니다. 가상 자료로 동작을 설명하는 수치입니다. 실제 품질은 직접 라벨을 붙인 별도 기사로 평가하세요.
3. **기사 목록**에서 제목을 눌러 분류 근거를 살피고 관련·제외·보류와 메모를 남기세요. 검수 내용은 모델 점수에 반영되지 않습니다. 번호, 제목, 본문과 메모를 검색할 수 있습니다.
4. **결과 저장**에서 검수 백업 JSON을 내려받으면 같은 화면의 **파일 열기**에서 이어갈 수 있습니다. 목록 CSV는 검색과 필터를 반영합니다. 성능 요약과 인쇄본은 전체 자료 기준입니다. **기사 제목과 본문도 포함**을 켜면 관련으로 검수한 기사만 모은 HTML도 받을 수 있습니다. 모음에는 원래 번호나 메모가 없습니다.

새 자료를 열거나 창을 닫기 전에 백업하세요. 로컬 서버는 업로드한 기사를 디스크나 DB에 보관하지 않습니다. 원문을 뺀 백업에서는 원문을 다시 읽을 수 없습니다. 기사 내용, 메모, ID와 다운로드 파일은 개인 정보와 저작권을 확인한 뒤 보관·공유하세요.

## 파일 준비

[예시 CSV](data/samples.csv) 또는 **파일 열기 → CSV 양식**을 사용하세요. 제목이나 본문 중 하나는 필요합니다. 열 이름은 화면에서 직접 지정할 수 있습니다.

| 열 | 사용 방법 |
| --- | --- |
| `id` | 고유한 번호. 비우려면 해당 열을 선택하지 마세요. 이때 원본 행 순번을 사용합니다. |
| `title` / `content` | 제목 최대 600자, 기사당 합계 12,000자. 제목만 있거나 본문만 있는 기사도 처리합니다. |
| `label` | 기본 정답 1은 관련, 0은 제외입니다. 빈 정답은 채점에서 제외합니다. 열 전체가 없으면 예측 분포와 판정률을 표시합니다. |
| `pred_a`, `pred_b` | 다른 실행에서 얻은 예측 열입니다. 하나만 있으면 로컬 규칙과 대조할 수 있습니다. `prediction`이나 `pred`도 인식합니다. |

- CSV·TSV는 UTF-8(BOM 포함)과 CP949를 읽습니다. XLSX는 시트를 선택할 수 있습니다. 수식이나 오류 셀이 있는 통합 문서는 값을 붙여 넣은 사본으로 준비하세요. 열 이름이 중복되거나 정답 표기가 맞지 않으면 오류가 난 행을 확인합니다.
- 최대 파일 6 MiB, 데이터 5,000행, 64열, 15만 셀입니다. XLSX는 최대 16시트이며 압축 해제 용량 한도는 22 MiB입니다. 빈 서식 행도 범위에 포함됩니다.
- `A/B`, `N/Y` 등은 열 확인 때 두 값의 의미를 확인하세요. 기존 `data/test.xlsx`는 질문·답변 3행이라 `question`과 `answer`, 제외 A, 관련 B를 제안합니다. 이 파일은 형식 확인용입니다.
- 기존 예측값은 기본적으로 공백까지 일치해야 합니다. 공백 정리, 대소문자 통합, 문자·숫자만 남기기를 선택할 수도 있습니다. 표기 2개가 정규화 후 같으면 거부합니다. 정답 표기에 숫자 0, 1이 둘 다 없을 때는 예측의 0, 1도 읽습니다. 표기와 다른 예측을 음성으로 간주하지 않습니다.
- 표시는 관련과 제외를 사용하고 예측 CSV의 정답과 예측은 각각 1과 0입니다. 수식으로 읽힐 수 있는 텍스트 값 앞에 작은따옴표를 붙입니다.

### 어떻게 채점하나요?

정답이 있는 행만 정확도·정밀도·재현율·F1의 대상입니다. 허용되지 않은 예측, 거절과 불완전한 응답은 **판정 불가**로 분리합니다.

| 점수 | 계산 |
| --- | --- |
| 정확도 | 정답과 일치한 수 ÷ 정답이 있는 수. 판정 불가는 오답입니다. |
| 정밀도 | 관련 적중 수 ÷ 관련 예측 수 |
| 재현율 | 관련 적중 수 ÷ 실제 관련 수. 실제 관련인 판정 불가도 분모에 포함합니다. |
| F1 | 관련 적중 수의 두 배 ÷ (관련 예측 수 + 실제 관련 수) |
| 판정률 | 유효 예측 수 ÷ 전체 기사 수. 정답이 없는 행도 포함합니다. |

분모가 0이면 화면은 —, JSON은 null입니다. A와 B의 값이 다르면 판정 차이로 셉니다. B만 틀렸으면 개선, A만 틀렸으면 악화입니다. 정답이 없거나 둘 다 틀린 경우 차이만 집계합니다.

## 명령행과 오프라인 보고서

아래 `python src/cliproom_cli.py`는 `python Cliproom-1.0.0.pyz`로 대체할 수 있습니다. `python src/run.py`는 `run`, `python src/promptctl.py`는 `prompts`의 진입점입니다. `src/dashboard.py`는 자체 Waitress 서버를 사용하므로 Python으로 직접 실행하세요.

```sh
python src/cliproom_cli.py run --output-dir outputs/focus
python src/cliproom_cli.py run --provider wide --output-dir outputs/wide
python src/cliproom_cli.py compare outputs/focus/result.json outputs/wide/result.json
python src/run.py --input-file data/test.xlsx --sheet-name 0 --negative A --positive B
python src/run.py --input-file articles.csv --provider column --prediction-col pred_a --compare-col pred_b --match-mode strip
```

`--output-dir`는 새 경로만 받습니다. 생략하면 `outputs/run-시각-임의값`을 만듭니다. `--id-col`, `--title-col`, `--input-col`, `--label-col`로 열 이름을 지정하세요. 자동 선택한 열을 끄려면 해당 옵션 뒤에 빈 문자열을 전달합니다. 숫자로 된 시트 이름은 `--sheet-name name:2025`로 엽니다. `--provider`의 기본값은 `focus`입니다.

- `report.html`은 서버 없이 브라우저에서 열립니다. 기사 검수, 결과 JSON 비교, 검수 백업과 인쇄를 지원합니다. CSV와 엑셀을 새로 읽으려면 로컬 서버를 실행하세요.
- `result.json`에 모든 방식의 예측과 근거를 보관합니다. `summary.json`에는 입력 식별값과 평가 설정, 집계가 있습니다. 비교는 첫 번째 결과의 주 평가와 두 번째 결과의 주 평가를 사용합니다. 기사, ID, 정답과 행 순서의 SHA-256과 표기가 같아야 합니다. 파일 출처나 진위를 보증하는 서명은 아닙니다.
- `predictions.csv`에는 주 평가와 비교 예측이, `confusion_matrix.csv`에는 주 평가의 정답별 0, 1, 판정 불가 건수가 있습니다. **실제 입력 파일**은 `--include-text`를 명시한 경우에만 제목과 본문을 출력합니다. 번호, 분류에 사용한 단어와 설정 값은 남습니다. 내장 예시는 원문을 포함합니다.

## 프롬프트 버전 관리

`auto-binary@2`가 기본입니다. 이전 두 버전도 `prompts/versions`에 고정했습니다. 게시하면 원본과 독립적인 사본을 만들고, 실행·활성화·롤백 전에 SHA-256을 대조합니다. `rollback`은 같은 이름의 직전 버전으로 이동합니다. 내장 실행 파일의 레지스트리는 읽기 전용입니다. 사용자 프롬프트는 저장소 바깥의 별도 폴더에서 관리하세요.

```sh
python src/promptctl.py --registry "$HOME/clip-prompts" init
python src/promptctl.py --registry "$HOME/clip-prompts" publish --id auto-binary --path draft.md --notes "경계 사례 보완" --activate
python src/promptctl.py --registry "$HOME/clip-prompts" list
python src/promptctl.py --registry "$HOME/clip-prompts" rollback
python src/promptctl.py --registry "$HOME/clip-prompts" activate auto-binary@2
```

소스에서 `--registry`를 생략하면 프로젝트의 `prompts/manifest.json`을 씁니다. 배포용 기본 목록은 `prompts/distribution.json`입니다. 배포본에는 직접 등록한 프롬프트가 추가되지 않습니다.

## 선택 사항 · 비용과 외부 전송

이전 버전의 `.env` 자동 로드, 소스 코드와 예측 파일의 자동 업로드를 제거했습니다. 브라우저는 외부 API를 호출하지 않습니다. 아래는 명령행에서 데이터 전송 권한과 비용을 확인한 사용자가 실행하는 기능입니다. 키는 비밀 저장소 등에서 해당 프로세스에만 제공하세요.

### OpenAI로 분류

`OPENAI_API_KEY`를 설정하고 `--provider openai --allow-send --max-requests N`을 함께 지정해야 합니다. 매 요청마다 지정한 프롬프트와 해당 행의 **제목과 본문**을 전송합니다. 원문 자체에 식별 정보가 있으면 먼저 가리세요. 정답, 번호, 다른 열과 원본 파일은 요청에 첨부하지 않습니다.

```sh
python src/run.py --input-file articles.csv --provider openai --allow-send --max-requests 5 --output-dir outputs/trial --prompt auto-binary@2
# 미완료 시 같은 자료와 설정으로 다음 5건까지
python src/run.py --input-file articles.csv --provider openai --allow-send --max-requests 5 --resume outputs/trial --prompt auto-binary@2
```

기본 모델 [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna)와 [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create)를 사용합니다. [구조화 응답](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses)으로 문자열 `label` 하나만 받고, `reasoning.effort=none`, `store=false`, 출력 상한 256토큰을 지정합니다. `store=false`는 로컬 실행이나 무전송을 의미하지 않습니다. 이전의 `temperature`, `top_p`, `max_tokens` 옵션은 받아들이지 않습니다. `--model` 변경 시 이 규약을 지원하는지 확인하세요.

요청 한도는 이번 실행의 요청 횟수입니다. 금액 상한은 별도입니다. 완료한 응답은 `progress.jsonl`에서 재사용합니다. 한도에 도달하면 경로를 남기고 종료 코드 2로 멈춥니다. 처리 여부가 불분명한 요청은 자동 재시도하지 않습니다. 계정 사용량을 확인하고 중복 과금 가능성을 수용할 때만 `--resume`에 `--retry-uncertain`을 추가하세요. 응답 거절과 형식 오류는 판정 불가로 확정합니다. 강제 종료 후 잠금이 남았다면 해당 폴더를 쓰는 프로세스가 모두 종료되었는지 확인하고, 기록을 복사해 둔 후 해당 실행의 `in-progress.lock`만 정리하세요.

### W&B 집계 기록

소스 가상환경에서 `python -m pip install -r requirements-wandb.txt`를 실행한 뒤 사용합니다. 단일 실행 파일에는 W&B SDK가 포함되지 않습니다.

```sh
python src/cliproom_cli.py share outputs/focus/result.json
# 아래 명령은 WANDB_API_KEY가 필요하며 외부 전송이 발생합니다.
python src/cliproom_cli.py share outputs/focus/result.json --online --confirm-wandb
```

기본은 오프라인이며 `outputs/wandb-local`에 씁니다. [W&B SDK 설정](https://github.com/wandb/wandb/blob/main/wandb/sdk/wandb_settings.py)을 이용해 콘솔, 시스템 통계, Git과 코드 수집을 끕니다. 앱은 주 평가의 수치, 비교 건수, 분류 유형과 규약 이름만 전달합니다. 기사, 프롬프트 원문, 파일 경로 및 메모는 로그나 아티팩트로 등록하지 않습니다. 온라인 사용 시 SDK 자체의 실행 정보와 계정·프로젝트 설정도 확인하세요. 필요하면 `WANDB_PROJECT`와 `WANDB_ENTITY`를 지정합니다.

## 검증과 패키지 제작

```sh
python -m unittest discover -s tests
npm ci
npx playwright install chromium
npm test
# Chrome이 있으면 PLAYWRIGHT_CHANNEL=chrome npm test
python package.py
```

테스트는 가상 기사, 저장소에 있는 엑셀과 임시 폴더를 사용합니다. 외부 API는 모의 응답으로 검증합니다. 브라우저 테스트는 자체 임시 서버와 네트워크 없는 HTML 양쪽을 엽니다. 패키지 빌드에는 고정된 `requirements.txt`가 필요합니다. `dist/Cliproom-1.0.0.pyz`에서 실행 의존성 고지, 소스와 기본 예시를 확인할 수 있습니다.

로컬 개인용 분석 도구입니다. 로그인, 팀 권한과 인터넷 공개 기능은 없습니다. 서버는 외부에 노출하지 마세요. 결과를 저장할 때는 하드 링크를 지원하는 로컬 파일 시스템과 새 경로를 사용합니다. 대회 제출과 상용 데이터 사용 전에는 해당 대회의 규정과 기사 사용 권한을 확인하세요.
