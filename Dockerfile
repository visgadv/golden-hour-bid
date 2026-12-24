FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    GHB_ENV=production \
    GHB_DB_PATH=/data/golden_hour_bid.db \
    GHB_ASSETS_DIR=/data/ghb_assets \
    GHB_MAX_UPLOAD_MB=15 \
    GHB_ALLOW_DEMO_MODE=false

WORKDIR /app

RUN mkdir -p /data/ghb_assets

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8501

CMD ["sh", "-c", "streamlit run streamlit_app.py --server.port=${PORT:-8501} --server.address=0.0.0.0 --server.headless=true --browser.gatherUsageStats=false"]
