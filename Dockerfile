# ---- Backend: FastAPI + deployable inference artifacts ----
# Match the Python version used to validate the serialized model bundle.
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# CatBoost requires the OpenMP runtime; build tools are not needed because the
# production requirements are pinned to versions with Python 3.11 wheels.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first (Docker cache layer)
COPY api/requirements-prod.txt ./api/requirements-prod.txt
RUN pip install --no-cache-dir -r api/requirements-prod.txt

# Copy API source code, model files, and data
COPY api/ ./api/

# Render assigns a dynamic $PORT via environment variable
# Default to 10000 if not set
ENV PORT=10000
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

EXPOSE 10000

# Start FastAPI with uvicorn
CMD ["sh", "-c", "exec uvicorn api.main:app --host 0.0.0.0 --port ${PORT}"]
