FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt requirements-live.txt ./
RUN pip install -r requirements-live.txt
RUN pip install "pypdf>=6,<7"
COPY . .
# Source files may inherit a restrictive host umask.
RUN chmod -R a+rX /app
RUN mkdir -p data artifacts
EXPOSE 8030 8501
