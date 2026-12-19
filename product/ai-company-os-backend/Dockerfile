FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AICOS_PAID_BILLING_ENABLED=0 \
    AICOS_CLOUD_LLM_ENABLED=0

WORKDIR /app

RUN useradd --create-home --shell /usr/sbin/nologin aios
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt psycopg[binary]==3.3.10 cryptography==51.0.1

COPY . /app
RUN chown -R aios:aios /app
USER aios

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/demo/v1/status', timeout=3)"

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
