CC      ?= cc
CFLAGS  ?= -std=c11 -Wall -Wextra -Iinclude -O2 -DHOST_SIM
TARGET  := build/firmware

SRCS := src/uart.c src/main.c src/host_sim.c
OBJS := $(SRCS:src/%.c=build/%.o)

.PHONY: all clean run check-brr

all: $(TARGET)

$(TARGET): $(OBJS)
	@mkdir -p $(dir $@)
	$(CC) $(OBJS) -o $@
	@echo "BUILD OK -> $(TARGET)"

build/%.o: src/%.c
	@mkdir -p build
	$(CC) $(CFLAGS) -c $< -o $@

# 读取 USART1->BRR 的实际赋值（只匹配代码行，忽略注释）
check-brr:
	@python -c "import re,pathlib;t=pathlib.Path('src/uart.c').read_text(encoding='utf-8');m=re.search(r'BRR\s*=\s*(0x[0-9A-Fa-f]+|\d+)',t);print(m.group(1) if m else 'NOT_FOUND')"

run: $(TARGET)
	@./$(TARGET)

clean:
	rm -rf build
