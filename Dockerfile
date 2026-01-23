FROM python:3.11-slim

WORKDIR /app

# 1. Install System Dependencies
# Added libsm6 and libxext6 which are often needed for OpenCV on Cloud Run
RUN apt-get update && apt-get install -y \
    ffmpeg \
    nodejs \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# 2. Install Python Deps
# KEEPS YOUR STRUCTURE: Copies from backend/ folder
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && \
    pip install --no-cache-dir --upgrade yt-dlp

# 3. Copy Code
# KEEPS YOUR STRUCTURE: Flattens backend into /app for easier imports
COPY backend/ .
COPY frontend/ frontend/
# COPY .env .env

# 4. Run
# CLOUD RUN FIX: Listen on port 8080
EXPOSE 8080
CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8080"]