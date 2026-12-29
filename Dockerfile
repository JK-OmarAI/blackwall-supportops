FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY core.py main.py schema.sql knowledge.json ./
COPY web web
USER 10001:10001
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["python","-m","uvicorn","main:app","--host","0.0.0.0","--port","8000","--no-access-log"]
