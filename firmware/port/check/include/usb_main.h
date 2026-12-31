/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Stand-in for QMK's usb_main.h and ChibiOS' USB driver, for check.sh only. */
#pragma once
#include <stdint.h>
typedef enum { USB_UNINIT, USB_STOP, USB_READY, USB_SELECTED, USB_ACTIVE, USB_SUSPENDED } usbstate_t;
typedef struct {
    usbstate_t state;
    uint16_t status;
} USBDriver;
#define USB_GETSTATUS_REMOTE_WAKEUP_ENABLED 2U
extern USBDriver USBD1;
#define USB_DRIVER USBD1
void usbWakeupHost(USBDriver *usbp);
