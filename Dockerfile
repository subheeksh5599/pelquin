FROM python:3.14-slim
RUN apt-get update && apt-get install -y --no-install-recommends postgresql && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir "psycopg[binary]==3.*" "gunicorn>=23" "uvicorn>=0.30"
WORKDIR /srv
COPY shop /srv/shop
COPY pelquin /srv/pelquin
CMD ["sh", "/srv/shop/start.sh"]
