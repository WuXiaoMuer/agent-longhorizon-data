#include "uart.h"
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
