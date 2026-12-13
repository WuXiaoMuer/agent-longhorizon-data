# 部署与演示

本文档说明如何把本项目作为**可交付的独立服务**运行，以及如何录制一段
90 秒的演示视频。

## 目录

```
deploy/
├── run.sh                    一键启动脚本（部署入口）
├── Dockerfile                容器镜像
├── requirements.txt
├── README.md
└── docs/demo-video-script.md 90 秒演示视频分镜
```

> 目录名沿用早期命名，与内容无关。

## 一键启动

`run.sh` 会依次完成：依赖检查 → 启动推理服务 → Agent 执行长程任务 → 断言校验 → 轨迹落盘。

```bash
# 完整流程
./run.sh

# 不启动推理服务，回放已有轨迹（无 GPU 时用于演示）
./run.sh --offline

# 只启动服务
./run.sh --serve-only
```

### 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `SGLANG_HOST` | `127.0.0.1` | 推理服务监听地址 |
| `SGLANG_PORT` | `30000` | 推理服务端口 |
| `MODEL_PATH` | `/models/Qwen4-35B-A3B` | 模型权重目录 |
| `MODEL_NAME` | `qwen4-35b-a3b` | 对外模型名 |
| `TASK_FILE` | `tasks/embedded/uart-echo-baud/task.yaml` | 要执行的任务 |
| `TRACE_OUT` | `traces/latest.json` | 轨迹输出路径 |

### 离线要求

脚本全程不访问外部 API，模型权重从本地目录读取。
这保证它能在**断网的机器**上完整跑起来——这是很多演示环境的实际约束。

## 容器镜像

```bash
docker build -t firmware-trace:0.1.0 .

docker run --rm --gpus all --network none \
  -v /models:/models:ro \
  firmware-trace:0.1.0 ./run.sh
```

构建期会预跑一次编译与固件自检，避免部署后才发现缺依赖。

## 演示视频

见 [docs/demo-video-script.md](docs/demo-video-script.md)。
核心思路是**先证明工具真的有区分力，再展示它能干活**：
只放成功案例，观看者无法判断「工具真的在工作」还是「脚本什么都没做就打印成功」。
