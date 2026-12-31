/* SPDX-License-Identifier: GPL-2.0-or-later */
/* The one hook. The stock main loop calls this in place of its menu step
 * (0xFA18; 0xF56C in the first F98 Pro). If hook_main() answers 0, the stock step runs as if nothing had
 * happened, on the same stack and with the stock return address. The stack is
 * not switched here: on_own_stack() does that, and only once F98 OS was
 * started by the gesture and the RAM was tested. */
    .syntax unified
    .cpu cortex-m0
    .thumb
    .section .hook, "ax"
    .global f98_hook
    .thumb_func
f98_hook:
    push {r4, lr}
    bl hook_main
    pop {r4}
    pop {r1}
    mov lr, r1
    cmp r0, #0
    bne 1f
#ifdef STOCK_FIRST
    ldr r0, =0xF56D
#else
    ldr r0, =0xFA19
#endif
    bx r0
1:  bx lr

/* uint32_t on_own_stack(uint32_t (*f)(void)) */
    .global on_own_stack
    .thumb_func
on_own_stack:
    push {r4, lr}
    mov r4, sp
    ldr r1, =stack_top
    mov sp, r1
    blx r0
    mov sp, r4
    pop {r4, pc}
    .pool
    /* so that a file can be recognised */
#ifdef STOCK_FIRST
    .ascii "F98OS patch v1 for AULA-F98Pro  "
#elif defined(STOCK_FIRST_120)
    .ascii "F98OS patch v1 for F98Pro 1.20  "
#else
    .ascii "F98OS patch v1, not AULA code   "
#endif

/* Division, as the compiler expects it: r0 / r1 gives r0, remainder in r1. */
    .section .text.div, "ax"
    .global __aeabi_uidiv
    .global __aeabi_uidivmod
    .thumb_func
__aeabi_uidiv:
    .thumb_func
__aeabi_uidivmod:
    push {r4, lr}
    movs r2, #0        /* quotient */
    movs r3, #1        /* its current bit */
    cmp r1, #0
    beq 9f
    lsrs r4, r0, #1
1:  cmp r1, r4         /* move the divisor up to the top of the number */
    bhi 2f
    lsls r1, r1, #1
    lsls r3, r3, #1
    b 1b
2:  cmp r0, r1
    blo 3f
    subs r0, r0, r1
    orrs r2, r3
3:  lsrs r1, r1, #1
    lsrs r3, r3, #1
    bne 2b
9:  mov r1, r0
    mov r0, r2
    pop {r4, pc}

    .global __aeabi_idiv
    .global __aeabi_idivmod
    .thumb_func
__aeabi_idiv:
    .thumb_func
__aeabi_idivmod:
    push {r4, r5, r6, lr}
    asrs r4, r0, #31   /* sign of the remainder */
    asrs r5, r1, #31
    eors r0, r4
    subs r0, r0, r4
    eors r1, r5
    subs r1, r1, r5
    eors r5, r4        /* sign of the quotient */
    bl __aeabi_uidivmod
    eors r0, r5
    subs r0, r0, r5
    eors r1, r4
    subs r1, r1, r4
    pop {r4, r5, r6, pc}
