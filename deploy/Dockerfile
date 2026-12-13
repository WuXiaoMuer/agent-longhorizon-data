# Firmware Trace · 离线部署镜像
#
# 基于上游 SGLang 镜像构建。
# SGLANG_BASE_DIGEST 需替换为实际使用的镜像 digest。
#
# 构建：
#   docker build -t firmware-trace:0.1.0 .
#
# 运行（离线）：
#   docker run --rm --gpus all --network none \
#     -v /models:/models:ro \
#     firmware-trace:0.1.0 ./run.sh

ARG SGLANG_BASE=registry.cn-hangzhou.aliyuncs.com/amd/sglang:latest
# TODO: 替换为实际镜像 digest，格式 sha256:xxxx
ARG SGLANG_BASE_DIGEST=

FROM ${SGLANG_BASE} AS base
WORKDIR /workspace

# ---------- 系统依赖 ----------
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential make gcc \
      curl ca-certificates git \
    && rm -rf /var/lib/apt/lists/*

# ---------- Python 依赖 ----------
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ---------- 项目代码 ----------
COPY . .

# ---------- 预热与自检 ----------
# 构建期验证工具链可用，避免部署后才发现缺依赖
RUN make -C tasks/embedded/uart-echo-baud/template \
    && ./tasks/embedded/uart-echo-baud/template/build/firmware \
    && make -C tasks/embedded/uart-echo-baud/template clean

EXPOSE 30000

# 默认动作：完整流程
CMD ["./run.sh"]
