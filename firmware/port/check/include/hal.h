/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Stand-in for ChibiOS, for check.sh only; see quantum.h. */
#pragma once
#include <stddef.h>
#include <stdint.h>

typedef int32_t msg_t;
#define TIME_IMMEDIATE 0
#define SPI_DATA_LENGTH(n) ((n) - 1)
enum { SPI_MLSB_MSB, SPI_CPOL_LOW, SPI_CPHA_FALLING };
typedef struct {
    int unit;
} SPIDriver, SerialDriver;
typedef struct {
    uint32_t ctrl0, ctrl1, clkdiv;
} SPIConfig;
typedef struct {
    uint32_t speed, UART_WordLength, UART_StopBits, UART_Parity, UART_FIFOControl, UART_AutoBaudControl,
        UART_Oversampling, UART_HalfDuplexMode;
} SerialConfig;
extern SPIDriver SPID0;
extern SerialDriver SD2;
msg_t spiStart(SPIDriver *, const SPIConfig *);
void spiSend(SPIDriver *, size_t, const void *);
void sdStart(SerialDriver *, const SerialConfig *);
size_t sdWrite(SerialDriver *, const uint8_t *, size_t);
msg_t sdGetTimeout(SerialDriver *, uint32_t);
