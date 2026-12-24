FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/home/appuser

WORKDIR /app

RUN groupadd --gid 10001 appgroup \
    && useradd --uid 10001 --gid appgroup --create-home --home-dir /home/appuser --shell /sbin/nologin appuser

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY domain/ ./domain/
COPY adapters/ ./adapters/
COPY agent.py main.py ./

RUN chown -R appuser:appgroup /app /home/appuser
USER appuser

CMD ["python", "main.py"]
