# First-run check on Linux: a machine with nothing on it. Built and driven by evals/linux/run.py.
#
#   bare  Debian with no Python, no uv, no curl, no wget, no CA certificates (what a minimal
#         image really looks like). Used to record what the uv installer says on such a machine.
#   base  bare + curl and ca-certificates: the least a user's machine needs for the documented
#         uv install line to work. Still no Python, no uv, no pdftoppm, no ffmpeg, no browser,
#         no audio device, no desktop, and no locale set.
FROM debian:bookworm-slim AS bare
WORKDIR /work

FROM bare AS base
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*
