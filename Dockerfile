FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=2
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg git \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt constraints.txt ./
RUN pip install --no-cache-dir torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt -c constraints.txt
COPY pyproject.toml README.md ./
COPY stepclock/ stepclock/
COPY configs/jobs/made_up_box.yaml configs/jobs/
COPY scripts/demo_server.py ./
RUN pip install --no-cache-dir --no-deps . && useradd --create-home demo \
    && mkdir /study && chown demo /study
USER demo
EXPOSE 8321
CMD ["python", "demo_server.py"]
