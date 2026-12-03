FROM node:22.20.0-alpine@sha256:dbcedd8aeab47fbc0f4dd4bffa55b7c3c729a707875968d467aaaea42d6225af AS web
WORKDIR /build
COPY apps/web/package*.json ./
RUN npm ci
COPY apps/web/ ./
RUN npm run build

FROM python:3.13.7-slim-bookworm@sha256:adafcc17694d715c905b4c7bebd96907a1fd5cf183395f0ebc4d3428bd22d92d
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 AD5X_DATA_DIR=/data AD5X_WEB_DIST=/app/apps/web/dist
WORKDIR /app
COPY services/api/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt && useradd --uid 10001 --create-home app && mkdir /data && chown app:app /data
COPY services/ /app/services/
COPY deploy/server.py /app/deploy/server.py
COPY --from=web /build/dist/ /app/apps/web/dist/
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/v1/health/live',timeout=3)"
CMD ["uvicorn", "deploy.server:create_server", "--factory", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
