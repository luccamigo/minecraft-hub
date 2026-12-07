FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

RUN useradd --create-home --uid 10001 mchub && chown -R mchub:mchub /app

USER mchub

EXPOSE 8000

# O caminho /mcp exige bearer; o healthcheck só confirma que a porta aceita conexões.
HEALTHCHECK --interval=15s --timeout=5s --retries=5 --start-period=10s \
    CMD python3 -c "import socket; socket.create_connection(('127.0.0.1', 8000), timeout=4).close()"

CMD ["python", "-m", "app.main"]
