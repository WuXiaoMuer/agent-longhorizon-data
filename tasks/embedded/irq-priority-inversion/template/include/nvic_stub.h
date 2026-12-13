#ifndef NVIC_STUB_H
#define NVIC_STUB_H

#include <stdint.h>

/* 本工程没有真实 NVIC 驱动，用宏模拟优先级设置 */
typedef int IRQn_Type;
#define USART1_IRQn  0

void NVIC_SetPriority(IRQn_Type irq, uint32_t priority);

#endif /* NVIC_STUB_H */
