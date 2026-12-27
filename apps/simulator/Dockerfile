FROM python:3.12-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/home/appuser

WORKDIR /app

RUN apk upgrade --no-cache && addgroup -g 10001 appgroup \
    && adduser -D -u 10001 -G appgroup -h /home/appuser -s /sbin/nologin appuser

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir -r requirements.txt \
    && python -m pip uninstall -y setuptools wheel \
    && python -m pip check

COPY domain/ ./domain/
COPY adapters/ ./adapters/
COPY agent.py main.py ./

USER appuser

CMD ["python", "main.py"]
