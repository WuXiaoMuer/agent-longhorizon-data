#include "uart.h"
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
