/* The version label: the Firmware page's stock version with the letter c appended.
 *
 * The page's draw function calls the stock formatter at 0x8009211c, which
 * leaves the version in an eight-byte text buffer that r8 points to. This
 * routine makes that same call with the same arguments in r0, r1 and r2, then
 * writes the letter and a terminator after the version. The page's code
 * resumes at 0x8003948a. Stock L6max v1.10 addresses; docs/porting.md has the
 * reading.
 */
    .syntax unified
    .thumb
    .section .text.version_label, "ax", %progbits
    .global version_label
    .type version_label, %function
    .thumb_func
version_label:
    movw    r3, #0x211d          /* the stock formatter, 0x8009211c, with the Thumb bit */
    movt    r3, #0x8009
    blx     r3                   /* r3 is free here; the call uses r0, r1 and r2 */
    mov     r1, r8               /* the page's text buffer */
    movs    r2, #0
1:  ldrb    r3, [r1, r2]
    cbz     r3, 2f               /* the end of the version */
    adds    r2, #1
    b       1b
2:  movs    r3, #0x63            /* 'c' */
    strb    r3, [r1, r2]
    adds    r2, #1
    movs    r3, #0               /* the terminator */
    strb    r3, [r1, r2]
    ldr.w   pc, .Lresume         /* back into the page's code */
    .balign 4
.Lresume:
    .word   0x8003948b           /* 0x8003948a with the Thumb bit */
