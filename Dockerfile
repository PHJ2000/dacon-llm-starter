FROM python:3.12-slim@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f
WORKDIR /opt/cliproom
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CLIPROOM_CONTAINER=1 OPENPYXL_LXML=False
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --only-binary=:all: --disable-pip-version-check -r requirements.txt && python -m pip check
COPY src src
COPY data/samples.csv data/
COPY prompts/distribution.json prompts/manifest.json
COPY prompts/distribution.json prompts/distribution.json
COPY prompts/versions/ prompts/versions/
USER 10001:10001
EXPOSE 8053
HEALTHCHECK --interval=15s --timeout=5s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request; assert urllib.request.urlopen('http://127.0.0.1:8053/health', timeout=3).status==200"]
ENTRYPOINT ["python", "src/cliproom_cli.py"]
CMD ["web"]
