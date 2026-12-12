# IORP backend — production image (PHASE-4).
# Reproducible: pinned runtime digest + hashed lock (requirements.lock, generated from pyproject.toml for linux/py3.12).
# No secrets, no .env, no uploads, no tests in the runtime image. Runs as an unprivileged user without --reload.

ARG PYTHON_IMAGE=python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258

FROM ${PYTHON_IMAGE} AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY --from=shared /i18n /app/shared/i18n

FROM base AS deps
COPY requirements.lock ./
RUN pip install --require-hashes --no-deps -r requirements.lock

# Test image for CI: same runtime and locked dependencies, plus the dev lock and the tests.
FROM deps AS test
COPY requirements-dev.lock ./
RUN pip install --require-hashes --no-deps -r requirements-dev.lock
COPY alembic.ini pyproject.toml ./
COPY alembic ./alembic
COPY app ./app
COPY scripts ./scripts
COPY tests ./tests
ENV APP_ENV=test DEBUG=false EMAIL_MODE=console RUN_POSTGRES_TESTS=0 PRODUCTION_AUTO_START_BY_DATE=false \
    DATABASE_URL=postgresql+psycopg://unused:unused@127.0.0.1:1/isolated_unreachable
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]

FROM deps AS runtime
RUN groupadd --system --gid 10001 iorp \
 && useradd --system --uid 10001 --gid iorp --home-dir /app --shell /usr/sbin/nologin iorp \
 && mkdir -p /var/lib/iorp/uploads \
 && chown iorp:iorp /var/lib/iorp/uploads
COPY --chown=root:root alembic.ini pyproject.toml ./
COPY --chown=root:root alembic ./alembic
COPY --chown=root:root app ./app
COPY --chown=root:root scripts/backup ./scripts/backup
ENV APP_ENV=production \
    UPLOADS_DIR=/var/lib/iorp/uploads \
    PORT=8080
USER iorp
EXPOSE 8080
VOLUME ["/var/lib/iorp/uploads"]
# Healthy = ready: the database answers and its migrations match this image (app/core/migrations.py), so an image
# started on a database whose migrate step was skipped shows (unhealthy) and the frontend does not start on it.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/health/ready', timeout=4).status == 200 else 1)"
# One process: the login/refresh rate limiter is in-process (see the deployment plan before adding workers).
# Proxy headers are evaluated by the application itself against TRUSTED_PROXY_IPS.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1", "--no-server-header"]

# Explicit --target runtime remains the application build. No Docker CLI/socket here.
FROM runtime AS backup
USER root
RUN apt-get -o Acquire::Retries=5 update \
 && apt-get -o Acquire::Retries=5 install -y --no-install-recommends ca-certificates curl gnupg \
 && curl -fsSL --retry 5 --retry-delay 3 --retry-all-errors --connect-timeout 20 --max-time 120 --http1.1 https://www.postgresql.org/media/keys/ACCC4CF8.asc -o /tmp/pgdg.asc \
 && test "$(gpg --show-keys --with-colons /tmp/pgdg.asc | awk -F: '$1 == "fpr" { print $10; exit }')" = B97B0AFCAA1A47F044F244A07FCC7D46ACCC4CF8 \
 && gpg --dearmor -o /usr/share/keyrings/pgdg.gpg /tmp/pgdg.asc \
 && echo 'deb [signed-by=/usr/share/keyrings/pgdg.gpg] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main' > /etc/apt/sources.list.d/pgdg.list \
 && apt-get -o Acquire::Retries=5 update \
 && apt-get -o Acquire::Retries=5 install -y --no-install-recommends postgresql-client-16 \
 && apt-get -o Acquire::Retries=5 purge -y --auto-remove curl gnupg \
 && rm -rf /var/lib/apt/lists/* /tmp/pgdg.asc
USER iorp
HEALTHCHECK NONE
ENTRYPOINT ["python", "/app/scripts/backup/collect.py"]
CMD []

# Preserve the default build's application behavior as well as --target runtime.
FROM runtime AS application
