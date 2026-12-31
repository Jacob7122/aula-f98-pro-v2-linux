#pragma once
#include "quantum.h"
typedef struct {
    uint8_t mods, reserved, keys[6];
} report_keyboard_t;
void bluetooth_init(void);
void bluetooth_task(void);
bool bluetooth_is_connected(void);
bool bluetooth_can_send_nkro(void);
uint8_t bluetooth_keyboard_leds(void);
void bluetooth_send_keyboard(report_keyboard_t *report);
void bluetooth_send_consumer(uint16_t usage);
