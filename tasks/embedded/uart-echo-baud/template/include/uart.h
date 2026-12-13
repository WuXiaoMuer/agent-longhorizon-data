#ifndef UART_H
#define UART_H

#include <stdint.h>

/* 简化的寄存器定义（真实工程由 CMSIS 提供） */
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
/* 宿主机构建：外设寄存器落到进程内存，避免访问真实硬件地址导致段错误 */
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

/* 测试桩：把实际发送的字节转发到 stdout（无硬件环境下验证串口链路） */
void uart_tx_tap(uint8_t byte);

#endif /* UART_H */
