FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SDA_ROOT=/app SDA_ARTIFACTS=/data/artifacts
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
COPY config ./config
COPY results ./results
RUN useradd --create-home sda && mkdir -p /data/artifacts && chown -R sda /app /data
USER sda
EXPOSE 8870
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8870/healthz').status==200 else 1)"
CMD ["sda", "serve", "--port", "8870"]
