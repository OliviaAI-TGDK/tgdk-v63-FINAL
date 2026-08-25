FROM python:3.11-slim AS base
RUN apt-get update && apt-get install -y --no-install-recommends git curl ffmpeg libsndfile1 libopenblas-dev libssl-dev libmagic1 build-essential dos2unix && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements.txt

FROM base AS satellite
COPY satellite_server.py mirrorblade.py BinaryRAGIndexer_Industrial_secure.py mirrorblade.lua ./
COPY mirrorblade.toml ./default_mirrorblade.toml
COPY index.html fix_chat.js ./
COPY fire_turtle/ ./fire_turtle/
COPY helios/ ./helios/
COPY static/ ./static/
COPY entrypoint-tgdk-satellite.sh /entrypoint-tgdk-satellite.sh
RUN dos2unix /entrypoint-tgdk-satellite.sh 2>/dev/null || sed -i 's/\r$//' /entrypoint-tgdk-satellite.sh; chmod +x /entrypoint-tgdk-satellite.sh; cp /entrypoint-tgdk-satellite.sh /entrypoint.sh
ENV PORT=8080
EXPOSE 8080 8081 5001
CMD ["/entrypoint.sh"]

FROM base AS agent-smith
COPY goblin/ /usr/local/bin/goblin/
COPY satellite_server.py server.py mirrorblade.py BinaryRAGIndexer_Industrial_secure.py mirrorblade.lua ./
COPY mirrorblade.toml ./default_mirrorblade.toml
COPY index.html fix_chat.js ./
COPY fire_turtle/ ./fire_turtle/
COPY helios/ ./helios/
COPY static/ ./static/
COPY entrypoint-tgdk-agent-smith.sh /entrypoint-tgdk-agent-smith.sh
RUN dos2unix /entrypoint-tgdk-agent-smith.sh 2>/dev/null || sed -i 's/\r$//' /entrypoint-tgdk-agent-smith.sh; chmod +x /entrypoint-tgdk-agent-smith.sh; cp /entrypoint-tgdk-agent-smith.sh /entrypoint.sh; chmod -R +x /usr/local/bin/goblin || true
ENV PORT=8080
ENV GOBLIN_PATH=/usr/local/bin/goblin/goblin_mirrorblade/target/release/goblin_mirrorblade
EXPOSE 8080
CMD ["/entrypoint.sh"]
