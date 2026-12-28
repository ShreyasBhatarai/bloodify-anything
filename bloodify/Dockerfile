# Blood itself is not in the image: it is mounted from the cache folder.
ARG BASE=debian:trixie-slim
FROM ${BASE}
RUN apt-get update && apt-get install -y --no-install-recommends clang lld python3 binutils
ENTRYPOINT []
