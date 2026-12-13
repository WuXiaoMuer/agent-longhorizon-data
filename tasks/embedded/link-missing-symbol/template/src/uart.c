#include "uart.h"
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
