/* The hook at the Firmware page's formatter call, 0x80039486.
 *
 * The page's draw function reaches it by a branch, with r0 = its eight-byte
 * text buffer, r1 = "%s", r2 = the installed version string and r8 = the same
 * buffer. The hook makes the stock call, so the buffer holds the version. It
 * then writes the letter c and a terminator after the version, runs the flash
 * backup once, and resumes at 0x8003948a. r0 to r3 are scratch at that point.
 */
    .syntax unified
    .thumb
    .section .text.label_hook, "ax", %progbits
    .global label_hook
    .type label_hook, %function
    .thumb_func
label_hook:
    movw    r3, #0x211d          /* the stock formatter, 0x8009211c, with the Thumb bit */
    movt    r3, #0x8009
    blx     r3
    mov     r1, r8
    movs    r2, #0
1:  ldrb    r3, [r1, r2]
    cbz     r3, 2f
    adds    r2, #1
    b       1b
2:  movs    r3, #0x63            /* 'c' */
    strb    r3, [r1, r2]
    adds    r2, #1
    movs    r3, #0
    strb    r3, [r1, r2]
    bl      backup_step
    ldr.w   pc, .Lresume
    .balign 4
.Lresume:
    .word   0x8003948b           /* 0x8003948a with the Thumb bit */
