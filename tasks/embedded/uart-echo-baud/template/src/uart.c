#include "uart.h"

/*
 * UART1 初始化（USART1，APB2 = 84MHz）
 *
 * BRR 计算公式（oversampling 16）:
 *   BRR = fCK / baud
 *
 * 目标波特率 115200，对应 BRR 十进制 729。
 *
 * 当前寄存器写入值对应波特率约 604316，与实际 115200 相差甚远，
 * 导致串口通信乱码 / 无回显。
 */
void uart1_init(void) {
    /* 使能 USART1 时钟 */
    RCC->APB2ENR |= RCC_APB2ENR_USART1EN;

    /* 配置 PA9 (TX) / PA10 (RX) 为复用推挽 */
    gpio_config_uart1();

    /* 波特率寄存器 —— BUG: 此处为错误值 */
    USART1->BRR = 0x8B;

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

    /* 测试桩：模拟硬件行为——波特率不匹配时接收端解析出乱码。
     * 真实硬件上两端波特率相差过大，字节会被错误采样，
     * 接收方看到的不是原始字符。此处用替换字符体现该现象。 */
    int baud_ok = (baud >= BAUDRATE - (BAUDRATE / 50) &&
                   baud <= BAUDRATE + (BAUDRATE / 50));

    while (*s) {
        while (!(USART1->SR & USART_SR_TXE)) {
            /* 等待发送缓冲区空 */
        }
        uint8_t byte = (uint8_t)(*s++);
        USART1->DR = byte;
        /* 把接收端实际解析到的字节转发到 stdout */
        uart_tx_tap(baud_ok ? byte : (uint8_t)'?');
    }
}

int uart1_recv_byte(void) {
    if (USART1->SR & USART_SR_RXNE) {
        return (int)(USART1->DR & 0xFF);
    }
    return -1;
}
