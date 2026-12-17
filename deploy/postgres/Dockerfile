FROM python:3.12-slim-bookworm AS runtime
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY deploy/postgres-runtime.lock /srv/requirements.txt
RUN python -m pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: -r requirements.txt && python -m pip check
COPY backend/app ./app

FROM runtime AS api
COPY backend/tests/fixtures/scenarios/syn-location ./fixtures/syn-location
COPY deploy/postgres/run_api.py .
USER 10001:10001
CMD ["python", "run_api.py"]

FROM node:26-bookworm-slim AS build
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM caddy:2-alpine AS web
ENV XDG_CONFIG_HOME=/tmp/config XDG_DATA_HOME=/tmp/data
COPY --from=build /src/dist /srv/public
COPY deploy/postgres/Caddyfile /etc/caddy/Caddyfile
USER 10001:10001
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]

FROM runtime AS production
COPY --from=build /src/dist /srv/public
COPY deploy/postgres/run_service.py .
ENV PORT=8080 CRIMEFILE_DIST=/srv/public SCENARIO_DIR=/srv/scenarios DB_AUTO_INIT=0
USER 10001:10001
HEALTHCHECK --interval=30s --timeout=5s --start-period=45s --retries=3 CMD ["python","run_service.py","--health"]
CMD ["python", "run_service.py"]
