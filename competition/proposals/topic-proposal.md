# 课题提案

> 面向外部开源活动提交的主选方向提案。
> 提交版（受平台 1024 字符限制）与展开版（本文件）分离保存。
> 公开身份：GitHub [@WuXiaoMuer](https://github.com/WuXiaoMuer)

---

## 一、方向选择

我日常就在生产这类数据，只是还没有把它工具化。

我是一名开发者，从 2016 年开始写代码，主攻 STM32 / ESP32 / RT-Thread 与 AI Agent 工具链。

过去两年我反复做同一件事：让 Agent 在我的真实开发环境里干活——改 STM32 工程、跑编译、
读串口日志、查数据手册、操作浏览器。**最痛的地方不是模型不够强，而是没有可重置、
可复现、可验证的长程任务环境**：跑完一次环境就脏了，失败只剩一段没法回放的记录，
换个模型重跑起点已经不一样。

这正是这个方向要解决的问题。

---

## 二、解题思路：四层架构

```
Layer 4  Export      SFT / RL 轨迹 · 评测基准 · 一键复现脚本
Layer 3  Verify      机器可判定的成功条件
Layer 2  Record      工具调用拦截 → 结构化轨迹
Layer 1  Environment 容器快照 · 工具链 · 虚拟串口 · QEMU
```

### Layer 1 · 环境层

- **工程目录快照**：内容寻址固化初始工作区，`reset()` 后哈希一致
- **工具链固定**：`arm-none-eabi-gcc` / `openocd` / `cmake` 版本锁在镜像内
- **串口虚拟化**：PTY 或 socket 替代真实串口，无硬件环境也能复现
- **硬件替身**：QEMU（STM32 支持板型）或板卡回环，让没有开发板的人也能跑通
- **reset 契约**：`reset()` 之后 `state_hash == initial_hash`，否则判**环境故障**而非模型失败

### Layer 2 · 记录层

拦截并记录每一次工具调用：

```jsonc
{
  "turn": 7,
  "action": "shell",
  "args": { "cmd": "make -j4" },
  "result": { "exit_code": 0, "stdout": "...", "duration_ms": 4213 },
  "side_effects": {
    "files_changed": ["build/firmware.elf"],
    "state_hash_after": "sha256:..."
  }
}
```

**副作用 diff 与状态哈希必须入轨**，否则无法区分「模型做对了」与「环境本来就是对的」。

### Layer 3 · 验证层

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

### Layer 4 · 导出层

同一份轨迹导出两种格式：**训练数据**（SFT 正样本 / RL 含失败与归因）与**评测基准**。

---

## 三、已完成的工作（M1）

仓库：https://github.com/WuXiaoMuer/agent-longhorizon-data

第一个任务 `embedded-uart-echo-baud` 已经端到端跑通：固件波特率配置错误导致串口无回显，
Agent 需定位并修复。链路为 **reset → 执行 → 记录 → 验证 → 导出**。

已验证的能力：

| 能力 | 验证方式 | 结果 |
|---|---|---|
| reset 契约 | 两次独立运行初始哈希一致 | ✅ |
| PASS / FAIL 区分 | fix agent vs noop agent | ✅ |
| 断言不被欺骗 | 注释含目标值时断言仍失败 | ✅ |
| forbidden 拦截 | 修改 Makefile 被判失败 | ✅ |
| 副作用入轨 | 每轮携带 files_changed + state_hash | ✅ |
| 跨平台执行 | Windows 下用 POSIX shell 保证行为一致 | ✅ |

6 项端到端自测全部通过。

---

## 四、相关积累

- **2016 年起持续开发**：Unity 游戏、Web 全栈、嵌入式固件与四层 PCB 设计
- **2026 年全国大学生智能汽车竞赛**（智慧医疗赛项·地瓜机器人组）全国总决赛二等奖
- **长期使用 Agent 做工程落地**（Codex / Claude Code / OpenCode），熟悉工具调用协议、
  上下文管理与失败归因
- **技术内容运营**：B 站 @雾削木，7.8k 粉丝、438 万播放，习惯把工程问题讲清楚并写成可复现文档

---

## 五、希望探索的问题

1. **可重置边界在哪里**：文件系统快照是否足够？外设寄存器、Flash 磨损、串口缓冲
   要不要一起建模？
2. **保真 vs 复现成本**：QEMU 与真板的轨迹分布差异有多大，是否需要混合采集？
3. **失败归因**：能否自动区分「模型决策错误」与「环境不可观测」——
   这直接决定数据能否用于训练。

---

## 六、产出承诺

在社区与 GitHub 双向开源，附安装说明、测试与一键复现脚本。
M1 代码已公开：https://github.com/WuXiaoMuer/agent-longhorizon-data
