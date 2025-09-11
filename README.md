# Dacon LLM Starter (W&B-first)

- **W&B**로 실험/대시보드/협업을 간단히.
- 키가 없으면 자동 비활성(disabled) 모드 → CSV + 로컬 Streamlit 대시보드.
- **프롬프트 레지스트리**(`src/promptctl.py`)로 버전/활성화/롤백.

## 설치
```bash
python -m venv .venv
# Windows PowerShell: . .\.venv\Scripts\Activate.ps1
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

## 실행
```bash
python src/promptctl.py list
python src/run.py --input-file data/test.xlsx --input-col question --label-col answer
streamlit run src/dashboard.py
```

## Docker
```bash
docker build -t dacon-llm-starter .
docker run --rm -it --env-file .env -v "$PWD":/app dacon-llm-starter   python src/run.py --input-file data/test.xlsx --input-col question --label-col answer
```
