# syntax=docker/dockerfile:1.7
# Custom postgres image with init script baked in
FROM pgvector/pgvector:pg16

# Install Python3 for init script
RUN apt-get update && apt-get install -y --no-install-recommends python3 && rm -rf /var/lib/apt/lists/*

# Copy Python init script and wrapper into the image
COPY init.py /docker-entrypoint-initdb.d/init.py
COPY 10-init.sh /docker-entrypoint-initdb.d/10-init.sh
RUN chmod +x /docker-entrypoint-initdb.d/init.py /docker-entrypoint-initdb.d/10-init.sh