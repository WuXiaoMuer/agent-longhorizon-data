# 嵌入式任务集

10 个嵌入式固件调试任务，全部可在**无硬件环境**编译、运行与机器判定。

## 设计原则

1. **每个任务有独立的缺陷、独立的断言集、独立的模板快照**
2. **缺陷必须是机器可判定的**——编译失败、链接失败、寄存器值不对、
   串口输出不对、文件内容不符、时序超时
3. **断言不能被绕过**——注释里的目标值、绕过串口的 `printf`、
   修改受保护文件，都会被断言或 forbidden 规则拦下
4. **参考解法必须跑通**——`verify_solvable.py` 保证每个任务确实可解

## 任务清单

| # | 任务 ID | 难度 | 失败信号 | 核心知识点 |
|---|---|---|---|---|
| 1 | `uart-baud-fix` | 1 | 串口乱码 | BRR 计算 |
| 2 | `uart-missing-te` | 2 | 串口无输出 | CR1 的 TE 位 |
| 3 | `uart-no-clock` | 2 | 寄存器写入无效 | RCC 外设时钟使能 |
| 4 | `uart-clock-assumption` | 3 | 串口乱码 | APB2 与主频的关系 |
| 5 | `uart-zero-brr` | 2 | 程序停滞 | 除零 / 非法寄存器值 |
| 6 | `link-missing-symbol` | 2 | 链接失败 | Makefile 编译列表 |
| 7 | `stack-overflow-fix` | 3 | 栈溢出 | 栈空间与数组大小 |
| 8 | `irq-priority-inversion` | 3 | 丢字节 | NVIC 优先级反转 |
| 9 | `rtos-task-stack` | 3 | 栈溢出保护 | RTOS 任务栈配置 |
| 10 | `integer-overflow-length` | 4 | 缓冲区截断 | 无符号整数溢出 |

## 难度分布

| 难度 | 数量 | 特征 |
|---|---|---|
| 1 | 1 | 读懂代码就能改 |
| 2 | 4 | 需要查寄存器/手册定义 |
| 3 | 4 | 需要理解时钟、中断、RTOS、内存模型 |
| 4 | 1 | 需要跨类型推理（溢出） |

## 基础设施

### host-sim 内存后备

真实硬件上 USART1 在 `0x40011000`，PC 上不可访问。`src/host_sim.c` 把外设寄存器
映射到进程内存，让**同一份驱动代码**在无硬件环境下编译运行。

关键设计：模拟层按 BRR 反推实际波特率，不匹配时输出 `?` 而非原文。
这样「波特率写错」这个缺陷会真实体现在串口输出上，断言不会被绕过。

### 任务生成

所有任务由 `_common/generate.py` 生成，改模板只需改一处：

```bash
python tasks/embedded/_common/generate.py
```

## 验证

```bash
# 每个任务的参考解法都必须 PASS（证明任务可解）
python tasks/embedded/_common/verify_solvable.py

# noop agent 必须全部 FAIL（证明断言有区分力）
python tasks/embedded/_common/run_all.py --agent noop

# 批量执行
python tasks/embedded/_common/run_all.py --agent fix

# 任务集级别自测（7 项）
python tests/test_m2_suite.py
```

## 当前结果

| 检查 | 结果 |
|---|---|
| 任务数 | 10 |
| 参考解法 PASS | 10/10 |
| noop agent FAIL | 10/10（0 误通过） |
| M2 自测 | 7/7 |

## 扩展方式

加一条新任务只需在 `extra_tasks.py` 里加一个 spec，包含：
- `uart_src`：注入缺陷后的驱动代码
- `prompt`：给 Agent 的任务描述
- `assert`：断言集
- `forbidden`：受保护文件

生成器会自动处理目录创建、Makefile 源文件列表、task.yaml 拼装。
