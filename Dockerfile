# syntax=docker/dockerfile:1.7
# --- build: resolve wheels in a throwaway stage -------------------------------------
FROM python:3.15-slim AS build
WORKDIR /src
COPY pyproject.toml ./
COPY mda ./mda
RUN pip wheel --no-cache-dir --wheel-dir /wheels ".[aws]"

# --- runtime: no compilers, no shell tools beyond the base, non-root -----------------
FROM python:3.15-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
COPY --from=build /wheels /wheels
RUN pip install --no-index --find-links=/wheels /wheels/*.whl && rm -rf /wheels
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request,sys; sys.exit(urllib.request.urlopen('http://127.0.0.1:8080/healthz').status!=200)"
ENTRYPOINT ["uvicorn", "mda.api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--no-server-header"]
