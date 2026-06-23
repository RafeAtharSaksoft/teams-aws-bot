# Bot web app (aiohttp + Microsoft 365 Agents SDK).
# Caddy terminates HTTPS in front of this; the app itself serves plain HTTP
# on PORT (default 3978), bound to 0.0.0.0 so the Caddy container can reach it.
FROM python:3.12-slim

# Avoid .pyc files and unbuffered stdout (so audit logs flush to CloudWatch/docker).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install dependencies first for better layer caching.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# App source.
COPY app.py harness.py ./
COPY bot ./bot

# Documented default; compose/.env can override.
ENV HOST=0.0.0.0 \
    PORT=3978
EXPOSE 3978

CMD ["python", "app.py"]
