# 外部活动材料索引

本仓库主体是一个独立开源项目；下面这些目录收录与**外部开源活动**相关的材料。
它们与主体代码共用同一套实现，不构成独立项目。

| 目录 | 性质 | 内容 |
|---|---|---|
| `deploy/` | 部署与演示 | 一键启动脚本、Dockerfile、90 秒演示视频分镜 |
| `competition/proposals/` | 课题提案 | 主选方向提案、三个备选方向的方案对比 |

## 主体代码与活动材料的关系

- **一键启动脚本**（`deploy/run.sh`）演示的是：用本机自建推理服务驱动 Agent
  完成一个真实的嵌入式长程任务 → 对应本仓库的 SGLang Agent
- **课题提案**描述的是：把真实工作空间变成可重置、可机器判定的 Agent 任务
  → 对应本仓库的环境层 + 验证层

因此不需要为不同活动维护两套代码。

## 材料清单

| 材料 | 位置 |
|---|---|
| 一键启动脚本 | `deploy/run.sh` |
| 容器镜像 | `deploy/Dockerfile` |
| 演示视频分镜 | `deploy/docs/demo-video-script.md` |
| 主选方向提案 | `competition/proposals/topic-proposal.md` |
| 备选方向方案 | `competition/proposals/alternative-directions.md` |

## 工作目录约定

开发产物统一放在本仓库内，本仓库是唯一的 Git 仓库，所有可提交内容都在这里。
本机路径等个人环境信息不入库。
