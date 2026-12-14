/* The mode-bytes probe: the Firmware page shows whether two bytes of the saved settings survive.
 *
 * The page's draw function reaches it by a branch, with r0 = its eight-byte
 * text buffer, r1 = "%s", r2 = the installed version string and r8 = the same
 * buffer. The routine makes the stock call, so the buffer holds the version.
 * It then reads the two bytes at CONFIG+0xb1c and CONFIG+0xb1d, which are in
 * the last part of the saved settings block and have no settings accessor.
 * If they already hold a5 5a, they came back from the flash, and the routine
 * writes the letter d after the version. If not, it writes a5 5a, asks for a
 * settings save, and writes the letter c. The page's code resumes at
 * 0x8003948a. r0 to r3 are scratch at that point. The save request is a C
 * function, so the buffer and its index are kept across it. Stock L6max
 * v1.10 addresses; docs/porting.md has the reading.
 */
    .syntax unified
    .thumb
    .section .text.mode_probe, "ax", %progbits
    .global mode_probe
    .type mode_probe, %function
    .thumb_func
mode_probe:
    bl      stock_formatter     /* the stock formatter, with the page's r0, r1 and r2 */
    mov     r1, r8               /* the page's text buffer */
    movs    r2, #0
1:  ldrb    r3, [r1, r2]
    cbz     r3, 2f               /* the end of the version */
    adds    r2, #1
    b       1b
2:  movw    r0, #0xaa0
    movt    r0, #0x8046          /* CONFIG+0xb1c, the first candidate byte */
    ldrb    r3, [r0]
    cmp     r3, #0xa5
    bne     3f
    ldrb    r3, [r0, #1]
    cmp     r3, #0x5a
    beq     4f                   /* both bytes came back from the flash */
3:  movs    r3, #0xa5
    strb    r3, [r0]
    movs    r3, #0x5a
    strb    r3, [r0, #1]
    push    {r1, r2}            /* the save request keeps neither the buffer nor its index */
    bl      settings_save       /* ask for a settings save */
    pop     {r1, r2}
    movs    r3, #0x63            /* 'c' */
    b       5f
4:  movs    r3, #0x64            /* 'd' */
5:  strb    r3, [r1, r2]
    adds    r2, #1
    movs    r3, #0               /* the terminator */
    strb    r3, [r1, r2]
    ldr.w   pc, .Lresume         /* back into the page's code */
    .balign 4
.Lresume:
    .word   0x8003948b           /* 0x8003948a with the Thumb bit */
