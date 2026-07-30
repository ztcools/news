# ==============================================================================
# 后端镜像：多阶段构建。编译期依赖留在 builder，运行镜像只带 venv，
# 体积约省 400 MB，容器常驻内存也更低（2C4G 场景很关键）。
# ==============================================================================

FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY requirements.txt .
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install -r requirements.txt


FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH" \
    TZ=Asia/Shanghai \
    MEDIA_ROOT=/data/media

RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 tzdata ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && ln -sf /usr/share/zoneinfo/Asia/Shanghai /etc/localtime

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY . .

# 非 root 运行；/data/media 为图片代理磁盘缓存与本地素材目录
RUN useradd -r -u 10001 -m -d /home/app app \
    && mkdir -p /data/media \
    && chown -R app:app /app /data/media
USER app

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
