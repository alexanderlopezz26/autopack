FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AUTOPACK_HOST=0.0.0.0 \
    AUTOPACK_DEPLOYMENT_MODE=web \
    AUTOPACK_HTTPS_ONLY=0

WORKDIR /app

RUN groupadd --system appuser && useradd --system --gid appuser --create-home appuser

COPY requirements-core.txt .
RUN pip install --no-cache-dir -r requirements-core.txt

COPY . .

RUN chown -R appuser:appuser /app

USER appuser

EXPOSE 8080

CMD ["sh", "-c", "python servidor_hmi.py --host ${AUTOPACK_HOST:-0.0.0.0} --puerto ${PORT:-8080}"]
