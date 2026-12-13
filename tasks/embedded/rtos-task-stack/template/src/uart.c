#include <string.h>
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
