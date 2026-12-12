# pg_dump must match the server version, so start from the same PostgreSQL image.
FROM postgres:18.7-alpine
RUN apk add --no-cache restic
COPY backup.sh restore.sh /usr/local/bin/
ENTRYPOINT []
CMD ["backup.sh", "loop"]
