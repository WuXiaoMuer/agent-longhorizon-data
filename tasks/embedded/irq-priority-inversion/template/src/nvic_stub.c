#include "nvic_stub.h"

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
