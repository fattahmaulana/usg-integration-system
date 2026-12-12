# Upstream image with current Ubuntu security updates (CI found fixable HIGH/CRITICAL packages in it).
FROM orthancteam/orthanc:26.11.1
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
