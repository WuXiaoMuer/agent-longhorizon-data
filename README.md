# Agent 长程推理数据工具链

> 把真实工程工作空间，转化为可重置、可回放、可机器判定的 Agent 长程任务数据集。

一个面向长程 Agent 的**任务环境与数据生成基础设施**。
首个落地场景是嵌入式固件开发——那里天然有编译退出码、寄存器值、串口输出
这类**不需要人眼判断**的成功信号。

---

## 1. 问题

当前 Agent 长程能力的数据与评测有三个硬伤：

| 痛点 | 现象 | 后果 |
|---|---|---|
| 环境不可重置 | 跑完一次环境就脏了，换模型重跑起点不同 | 结果不可比，训练信号有噪声 |
| 轨迹不可回放 | 失败只剩一段自然语言记录 | 无法定位失败发生在哪一步 |
| 成功不可判定 | 靠人眼看「看起来做完了」 | 无法规模化，无法当 RL 奖励 |

第 3 条尤其致命：**没有机器可判定的成功信号，长程任务就无法用于强化学习**。

---

## 2. 四层架构

```
┌─────────────────────────────────────────────┐
│  Layer 4  Export                            │
│  SFT / RL 轨迹  ·  评测基准  ·  一键复现脚本   │
├─────────────────────────────────────────────┤
│  Layer 3  Verify                            │
│  机器可判定的成功条件（编译/寄存器/串口/时序）    │
├─────────────────────────────────────────────┤
│  Layer 2  Record                            │
│  工具调用拦截 → 结构化轨迹（参数/输出/退出码/diff）│
├─────────────────────────────────────────────┤
│  Layer 1  Environment                       │
│  容器 + 文件系统快照 + 工具链 + 虚拟串口 + QEMU  │
└─────────────────────────────────────────────┘
```

### Layer 1 · Environment（环境层）

- **工程目录快照**：内容寻址固化初始工作区，`reset()` 后哈希一致
- **工具链固定**：`arm-none-eabi-gcc` / `openocd` / `cmake` 版本锁定在镜像内
- **串口虚拟化**：伪终端对（PTY）或 socket 替代真实串口，无硬件环境也能复现
- **硬件替身**：QEMU（STM32 支持板型）或板卡回环，没有开发板也能跑通
- **reset 契约**：`reset()` 之后 `state_hash == initial_hash`，否则判**环境故障**而非模型失败

### Layer 2 · Record（记录层）

拦截并记录每一次工具调用：

```jsonc
{
  "turn": 7,
  "action": "shell",
  "args": { "cmd": "make -j4" },
  "result": {
    "exit_code": 0,
    "stdout": "...",
    "stderr": "",
    "duration_ms": 4213
  },
  "side_effects": {
    "files_changed": ["build/firmware.elf"],
    "state_hash_after": "sha256:..."
  }
}
```

**副作用 diff 与状态哈希必须入轨**，否则无法区分「模型做对了」与「环境本来就是对的」。

### Layer 3 · Verify（验证层）

每个任务携带一份机器可判定的断言集：

```yaml
assert:
  - build:    { cmd: make, exit_code: 0 }
  - register: { cmd: make check-brr, equals: "0x2d9" }
  - serial:   { cmd: ./build/firmware, expect: "OK" }
  - timing:   { cmd: ./build/firmware, max_ms: 5000 }
forbidden:
  - pattern: "Makefile"
```

断言失败 → 任务失败；断言无法执行 → 环境故障（与模型能力解耦）。

### Layer 4 · Export（导出层）

同一份轨迹导出两种格式：**训练数据**（SFT 正样本 / RL 含失败与归因）与**评测基准**。

---

## 3. 快速开始

```bash
git clone https://github.com/WuXiaoMuer/agent-longhorizon-data.git
cd agent-longhorizon-data

# 跑通一个任务
python -m runner.cli run tasks/embedded/uart-baud-fix/task.yaml --agent fix

# 对照：Agent 不做任何修改
python -m runner.cli run tasks/embedded/uart-baud-fix/task.yaml --agent noop

# 跑自测
python tests/test_m1.py        # 单任务端到端
python tests/test_m2_suite.py  # 任务集级别

# 批量执行整个任务集
python tasks/embedded/_common/run_all.py --agent fix

# 导出数据集（SFT / RL / benchmark）
python -m runner.exporter_cli --agent fix --out exports/
```

首次运行需要 `pip install pyyaml`。

---

## 4. 目录结构

```
agent-longhorizon-data/
├── README.md
├── COMPETITIONS.md          # 外部活动相关材料索引
├── docs/                    设计文档
│   ├── task-schema.md       任务定义规范与 reset 契约
│   ├── trace-format.md      轨迹格式规范
│   └── decisions.md         设计决策记录（ADR）
├── runner/                  环境层 / 记录层 / 验证层 / 导出层 / CLI
│   ├── environment.py       Workspace、reset、执行、副作用 diff
│   ├── recorder.py          Recorder：动作 → 结构化 Turn
│   ├── verifier.py          Verifier：断言执行与判定
│   ├── exporter.py          Exporter：SFT / RL / benchmark 三格式导出
│   ├── sglang_agent.py      SGLang 驱动的长程 Agent
│   ├── exporter_cli.py      导出器 CLI
│   └── cli.py               执行器
├── tasks/embedded/            10 个嵌入式固件调试任务
│   ├── uart-baud-fix/        每个任务一个目录
│   │   ├── task.yaml         任务定义（含断言集）
│   │   └── template/         可编译的最小固件工程
│   └── _common/              任务生成器、参考解法、批量执行器
├── deploy/                  部署与演示材料
│   ├── run.sh               一键启动脚本
│   ├── Dockerfile
│   └── docs/demo-video-script.md
├── competition/proposals/   课题提案材料
└── tests/                   自测
    ├── test_m1.py            单任务端到端（6 项）
    ├── test_m2_suite.py      任务集级别（7 项）
    └── test_m3_export.py     导出层（9 项）
```

---

## 5. 当前实现

| 能力 | 验证方式 | 结果 |
|---|---|---|
| reset 契约 | 两次独立运行初始哈希一致 | ✅ |
| PASS / FAIL 区分 | fix agent vs noop agent | ✅ |
| 断言不被欺骗 | 注释含目标值时断言仍失败 | ✅ |
| forbidden 拦截 | 修改 Makefile 被判失败 | ✅ |
| 副作用入轨 | 每轮携带 files_changed + state_hash | ✅ |
| 跨平台执行 | Windows 下用 POSIX shell 保证行为一致 | ✅ |
| 任务集规模 | 10 个嵌入式任务 | ✅ |
| 任务可解性 | 参考解法 10/10 PASS | ✅ |
| 断言区分力 | noop agent 10/10 FAIL，0 误通过 | ✅ |
| 数据导出 | SFT / RL / benchmark 三格式 | ✅ |

任务集详见 [docs/task-suite.md](docs/task-suite.md)，
导出格式详见 [docs/export-format.md](docs/export-format.md)。

---

## 6. 路线图

| 阶段 | 目标 | 状态 |
|---|---|---|
| M0 | 仓库骨架、设计文档、任务 schema | ✅ 完成 |
| M1 | 单任务跑通：reset → 执行 → 记录 → 验证 | ✅ 完成 |
| M2 | 嵌入式任务集 ≥ 10 条，覆盖编译/烧录/串口/时序 | ✅ 完成 |
| M3 | 导出 SFT 与 benchmark 双格式，附复现脚本 | ✅ 完成 |
| M4 | 无硬件环境（QEMU）全链路复现验证 | 待办 |

---

## 7. 开放问题

1. **可重置边界**：文件系统快照是否足够？外设寄存器、Flash 磨损、串口缓冲要不要一起建模？
2. **保真 vs 成本**：QEMU 与真板的轨迹分布差异有多大，是否需要混合采集？
3. **失败归因**：能否自动区分「模型决策错误」与「环境不可观测」——这直接决定数据能否用于训练。

---

## 8. 许可

Apache-2.0

---

<sub>作者：[雾削木](https://github.com/WuXiaoMuer) · 2026</sub>
