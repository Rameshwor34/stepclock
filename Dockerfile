# The exact build, so that two images of one commit are the same. Dependabot raises it.
FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=2
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg git \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.lock ./
RUN pip install --no-cache-dir --no-deps torch==2.16.0 torchvision==0.29.2 \
        --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir --no-deps --require-hashes -r requirements.lock
COPY pyproject.toml README.md ./
COPY stepclock/ stepclock/
COPY configs/jobs/made_up_box.yaml configs/jobs/
COPY scripts/demo_server.py ./
RUN pip install --no-cache-dir --no-deps . && useradd --create-home demo \
    && mkdir /study && chown demo /study
USER demo
EXPOSE 8321
CMD ["python", "demo_server.py"]
