# 轨迹格式规范

## 轨迹文件

```jsonc
{
  "task_id": "embedded-uart-echo-baud",
  "scenario": "embedded",
  "verdict": "PASS",              // PASS / FAIL / ENV_FAULT
  "meta": {
    "task_file": "tasks/embedded/uart-echo-baud/task.yaml",
    "difficulty": 2,
    "initial_state_hash": "sha256:...",   // reset 后的初始哈希
    "final_state_hash": "sha256:...",
    "files_changed": ["~ src/uart.c", "+ build/firmware.exe"],
    "verdict_reason": "全部断言通过"
  },
  "started_at": 1767000000.0,
  "finished_at": 1767000012.3,
  "turn_count": 12,
  "turns": [ /* 见下 */ ]
}
```

## 单轮

```jsonc
{
  "turn": 3,
  "action": "shell",              // shell / note / 自定义
  "args": { "cmd": "make", "timeout_s": 120.0 },
  "result": {
    "cmd": "make",
    "exit_code": 0,
    "stdout": "...",
    "stderr": "",
    "duration_ms": 3210
  },
  "side_effects": {
    "files_changed": ["+ build/firmware.exe"],
    "state_hash_after": "sha256:...",
    "is_pristine": false
  },
  "timestamp": 1767000005.1
}
```

### side_effects 字段说明

| 字段 | 含义 | 必需 |
|---|---|---|
| `files_changed` | 相对初始快照的增删改，`+` 新增 `~` 修改 `-` 删除 | ✅ |
| `state_hash_after` | 该轮结束后的工作区内容哈希 | ✅ |
| `is_pristine` | 是否与初始快照完全一致 | ✅ |

**这三项是强制的**（ADR-0002）。没有它们就无法区分「模型做对了」与「环境本来就是对的」，
也无法在 reset 失败时把环境故障误判成模型失败。

## 断言结果

```jsonc
{
  "kind": "register",
  "spec": { "cmd": "make check-brr", "equals": "0x2d9" },
  "passed": true,
  "detail": "读到 '0x2d9' 期望含 '0x2d9'"
}
```

## 判定值

| 判定 | 含义 | 是否进入训练集 |
|---|---|---|
| `PASS` | 全部断言通过 | ✅ 作为 SFT 正样本 |
| `FAIL` | 有断言不通过 | ✅ 作为 RL 负样本 + 归因标签 |
| `ENV_FAULT` | 环境故障（reset 校验失败、断言执行异常） | ❌ 丢弃 |

## 动作前缀约定

用于导出 SFT 时的对话格式：

| 前缀 | 含义 |
|---|---|
| `OBS` | 环境反馈（stdout / stderr / 文件 diff） |
| `ACT` | Agent 动作（tool call） |
| `THINK` | Agent 的决策说明（`action: note` 的 text 字段） |
