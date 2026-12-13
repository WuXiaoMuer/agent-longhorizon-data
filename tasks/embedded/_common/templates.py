"""嵌入式任务集：统一的固件模板工厂。

每个任务复用同一套 host-sim 基础设施，只在「注入的缺陷」与「断言集」上不同。
这样做的好处：
  1. 每个任务都是独立快照，reset 后哈希一致
  2. 缺陷注入方式统一，难度可比
  3. 全部可在无硬件环境编译运行
"""

from __future__ import annotations

# 共享的 C 源文件模板

UART_H = r"""#ifndef UART_H
#define UART_H

#include <stdint.h>

#define RCC_BASE        0x40023800UL
#define USART1_BASE     0x40011000UL

#define RCC_APB2ENR_USART1EN  (1UL << 4)
#define USART_CR1_TE          (1UL << 3)
#define USART_CR1_RE          (1UL << 2)
#define USART_CR1_UE          (1UL << 13)
#define USART_SR_TXE          (1UL << 7)
#define USART_SR_RXNE         (1UL << 5)

typedef struct {
    volatile uint32_t SR;
    volatile uint32_t DR;
    volatile uint32_t BRR;
    volatile uint32_t CR1;
} USART_TypeDef;

typedef struct {
    volatile uint32_t CR;
    volatile uint32_t PLLCFGR;
    volatile uint32_t CFGR;
    volatile uint32_t CIR;
    volatile uint32_t AHB1RSTR;
    volatile uint32_t AHB2RSTR;
    volatile uint32_t AHB3RSTR;
    uint32_t RESERVED0;
    volatile uint32_t APB1RSTR;
    volatile uint32_t APB2RSTR;
    uint32_t RESERVED1[2];
    volatile uint32_t AHB1ENR;
    volatile uint32_t AHB2ENR;
    volatile uint32_t AHB3ENR;
    uint32_t RESERVED2;
    volatile uint32_t APB1ENR;
    volatile uint32_t APB2ENR;
} RCC_TypeDef;

#ifdef HOST_SIM
extern USART_TypeDef g_usart1_sim;
extern RCC_TypeDef   g_rcc_sim;
#define RCC              (&g_rcc_sim)
#define USART1           (&g_usart1_sim)
#else
#define RCC              ((RCC_TypeDef *)RCC_BASE)
#define USART1           ((USART_TypeDef *)USART1_BASE)
#endif

void uart1_init(void);
void uart1_send(const char *s);
int  uart1_recv_byte(void);
void gpio_config_uart1(void);
void uart_tx_tap(uint8_t byte);

#endif /* UART_H */
"""

HOST_SIM_C = r"""/* 宿主机构建下的外设寄存器内存后备。
 *
 * 真实硬件上 USART1 位于 0x40011000，直接读写即可。
 * 在 PC 上跑测试时，该地址不可访问，因此把寄存器映射到进程内存，
 * 让同一份驱动代码可以在无硬件环境下编译运行与验证。
 */
#ifdef HOST_SIM

#include "uart.h"

USART_TypeDef g_usart1_sim;
RCC_TypeDef   g_rcc_sim;

#endif /* HOST_SIM */
"""

MAIN_C = r"""#include <stdio.h>
#include <string.h>
#include "uart.h"

/* 测试桩：模拟 GPIO 配置，便于无硬件环境编译 */
void gpio_config_uart1(void) {
    /* 真实工程中配置 PA9/PA10，此处为空实现 */
}

/* 测试桩：把串口实际发出的字节转发到 stdout。
 * 注意：它只反映 uart1_send() 真正写进 DR 的数据，
 * 因此如果 uart1_send 本身被绕过，这里不会有输出。 */
void uart_tx_tap(uint8_t byte) {
    fputc((int)byte, stdout);
    fflush(stdout);
}

/* 测试桩：模拟 USART 硬件在发送缓冲空时置位 TXE。
 * 真实硬件由外设自动置位，这里用软件模拟，使 uart1_send 的
 * 轮询循环能够正常退出——否则无硬件环境下会死等。 */
static void simulate_txe_ready(void) {
    USART1->SR |= USART_SR_TXE;
}

/* 固件行为表：不同任务注入不同缺陷 */
#include "app_config.h"

int main(void) {
    simulate_txe_ready();
    uart1_init();

    const char *rx = "PING\r\n";
    if (strncmp(rx, "PING", 4) == 0) {
        APP_BEHAVIOR();
    }
    return 0;
}
"""

MAKEFILE = r"""CC      ?= cc
CFLAGS  ?= -std=c11 -Wall -Wextra -Iinclude -O2 -DHOST_SIM
TARGET  := build/firmware

SRCS := src/uart.c src/main.c src/host_sim.c
OBJS := $(SRCS:src/%.c=build/%.o)

.PHONY: all clean run check-brr check-brr-value

all: $(TARGET)

$(TARGET): $(OBJS)
	@mkdir -p $(dir $@)
	$(CC) $(OBJS) -o $@
	@echo "BUILD OK -> $(TARGET)"

build/%.o: src/%.c
	@mkdir -p build
	$(CC) $(CFLAGS) -c $< -o $@

# 读取 USART1->BRR 的实际赋值（只匹配代码行，忽略注释）
check-brr:
	@python -c "import re,pathlib;t=pathlib.Path('src/uart.c').read_text(encoding='utf-8');m=re.search(r'BRR\s*=\s*(0x[0-9A-Fa-f]+|\d+)',t);print(m.group(1) if m else 'NOT_FOUND')"

# 读取 USART1->CR1 的实际赋值
check-cr1:
	@python -c "import re,pathlib;t=pathlib.Path('src/uart.c').read_text(encoding='utf-8');m=re.search(r'CR1\s*=\s*(0x[0-9A-Fa-f]+|[A-Z_0-9| ]+)',t);print(m.group(1).strip() if m else 'NOT_FOUND')"

run: $(TARGET)
	@./$(TARGET)

clean:
	rm -rf build
"""
