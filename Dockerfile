FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /workspace
COPY pyproject.toml README.md ./
COPY app ./app
COPY evaluation/fixtures/fablepoint_comics_demo/documents ./data/demo-corpus
RUN pip install --no-cache-dir .
EXPOSE 8000
CMD ["/bin/sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
