#include <stdio.h>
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
