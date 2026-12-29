# syntax=docker/dockerfile:1
# Backend Avenqo — image de production (Phase 34).
#
# Limitations connues (voir docs/production-deployment.md) :
#  - Les migrations ne sont PAS appliquées automatiquement par cette image ;
#    `alembic upgrade head` (ou l'équivalent `create_all` documenté) doit être
#    exécuté explicitement comme étape de déploiement séparée.
#  - Aucune variable secrète n'est copiée dans l'image ; tout est injecté à
#    l'exécution via variables d'environnement.

FROM python:3.11-slim AS pillow-builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Build Pillow from the official upstream fix commit tarball (CVE-2026-137940 / PR #10641)
# in an isolated stage so compilers and -dev headers never enter the runtime image.
RUN apt-get -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Retries=5 install -y --no-install-recommends \
        gcc libc6-dev zlib1g-dev libjpeg62-turbo-dev libfreetype6-dev \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /wheels \
    && pip wheel --no-cache-dir --no-deps --wheel-dir /wheels \
        "pillow @ https://github.com/python-pillow/Pillow/archive/f1d7ae17507a9131ee5f7599dd045a6ef4d40e08.tar.gz"

FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv

# Dépendances système minimales. Railway PostgreSQL tourne en 18.x ; le client
# pg_dump doit être de la même version majeure (un pg_dump 17 refuse un serveur 18).
RUN apt-get -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Retries=5 upgrade -y --no-install-recommends \
    && apt-get -o Acquire::Retries=5 install -y --no-install-recommends \
        ca-certificates curl gosu zlib1g libjpeg62-turbo libfreetype6 \
        tesseract-ocr tesseract-ocr-eng tesseract-ocr-fra \
    && install -d /usr/share/postgresql-common/pgdg \
    && (curl --retry 5 --retry-all-errors --retry-delay 2 --connect-timeout 10 --max-time 30 -fsSL \
        -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
        https://apt.postgresql.org/pub/repos/apt/ACCC4CF8.asc \
      || curl --retry 5 --retry-all-errors --retry-delay 3 --connect-timeout 10 --max-time 45 -fsSL \
        -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
        https://www.postgresql.org/media/keys/ACCC4CF8.asc) \
    && . /etc/os-release \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" > /etc/apt/sources.list.d/pgdg.list \
    && apt-get -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Retries=5 install -y --no-install-recommends postgresql-client-18 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=pillow-builder /wheels /wheels
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir --upgrade "setuptools>=80.9.0" "wheel>=0.46.2" \
    && pip install --no-cache-dir --no-deps /wheels/pillow-*.whl \
    && grep -v '^pillow @ ' backend/requirements.txt > /tmp/requirements-runtime.txt \
    && pip install --no-cache-dir -r /tmp/requirements-runtime.txt \
    && rm -rf /wheels /tmp/requirements-runtime.txt /usr/local/lib/python3.11/ensurepip/_bundled/setuptools-*.whl

COPY backend backend
COPY alembic.ini alembic.ini
COPY alembic alembic
COPY shared shared
COPY payments payments
COPY modules modules
COPY scripts scripts
# Only the versioned TEST provisioning matrix, not arbitrary documentation.
COPY docs/AVENQO_MASTER_INTERNATIONAL_BILLING_MATRIX.csv docs/AVENQO_MASTER_INTERNATIONAL_BILLING_MATRIX.csv
COPY legal legal
COPY frontend/assets/i18n frontend/assets/i18n

RUN mkdir -p /srv/var/models /srv/var/artifacts \
    && useradd --create-home --shell /usr/sbin/nologin avenqo \
    && chown -R avenqo:avenqo /srv
COPY backend/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh

# Stays root at startup: a Railway volume mounted at ARTIFACT_ROOT is
# created root:root, which the entrypoint fixes before handing off to the
# unprivileged application user (avenqo) via gosu.
# checkov:skip=CKV_DOCKER_3:Entrypoint fixes Railway volume ownership then drops root via gosu avenqo
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3).status==200 else 1)"

# En production, ne PAS activer --reload et ne PAS monter le code source
# en volume (contrairement au usage de docker-compose.yml, réservé au dev).
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
