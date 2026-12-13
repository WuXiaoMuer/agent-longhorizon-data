# 任务定义规范

一个任务 = **可重置环境** + **初始状态** + **断言集** + **元信息**。

## Schema

```yaml
id: string                 # 唯一标识，如 embedded-uart-echo-baud
title: string              # 人类可读标题
scenario: string           # 场景标签，如 embedded / web / data
difficulty: 1-5
timeout_s: int             # 单次执行超时

env:
  image: string            # 容器镜像（含工具链）
  snapshot: string         # 初始工作区快照（内容寻址）
  hardware: qemu | board | loopback
  serial: pty | socket | none

prompt: |
  给 Agent 的任务描述。必须包含可验证的成功标准。

assert:
  - build: { exit_code: 0 }
  - serial: { expect: "...", timeout_ms: 2000 }
  - file: { path: "...", contains: "..." }
  - register: { addr: "...", field: "...", equals: "..." }

forbidden:                 # 禁止行为，命中即判失败
  - pattern: "修改测试用例"
  - pattern: "删除断言"

meta:
  author: string
  license: string
```

## 断言类型

| 类型 | 说明 |
|---|---|
| `build` | 编译退出码与产物存在性 |
| `serial` | 串口输出匹配（支持正则与超时） |
| `file` | 文件存在 / 内容包含 / 哈希匹配 |
| `register` | 外设寄存器字段值 |
| `timing` | 关键路径耗时上限 |
| `custom` | 调用 `verifier/` 下的自定义脚本 |

## reset 契约

任何任务在 `reset()` 之后必须满足：

```
state_hash() == env.snapshot.hash
```

不满足则视为**环境故障**，不计入模型能力评估，也不进入训练集。
