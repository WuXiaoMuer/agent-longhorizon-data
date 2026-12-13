/* 宿主机构建下的外设寄存器内存后备。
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
