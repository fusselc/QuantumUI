# Dedicated minimal worker image for Option C disposable container isolation.
# Build from repository root:
#   docker build -f backend/sandbox/Dockerfile -t quantumui-sandbox-worker:local .
#
# Security boundaries:
# - Non-root UID/GID 10001:10001
# - Contains ONLY worker, policy, contract, validation, and Qiskit/Aer runtime files
# - Contains NO FastAPI server, experiment store, host broker, frontend, or project data
# - Designed to run with --rm --network none --read-only --tmpfs /tmp:rw,size=64m
#   --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges
#   --memory 1g --memory-swap 1g --cpus 1 --pids-limit 64
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONNOUSERSITE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1 \
    RAYON_NUM_THREADS=1 \
    HOME=/tmp

RUN groupadd --gid 10001 sandbox \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /tmp --shell /usr/sbin/nologin sandbox

WORKDIR /app

COPY backend/sandbox/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && rm -f /tmp/requirements.txt

COPY backend/app/__init__.py /app/app/__init__.py
COPY backend/app/models/__init__.py /app/app/models/__init__.py
COPY backend/app/models/schemas.py /app/app/models/schemas.py
COPY backend/app/services/__init__.py /app/app/services/__init__.py
COPY backend/app/services/circuit_metadata.py /app/app/services/circuit_metadata.py
COPY backend/app/services/noise_serialization.py /app/app/services/noise_serialization.py
COPY backend/app/services/policy.py /app/app/services/policy.py
COPY backend/app/services/sandbox_contract.py /app/app/services/sandbox_contract.py
COPY backend/app/services/sandbox_policy.py /app/app/services/sandbox_policy.py
COPY backend/app/services/sandbox_worker.py /app/app/services/sandbox_worker.py
COPY backend/app/services/validation.py /app/app/services/validation.py
COPY backend/sandbox/__init__.py /app/sandbox/__init__.py
COPY backend/sandbox/entrypoint.py /app/sandbox/entrypoint.py

RUN chown -R root:root /app && chmod -R a-w /app

USER 10001:10001

ENTRYPOINT ["python", "-I", "/app/sandbox/entrypoint.py"]
