FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY core.py train.py api.py ./
USER 1000:1000
EXPOSE 8040
CMD ["uvicorn","api:app","--host","0.0.0.0","--port","8040"]
