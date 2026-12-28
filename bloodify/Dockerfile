# Blood itself is not in the image: it is mounted from the cache folder.
ARG BASE=debian:trixie-slim
FROM ${BASE}
RUN apt-get update && apt-get install -y --no-install-recommends clang lld python3 binutils
# Blood downloads packages with git. A layer of its own, so that an older image is reused up to here.
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates
ENTRYPOINT []
