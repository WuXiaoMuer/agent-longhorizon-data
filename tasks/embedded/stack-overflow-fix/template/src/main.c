#include <stdio.h>
#include <string.h>
#include "uart.h"
#include "app_config.h"

/* 测试桩：模拟 GPIO 配置，便于无硬件环境编译 */
void gpio_config_uart1(void) {
}

/* 测试桩：把串口实际发出的字节转发到 stdout */
void uart_tx_tap(uint8_t byte) {
    fputc((int)byte, stdout);
    fflush(stdout);
}

static void simulate_txe_ready(void) {
    USART1->SR |= USART_SR_TXE;
}

/* 帧缓冲区：实际只需要 64 字节，这里申请了 8KB 到栈上。
 * 在真实 MCU（栈仅数 KB）上会直接破坏返回地址。 */
static void build_frame(char *out) {
    char frame[8192];
    memset(frame, 'A', sizeof(frame));
    frame[63] = '\0';
    strcpy(out, frame);
}

int main(void) {
    simulate_txe_ready();
    uart1_init();

    char out[128];
    build_frame(out);

    APP_BEHAVIOR();
    return 0;
}
