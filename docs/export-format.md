# 导出格式规范

同一份轨迹导出三种格式，服务不同用途。

---

## 1. SFT（监督微调）

目录：`exports/<run>/sft/<task_id>.json`

**只收 PASS 轨迹。** 失败轨迹没有可学的正确行为，混进去会教坏模型。

```jsonc
{
  "task_id": "uart-baud-fix",
  "scenario": "embedded",
  "difficulty": 2,
  "messages": [
    { "role": "system",    "content": "你是一个嵌入式固件调试 Agent。..." },
    { "role": "user",      "content": "<任务定义里的 prompt>" },
    { "role": "assistant", "content": "THINK 先看工程结构" },
    { "role": "assistant", "content": "ACT ls -la src include" },
    { "role": "user",      "content": "OBS exit_code=0\nstdout:\n..." },
    { "role": "assistant", "content": "ACT grep -rn BRR src" },
    { "role": "user",      "content": "OBS exit_code=0\nstdout:\n..." }
  ],
  "meta": {
    "turn_count": 12,
    "final_state_hash": "sha256:...",
    "files_changed": ["~ src/uart.c"]
  }
}
```

### 对话结构约定

| 前缀 | 含义 |
|---|---|
| `THINK` | Agent 的决策说明 |
| `ACT` | 一次工具调用（shell 命令） |
| `OBS` | 环境反馈（退出码 + stdout + stderr） |

连续的 `ACT` 会合并到同一条 assistant 消息，避免消息碎片化。

### 关键点：prompt 来自任务定义

首个 user 消息**必须**是 `task.yaml` 里的 `prompt`，不是从轨迹里猜的。
从轨迹猜会拿到 Agent 的第一句思考（"不做任何修改"），训练数据就废了。
`tests/test_m3_export.py::test_prompt_comes_from_task_def` 守住这条。

---

## 2. RL（强化学习）

目录：`exports/<run>/rl/<task_id>.json`

**接受 PASS 与 FAIL，丢弃 ENV_FAULT。**

```jsonc
{
  "task_id": "uart-baud-fix",
  "scenario": "embedded",
  "difficulty": 2,
  "reward": 0.0,
  "verdict": "FAIL",
  "attribution": "register_mismatch",
  "messages": [ ... ],
  "meta": { "turn_count": 2, "files_changed": [] }
}
```

### reward

| verdict | reward |
|---|---|
| PASS | 1.0 |
| FAIL | 0.0 |
| ENV_FAULT | 不导出 |

ENV_FAULT 是环境问题不是模型问题，混进训练集等于用噪声污染梯度（见 ADR-0003）。

### 归因标签

从失败断言自动推断，无需人工标注：

| 标签 | 含义 | 推断依据 |
|---|---|---|
| `build_failed` | 编译不过 | build 断言失败，stderr 无 undefined reference |
| `link_failed` | 链接不过 | build 断言失败，stderr 含 undefined reference |
| `register_mismatch` | 寄存器值不对 | register 断言失败 |
| `file_mismatch` | 文件内容不符 | file 断言的 contains 失败 |
| `forbidden_pattern_present` | 仍有禁止内容 | file 断言的 not_contains 失败 |
| `output_mismatch` | 串口输出不对 | serial 断言失败 |
| `timeout` | 超时 | timing 断言失败 |
| `forbidden` | 命中禁止规则 | forbidden 断言失败 |
| `unknown` | 归因不出 | 兜底 |

---

## 3. Benchmark（评测基准）

目录：`exports/<run>/benchmark/<task_id>.json`

条目本身就是可执行的评测定义：

```jsonc
{
  "task_id": "uart-baud-fix",
  "scenario": "embedded",
  "difficulty": 2,
  "title": "修复 UART 波特率配置错误",
  "prompt": "...",
  "env": { "template": "template", "hardware": "qemu", "serial": "pty" },
  "assert": [
    { "build":    { "cmd": "make", "exit_code": 0 } },
    { "register": { "cmd": "make check-brr", "equals": "0x2d9" } },
    { "serial":   { "cmd": "./build/firmware", "expect": "OK" } },
    { "timing":   { "cmd": "./build/firmware", "max_ms": 5000 } }
  ],
  "forbidden": [ { "pattern": "Makefile" } ],
  "timeout_s": 900,
  "license": "Apache-2.0",
  "reference_solution_hash": "sha256:..."
}
```

`assert` 与任务定义**逐字一致**，由测试守住。评测者拿这个条目就能直接跑。

---

## 4. 元信息

`summary.json`：

```jsonc
{
  "sft_samples": 10,
  "rl_samples": 10,
  "dropped_env_fault": 0,
  "skipped_other": 0,
  "per_task": { "uart-baud-fix": { "pass": 1, "fail": 0, "env_fault": 0 } }
}
```

`manifest.json`：说明导出了什么、每种格式的用途、以及**怎么复现**。

---

## 5. 生成方式

```bash
# 成功轨迹 → SFT + RL(PASS) + benchmark
python -m runner.exporter_cli --agent fix --out exports/fix

# 失败轨迹 → RL(FAIL)，用于构造负样本
python -m runner.exporter_cli --agent noop --out exports/noop

# 从已有轨迹目录导出
python -m runner.exporter_cli --traces traces/ --out exports/
```
