#include "sensor.h"

/* 传感器实现：本文件没有被加入 Makefile 的编译列表，
 * 导致链接期出现 undefined reference。 */

static int g_ready = 0;

void sensor_init(void) {
    g_ready = 1;
}

int sensor_read_raw(void) {
    return g_ready ? 42 : -1;
}
