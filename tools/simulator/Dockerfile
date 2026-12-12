# DCMTK tools (storescu, findscu, echoscu) acting as a test ultrasound device.
FROM debian:trixie-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends dcmtk \
    && rm -rf /var/lib/apt/lists/*
USER nobody
ENTRYPOINT []
