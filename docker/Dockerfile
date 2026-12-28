# Tempest Console - headless edition (for a NAS, Raspberry Pi or any Docker host).
# Build from the repository root:  docker build -f docker/Dockerfile -t tempest-console .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TEMPEST_CONSOLE_HOME=/data \
    TEMPEST_ALLOW_LAN=1 \
    TEMPEST_TRUST_LAN=1 \
    TZ=America/Chicago

RUN apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt ephem
COPY tempest_console ./tempest_console
COPY run_console.py ./

VOLUME /data
EXPOSE 8650 50222/udp
CMD ["python", "run_console.py", "--background"]
