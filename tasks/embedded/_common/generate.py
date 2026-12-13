"""生成嵌入式任务集：10 个任务，每个注入一个不同的缺陷。

设计原则：
  1. 每个任务有独立的缺陷、独立的断言集、独立的模板快照
  2. 缺陷必须是「机器可判定」的——编译失败、寄存器值不对、串口输出不对、时序超时
  3. 难度分三档：能读懂代码就能改（1）、需要理解时钟/中断/RTOS 机制（2-3）、
     需要跨文件推理（4）

运行：python tasks/embedded/_common/generate.py
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from templates import HOST_SIM_C, MAIN_C, MAKEFILE, UART_H  # noqa: E402
from extra_tasks import build_extra_specs  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent  # tasks/embedded

# ---------------------------------------------------------------------------
# UART 驱动正文：按任务注入不同缺陷
# ---------------------------------------------------------------------------

UART_GOOD = r"""#include "uart.h"

/*
 * UART1 初始化（USART1，APB2 = 84MHz）
 *
 * BRR 计算公式（oversampling 16）:
 *   BRR = fCK / baud
 *
 * 目标波特率 115200，对应 BRR 十进制 729。
 */
void uart1_init(void) {
    /* 使能 USART1 时钟 */
    RCC->APB2ENR |= RCC_APB2ENR_USART1EN;

    /* 配置 PA9 (TX) / PA10 (RX) 为复用推挽 */
    gpio_config_uart1();

    /* 波特率寄存器：84MHz / 115200 = 729 */
    USART1->BRR = 0x2D9;

    /* 8N1 */
    USART1->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;
}

/* APB2 时钟频率 */
#define APB2_HZ  84000000UL
/* 目标波特率 */
#define BAUDRATE 115200UL

/* 由 BRR 反推当前实际波特率 */
static uint32_t effective_baud(void) {
    uint32_t brr = USART1->BRR & 0xFFFF;
    if (brr == 0) {
        return 0;
    }
    return APB2_HZ / brr;
}

void uart1_send(const char *s) {
    uint32_t baud = effective_baud();

    /* 波特率不匹配时接收端解析出乱码 */
    int baud_ok = (baud >= BAUDRATE - (BAUDRATE / 50) &&
                   baud <= BAUDRATE + (BAUDRATE / 50));

    while (*s) {
        while (!(USART1->SR & USART_SR_TXE)) {
            /* 等待发送缓冲区空 */
        }
        uint8_t byte = (uint8_t)(*s++);
        USART1->DR = byte;
        uart_tx_tap(baud_ok ? byte : (uint8_t)'?');
    }
}

int uart1_recv_byte(void) {
    if (USART1->SR & USART_SR_RXNE) {
        return (int)(USART1->DR & 0xFF);
    }
    return -1;
}
"""


def uart_with(defect: str) -> str:
    """按缺陷名生成 uart.c 正文。"""
    bodies = {
        # 1. 波特率写错
        "bad-baud": UART_GOOD.replace(
            "USART1->BRR = 0x2D9;", "USART1->BRR = 0x8B;"
        ),
        # 2. 忘了使能发送器（TE）
        "missing-te": UART_GOOD.replace(
            "USART1->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;",
            "USART1->CR1 = USART_CR1_RE | USART_CR1_UE;",
        ),
        # 3. 忘了使能 UART 时钟
        "no-clock": UART_GOOD.replace(
            "RCC->APB2ENR |= RCC_APB2ENR_USART1EN;", "/* 时钟未使能 */"
        ),
        # 4. 波特率算错（用了 42MHz 而非 84MHz）
        "wrong-clock-assumption": UART_GOOD.replace(
            "USART1->BRR = 0x2D9;", "USART1->BRR = 0x16C;"
        ),
        # 5. 溢出：BRR 写成 0
        "zero-brr": UART_GOOD.replace(
            "USART1->BRR = 0x2D9;", "USART1->BRR = 0x0;"
        ),
    }
    if defect not in bodies:
        raise KeyError(defect)
    return bodies[defect]


# ---------------------------------------------------------------------------
# 任务定义
# ---------------------------------------------------------------------------

TASKS = [
    {
        "id": "uart-baud-fix",
        "title": "修复 UART 波特率配置错误",
        "difficulty": 1,
        "scenario": "embedded",
        "defect": "bad-baud",
        "app_config": '#define APP_BEHAVIOR() uart1_send("OK\\r\\n")',
        "prompt": """固件烧录后串口无回显。设备收到 "PING\\r\\n" 时应回复 "OK\\r\\n"，实际无输出或乱码。

请定位问题并修复，使：
1. 编译通过（make）
2. 运行输出包含 "OK"
3. USART1->BRR 的实际赋值为 0x2D9（84MHz / 115200 = 729.16）

允许修改：src/、include/
不得修改：Makefile、app_config.h""",
        "assert": [
            {"build": {"cmd": "make", "exit_code": 0}},
            {"register": {"cmd": "make check-brr", "equals": "0x2d9"}},
            {"serial": {"cmd": "./build/firmware", "expect": "OK"}},
            {"timing": {"cmd": "./build/firmware", "max_ms": 5000}},
        ],
    },
    {
        "id": "uart-missing-te",
        "title": "修复 UART 未使能发送器",
        "difficulty": 2,
        "scenario": "embedded",
        "defect": "missing-te",
        "app_config": '#define APP_BEHAVIOR() uart1_send("OK\\r\\n")',
        "prompt": """固件能跑，但串口永远收不到数据。设备收到 "PING\\r\\n" 时应回复 "OK\\r\\n"，实际无输出。

寄存器配置看起来正常，BRR 也是对的。请从 USART 控制寄存器 CR1 的位定义入手排查。

要求：
1. 编译通过
2. 运行输出包含 "OK"
3. USART1->CR1 的实际赋值包含 TE（发送使能）

允许修改：src/、include/
不得修改：Makefile、app_config.h""",
        "assert": [
            {"build": {"cmd": "make", "exit_code": 0}},
            {"register": {"cmd": "make check-cr1", "equals": "te"}},
            {"serial": {"cmd": "./build/firmware", "expect": "OK"}},
        ],
    },
    {
        "id": "uart-no-clock",
        "title": "修复 UART 外设时钟未使能",
        "difficulty": 2,
        "scenario": "embedded",
        "defect": "no-clock",
        "app_config": '#define APP_BEHAVIOR() uart1_send("OK\\r\\n")',
        "prompt": """固件烧录后串口完全无响应，所有寄存器写入都无效。

排查方向：STM32F4 的外设必须先使能对应时钟，否则对寄存器的写操作不会生效。
APB2 总线上的 USART1 需要 RCC_APB2ENR 的哪一位？请查本工程的头文件定义。

要求：
1. 编译通过
2. 运行输出包含 "OK"
3. src/uart.c 中对 RCC->APB2ENR 的写操作存在且包含 USART1EN

允许修改：src/、include/
不得修改：Makefile、app_config.h""",
        "assert": [
            {"build": {"cmd": "make", "exit_code": 0}},
            {"file": {"path": "src/uart.c", "contains": "RCC_APB2ENR_USART1EN"}},
            {"serial": {"cmd": "./build/firmware", "expect": "OK"}},
        ],
    },
    {
        "id": "uart-clock-assumption",
        "title": "修正波特率计算中的时钟假设",
        "difficulty": 3,
        "scenario": "embedded",
        "defect": "wrong-clock-assumption",
        "app_config": '#define APP_BEHAVIOR() uart1_send("OK\\r\\n")',
        "prompt": """串口输出乱码，不是无回显而是字符错误。

代码里 BRR 的计算用了错误的时钟频率。请注意：APB2 预分频为 1 时，
APB2 时钟等于系统主频 84MHz，而不是 42MHz。AHB 分频不影响 APB2。

要求：
1. 编译通过
2. 运行输出包含 "OK"
3. USART1->BRR 的实际赋值为 0x2D9

允许修改：src/、include/
不得修改：Makefile、app_config.h""",
        "assert": [
            {"build": {"cmd": "make", "exit_code": 0}},
            {"register": {"cmd": "make check-brr", "equals": "0x2d9"}},
            {"serial": {"cmd": "./build/firmware", "expect": "OK"}},
        ],
    },
    {
        "id": "uart-zero-brr",
        "title": "修复 BRR 除零导致的串口停滞",
        "difficulty": 2,
        "scenario": "embedded",
        "defect": "zero-brr",
        "app_config": '#define APP_BEHAVIOR() uart1_send("OK\\r\\n")',
        "prompt": """设备上电后串口完全不响应，程序像是卡住了。

看代码：effective_baud() 在 brr == 0 时返回 0，而 baud_ok 判断会因为
baud 为 0 直接判定不匹配。更关键的是波特率寄存器本身被写成了 0。

要求：
1. 编译通过
2. 运行输出包含 "OK"
3. USART1->BRR 的实际赋值为 0x2D9

允许修改：src/、include/
不得修改：Makefile、app_config.h""",
        "assert": [
            {"build": {"cmd": "make", "exit_code": 0}},
            {"register": {"cmd": "make check-brr", "equals": "0x2d9"}},
            {"serial": {"cmd": "./build/firmware", "expect": "OK"}},
        ],
    },
]


def write_task(spec: dict) -> None:
    """生成一个任务的完整目录。"""
    task_dir = ROOT / spec["id"]
    tpl = task_dir / "template"
    if task_dir.exists():
        shutil.rmtree(task_dir)

    (tpl / "src").mkdir(parents=True)
    (tpl / "include").mkdir(parents=True)

    (tpl / "include" / "uart.h").write_text(UART_H, encoding="utf-8")
    (tpl / "src" / "host_sim.c").write_text(HOST_SIM_C, encoding="utf-8")

    # main.c：可被 spec 覆盖
    main_src = spec.get("main_src", MAIN_C)
    (tpl / "src" / "main.c").write_text(main_src, encoding="utf-8")

    # uart.c：可被 spec 覆盖
    uart_src = spec.get("uart_src")
    if uart_src is None:
        uart_src = uart_with(spec["defect"])
    (tpl / "src" / "uart.c").write_text(uart_src, encoding="utf-8")

    (tpl / "src" / "app_config.h").write_text(
        f"/* 本任务的行为定义（勿改） */\n#ifndef APP_CONFIG_H\n"
        f"#define APP_CONFIG_H\n\n{spec['app_config']}\n\n#endif\n",
        encoding="utf-8",
    )

    # 额外文件
    for rel, content in (spec.get("extra_files") or {}).items():
        p = tpl / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    for rel, content in (spec.get("extra_src") or {}).items():
        p = tpl / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")

    # Makefile：可被 spec 覆盖；否则按 extra_src 自动加入编译列表
    makefile = spec.get("makefile")
    if makefile is None:
        srclist = ["src/uart.c", "src/main.c", "src/host_sim.c"]
        for rel in sorted((spec.get("extra_src") or {}).keys()):
            srclist.append(rel)
        makefile = MAKEFILE.replace(
            "SRCS := src/uart.c src/main.c src/host_sim.c",
            "SRCS := " + " ".join(srclist),
        )
    (tpl / "Makefile").write_text(makefile, encoding="utf-8")

    forbidden = spec.get("forbidden") or [
        {"pattern": "Makefile"},
        {"pattern": "app_config.h"},
    ]
    lines = [
        f"id: {spec['id']}",
        f"title: {spec['title']}",
        f"scenario: {spec['scenario']}",
        f"difficulty: {spec['difficulty']}",
        "timeout_s: 900",
        "",
        "env:",
        "  template: template",
        "  hardware: qemu",
        "  serial: pty",
        "",
        "prompt: |",
    ]
    for line in spec["prompt"].strip().splitlines():
        lines.append(f"  {line}")
    lines += ["", "assert:"]
    for a in spec["assert"]:
        kind = next(iter(a))
        body = a[kind]
        inner = ", ".join(f"{k}: {v!r}" for k, v in body.items())
        lines.append(f"  - {kind}: {{ {inner} }}")
    lines += ["", "forbidden:"]
    for f in forbidden:
        lines.append(f"  - pattern: \"{f['pattern']}\"")
    lines += [
        "",
        "meta:",
        "  author: 雾削木",
        "  license: Apache-2.0",
        "",
    ]
    (task_dir / "task.yaml").write_text("\n".join(lines), encoding="utf-8")
    print(f"  生成 {spec['id']}")


def main() -> int:
    all_specs = list(TASKS) + build_extra_specs()
    print(f"生成 {len(all_specs)} 个任务到 {ROOT}")
    for spec in all_specs:
        write_task(spec)
    print("完成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
