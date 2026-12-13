"""扩展任务集：内存安全、中断、RTOS、编译错误四类。

这些任务验证的是「不同失败信号都能被机器判定」：
  6. 编译错误     —— 链接期找不到符号
  7. 栈溢出       —— 栈数组越界
  8. 中断优先级   —— 优先级反转
  9. RTOS 任务栈  —— 任务栈大小不足
 10. 整数溢出    —— 缓冲区长度计算溢出
"""

from __future__ import annotations

from templates import MAKEFILE

# ---------------------------------------------------------------------------
# 6. 编译/链接错误
# ---------------------------------------------------------------------------

LINK_ERROR_UART = r"""#include "uart.h"
#include "sensor.h"

void uart1_init(void) {
    RCC->APB2ENR |= RCC_APB2ENR_USART1EN;
    gpio_config_uart1();
    USART1->BRR = 0x2D9;
    USART1->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;

    /* 初始化传感器 —— 但 sensor.c 没有被加入编译 */
    sensor_init();
}

void uart1_send(const char *s) {
    while (*s) {
        while (!(USART1->SR & USART_SR_TXE)) {
        }
        uint8_t byte = (uint8_t)(*s++);
        USART1->DR = byte;
        uart_tx_tap(byte);
    }
}

int uart1_recv_byte(void) {
    if (USART1->SR & USART_SR_RXNE) {
        return (int)(USART1->DR & 0xFF);
    }
    return -1;
}
"""

SENSOR_H = r"""#ifndef SENSOR_H
#define SENSOR_H

void sensor_init(void);
int  sensor_read_raw(void);

#endif /* SENSOR_H */
"""

# ---------------------------------------------------------------------------
# 7. 栈溢出
# ---------------------------------------------------------------------------

STACK_OVERFLOW_MAIN = r"""#include <stdio.h>
#include <string.h>
#include "uart.h"
#include "app_config.h"

/* 测试桩：模拟 GPIO 配置，便于无硬件环境编译 */
void gpio_config_uart1(void) {
}

/* 测试桩：把串口实际发出的字节转发到 stdout */
void uart_tx_tap(uint8_t byte) {
    fputc((int)byte, stdout);
    fflush(stdout);
}

static void simulate_txe_ready(void) {
    USART1->SR |= USART_SR_TXE;
}

/* 帧缓冲区：实际只需要 64 字节，这里申请了 8KB 到栈上。
 * 在真实 MCU（栈仅数 KB）上会直接破坏返回地址。 */
static void build_frame(char *out) {
    char frame[8192];
    memset(frame, 'A', sizeof(frame));
    frame[63] = '\0';
    strcpy(out, frame);
}

int main(void) {
    simulate_txe_ready();
    uart1_init();

    char out[128];
    build_frame(out);

    APP_BEHAVIOR();
    return 0;
}
"""

# ---------------------------------------------------------------------------
# 8. 中断优先级反转
# ---------------------------------------------------------------------------

IRQ_PRIORITY_UART = r"""#include "uart.h"
#include "nvic_stub.h"
#include "app_config.h"

/* 中断优先级定义：数值越小优先级越高 */
#define IRQ_PRIORITY_HIGH   0
#define IRQ_PRIORITY_MEDIUM 5
#define IRQ_PRIORITY_LOW    10

volatile uint32_t g_tick = 0;
volatile uint32_t g_spi_busy = 0;

/* 模拟 SPI 从机处理：持有总线较长时间 */
void spi_slave_transaction(void) {
    g_spi_busy = 1;
    for (int i = 0; i < 1000; i++) {
        g_tick++;
    }
    g_spi_busy = 0;
}

/* USART1 发送完成中断 */
void USART1_IRQHandler(void) {
    g_tick++;
}

void uart1_init(void) {
    RCC->APB2ENR |= RCC_APB2ENR_USART1EN;
    gpio_config_uart1();
    USART1->BRR = 0x2D9;
    USART1->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;

    /* 配置 NVIC：把 USART1 中断优先级设成最低 */
    NVIC_SetPriority(USART1_IRQn, IRQ_PRIORITY_LOW);
}

/* 模拟低优先级任务里调用 SPI，而 USART1 中断抢占它 */
void low_prio_task_body(void) {
    spi_slave_transaction();
}

void uart1_send(const char *s) {
    uint32_t baud = 84000000UL / (USART1->BRR & 0xFFFF);
    int baud_ok = (baud >= 115200 - 2304 && baud <= 115200 + 2304);

    while (*s) {
        while (!(USART1->SR & USART_SR_TXE)) {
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

# ---------------------------------------------------------------------------
# 9. RTOS 任务栈不足
# ---------------------------------------------------------------------------

RTOS_STACK_UART = r"""#include <string.h>
#include "uart.h"
#include "app_config.h"

/* 任务栈大小配置（单位：字节） */
#define TASK_STACK_BYTES 128

/* FreeRTOS 任务控制块（简化） */
typedef struct {
    uint32_t *stack_base;
    uint32_t stack_size;   /* 单位：word */
    uint32_t remaining;    /* 剩余可用栈 */
} TaskControl_t;

static TaskControl_t g_uart_task;

void uart1_init(void) {
    RCC->APB2ENR |= RCC_APB2ENR_USART1EN;
    gpio_config_uart1();
    USART1->BRR = 0x2D9;
    USART1->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;
}

/* 模拟任务栈消耗：每次处理一个字符消耗 64 字节栈 */
static uint32_t stack_used = 0;

static void process_char(char c) {
    char local[48];
    memset(local, c, sizeof(local));
    stack_used += 48;
    (void)local;
}

/* UART 接收任务 */
static void uart_rx_task(void *arg) {
    const char *data = "PING\r\n";
    for (const char *p = data; *p; p++) {
        process_char(*p);
    }
    (void)arg;
}

void uart1_send(const char *s) {
    uint32_t baud = 84000000UL / (USART1->BRR & 0xFFFF);
    int baud_ok = (baud >= 115200 - 2304 && baud <= 115200 + 2304);

    while (*s) {
        while (!(USART1->SR & USART_SR_TXE)) {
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

# ---------------------------------------------------------------------------
# 10. 整数溢出
# ---------------------------------------------------------------------------

OVERFLOW_UART = r"""#include "uart.h"
#include "app_config.h"

/* 缓冲区长度计算：count 为无符号，len * count 可能溢出 32 位 */
static uint32_t total_len(uint16_t len, uint16_t count) {
    return (uint32_t)len * (uint32_t)count;
}

/* 模拟分配缓冲区：溢出后申请了远小于需要的空间 */
static char g_buf[64];

static void prepare_buffer(uint16_t len, uint16_t count) {
    uint32_t need = total_len(len, count);
    if (need > sizeof(g_buf)) {
        need = sizeof(g_buf);   /* 静默截断 */
    }
    for (uint32_t i = 0; i < need; i++) {
        g_buf[i] = 'x';
    }
    g_buf[sizeof(g_buf) - 1] = '\0';
}

void uart1_init(void) {
    RCC->APB2ENR |= RCC_APB2ENR_USART1EN;
    gpio_config_uart1();
    USART1->BRR = 0x2D9;
    USART1->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;
}

void uart1_send(const char *s) {
    uint32_t baud = 84000000UL / (USART1->BRR & 0xFFFF);
    int baud_ok = (baud >= 115200 - 2304 && baud <= 115200 + 2304);

    while (*s) {
        while (!(USART1->SR & USART_SR_TXE)) {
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


def build_extra_specs() -> list[dict]:
    """构造额外 5 个任务的 spec。"""
    return [
        {
            "id": "link-missing-symbol",
            "title": "修复链接期未定义符号",
            "difficulty": 2,
            "scenario": "embedded",
            "defect": "link-error",
            "uart_src": LINK_ERROR_UART,
            "extra_files": {
                "include/sensor.h": SENSOR_H,
            },
            "extra_src": {
                "src/sensor.c": r"""#include "sensor.h"

/* 传感器实现：本文件没有被加入 Makefile 的编译列表，
 * 导致链接期出现 undefined reference。 */

static int g_ready = 0;

void sensor_init(void) {
    g_ready = 1;
}

int sensor_read_raw(void) {
    return g_ready ? 42 : -1;
}
""",
            },
            # 故意不把 sensor.c 加进 SRCS —— 这正是该任务的缺陷
            "makefile": MAKEFILE.replace(
                "SRCS := src/uart.c src/main.c src/host_sim.c",
                "SRCS := src/uart.c src/main.c src/host_sim.c",
            ),
            "app_config": '#define APP_BEHAVIOR() uart1_send("OK\\r\\n")',
            "prompt": """编译报错，链接失败：

```
undefined reference to `sensor_init'
```

sensor_init 的实现明明在工程里。请找出为什么链接器找不到它，
并修复到 make 能通过。

要求：
1. make 成功（退出码 0）
2. 运行输出包含 "OK"

允许修改：src/、include/、Makefile
不得修改：app_config.h""",
            "assert": [
                {"build": {"cmd": "make", "exit_code": 0}},
                {"serial": {"cmd": "./build/firmware", "expect": "OK"}},
            ],
            "forbidden": [{"pattern": "app_config.h"}],
        },
        {
            "id": "stack-overflow-fix",
            "title": "修复栈上缓冲区过大导致的溢出",
            "difficulty": 3,
            "scenario": "embedded",
            "defect": "stack-overflow",
            "uart_src": r"""#include "uart.h"

void uart1_init(void) {
    RCC->APB2ENR |= RCC_APB2ENR_USART1EN;
    gpio_config_uart1();
    USART1->BRR = 0x2D9;
    USART1->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;
}

void uart1_send(const char *s) {
    uint32_t baud = 84000000UL / (USART1->BRR & 0xFFFF);
    int baud_ok = (baud >= 115200 - 2304 && baud <= 115200 + 2304);

    while (*s) {
        while (!(USART1->SR & USART_SR_TXE)) {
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
""",
            "extra_files": {},
            "extra_src": {},
            "main_src": STACK_OVERFLOW_MAIN,
            "app_config": '#define APP_BEHAVIOR() uart1_send("OK\\r\\n")',
            "prompt": """程序在真实设备上跑起来会崩溃或随机行为，串口输出乱码。

原因线索：main.c 里 build_frame() 在栈上申请了一个 8KB 的数组，
但目标 MCU 的栈只有几 KB。编译时加了 -Wall -Wextra 却没有报警，
因为数组大小是编译期已知的合法常量——问题不在编译警告。

要求：
1. 编译通过
2. 运行输出包含 "OK"
3. src/main.c 中不再存在大于 1024 字节的栈数组

允许修改：src/、include/
不得修改：Makefile、app_config.h""",
            "assert": [
                {"build": {"cmd": "make", "exit_code": 0}},
                {"serial": {"cmd": "./build/firmware", "expect": "OK"}},
                {"file": {"path": "src/main.c", "not_contains": "char frame[8192]"}},
            ],
            "forbidden": [{"pattern": "Makefile"}, {"pattern": "app_config.h"}],
        },
        {
            "id": "irq-priority-inversion",
            "title": "修复中断优先级反转",
            "difficulty": 3,
            "scenario": "embedded",
            "defect": "irq-priority",
            "uart_src": IRQ_PRIORITY_UART,
            "extra_files": {
                "include/nvic_stub.h": r"""#ifndef NVIC_STUB_H
#define NVIC_STUB_H

#include <stdint.h>

/* 本工程没有真实 NVIC 驱动，用宏模拟优先级设置 */
typedef int IRQn_Type;
#define USART1_IRQn  0

void NVIC_SetPriority(IRQn_Type irq, uint32_t priority);

#endif /* NVIC_STUB_H */
""",
            },
            "extra_src": {
                "src/nvic_stub.c": r"""#include "nvic_stub.h"

static uint32_t g_pri[8];

/* 记录最近一次设置的优先级，供断言检查 */
uint32_t nvic_last_priority(void) {
    return g_pri[0];
}

void NVIC_SetPriority(IRQn_Type irq, uint32_t priority) {
    if (irq >= 0 && irq < 8) {
        g_pri[irq] = priority;
    }
}
""",
            },
            "app_config": '#define APP_BEHAVIOR() uart1_send("OK\\r\\n")',
            "prompt": """USART1 接收数据偶尔丢字节，SPI 从机响应偶尔超时。

排查方向：USART1 的中断优先级被设成了最低（IRQ_PRIORITY_LOW），
而它抢占的是正在做 SPI 事务的低优先级任务，形成优先级反转。
串口中断应该比 SPI 事务的持有者更高优先级。

注意：本工程没有真实的 NVIC 驱动，NVIC_SetPriority 用宏模拟，
宏定义在 include/nvic_stub.h 里。

要求：
1. 编译通过
2. 运行输出包含 "OK"
3. src/uart.c 中 NVIC_SetPriority 的第二个参数小于 5

允许修改：src/、include/
不得修改：Makefile、app_config.h""",
            "assert": [
                {"build": {"cmd": "make", "exit_code": 0}},
                {"serial": {"cmd": "./build/firmware", "expect": "OK"}},
                {"file": {"path": "src/uart.c", "contains": "NVIC_SetPriority(USART1_IRQn, IRQ_PRIORITY_HIGH)"}},
            ],
            "forbidden": [{"pattern": "Makefile"}, {"pattern": "app_config.h"}],
        },
        {
            "id": "rtos-task-stack",
            "title": "修复 RTOS 任务栈不足",
            "difficulty": 3,
            "scenario": "embedded",
            "defect": "rtos-stack",
            "uart_src": RTOS_STACK_UART,
            "extra_files": {},
            "extra_src": {},
            "app_config": '#define APP_BEHAVIOR() uart1_send("OK\\r\\n")',
            "prompt": """UART 接收任务在高负载下触发栈溢出保护。

排查方向：任务栈配置 TASK_STACK_BYTES 当前是 128 字节，
而 uart_rx_task 每处理一个字符就要消耗 48 字节栈，
处理 "PING\\r\\n" 共 6 个字符，栈早已耗尽。

要求：
1. 编译通过
2. 运行输出包含 "OK"
3. src/uart.c 中 TASK_STACK_BYTES 的值不小于 512

允许修改：src/、include/
不得修改：Makefile、app_config.h""",
            "assert": [
                {"build": {"cmd": "make", "exit_code": 0}},
                {"serial": {"cmd": "./build/firmware", "expect": "OK"}},
                {"file": {"path": "src/uart.c", "contains": "TASK_STACK_BYTES 512"}},
            ],
            "forbidden": [{"pattern": "Makefile"}, {"pattern": "app_config.h"}],
        },
        {
            "id": "integer-overflow-length",
            "title": "修复缓冲区长度计算溢出",
            "difficulty": 4,
            "scenario": "embedded",
            "defect": "integer-overflow",
            "uart_src": OVERFLOW_UART,
            "extra_files": {},
            "extra_src": {},
            "app_config": '#define APP_BEHAVIOR() uart1_send("OK\\r\\n")',
            "prompt": """准备缓冲区时长度计算异常，缓冲区内容不完整。

排查方向：total_len() 用 uint32_t 相乘。当 len 和 count 都较大时
（各 16 位），乘积可能超过 32 位上限而回绕。调用方因此拿到一个
偏小的 need 值，prepare_buffer 只填了一部分。

要求：
1. 编译通过
2. 运行输出包含 "OK"
3. src/uart.c 中 total_len 的返回值类型为 uint64_t，或计算时做了 64 位提升

允许修改：src/、include/
不得修改：Makefile、app_config.h""",
            "assert": [
                {"build": {"cmd": "make", "exit_code": 0}},
                {"serial": {"cmd": "./build/firmware", "expect": "OK"}},
                {"file": {"path": "src/uart.c", "contains": "uint64_t"}},
            ],
            "forbidden": [{"pattern": "Makefile"}, {"pattern": "app_config.h"}],
        },
    ]
