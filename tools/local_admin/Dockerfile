FROM python:3.12-slim-bookworm
RUN pip install --no-cache-dir --disable-pip-version-check "fastapi>=0.115,<1" "uvicorn>=0.30,<1" "psycopg[binary]>=3.2,<4" "PyJWT[crypto]==2.15.1"
COPY tools/local_admin/*.py tools/local_admin/quality.json tools/local_admin/login.html /srv/tools/local_admin/
COPY tools/local_metrics/*.py /srv/tools/local_metrics/
COPY frontend/dist-admin/ /srv/frontend/dist-admin/
USER 65532:65532
WORKDIR /srv/tools/local_admin
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["python","-m","uvicorn","operations:factory","--factory","--host","0.0.0.0","--port","8080","--no-access-log","--proxy-headers","--forwarded-allow-ips=*"]
