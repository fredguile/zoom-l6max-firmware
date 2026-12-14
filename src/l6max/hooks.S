/* The parts of the added code that are not plain C.
 *
 * label_hook          the Firmware page's formatter call, 0x80039486
 * sa_ramp_original    the stock gain-ramp request, 0x80014000
 * view_draw_original  the stock view drawing, 0x80053c30
 * key_original        Main's key handler, 0x80036a40
 * sa_limit_a, sa_limit_b  the two AUX limiter detectors of the audio code
 *
 * The first four replay the instructions their patch displaced and then
 * leave through an absolute address, so the stock code runs as it did.
 */
    .syntax unified
    .thumb
    .fpu fpv5-d16

/* Leave the routine through the address in the next word. */
    .macro JUMP target
    ldr.w   pc, .Lresume\@
    .balign 4
.Lresume\@:
    .word   \target
    .endm

/* The hook at the Firmware page's formatter call, 0x80039486.
 *
 * The page's draw function reaches it by a branch, with r0 = its eight-byte
 * text buffer, r1 = "%s", r2 = the installed version string and r8 = the same
 * buffer. The hook makes the stock call, so the buffer holds the version. It
 * then writes the letter c and a terminator after the version and resumes at
 * 0x8003948a. r0 to r3 are scratch at that point.
 */
    .section .text.label_hook, "axR", %progbits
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
    JUMP 0x8003948b               /* 0x8003948a with the Thumb bit */

/* The stock gain-ramp request 0x80014000 as it was: its displaced prologue,
 * then the rest of it. Called by the stereo filter that replaces its entry. */
    .section .text.sa_ramp_original, "axR", %progbits
    .global sa_ramp_original
    .type sa_ramp_original, %function
    .thumb_func
sa_ramp_original:
    push    {r4, lr}
    sub     sp, #16
    JUMP 0x80014005               /* 0x80014004 with the Thumb bit */

/* The stock view drawing 0x80053c30 as it was: its displaced prologue, then
 * the rest of it. Called by panel_draw, which replaces its entry. */
    .section .text.view_draw_original, "axR", %progbits
    .global view_draw_original
    .type view_draw_original, %function
    .thumb_func
view_draw_original:
    push    {r4, r5, r6, lr}
    mov     r4, r0
    JUMP 0x80053c35               /* 0x80053c34 with the Thumb bit */

/* Main's key handler 0x80036a40 as it was: its displaced prologue, then the
 * rest of it. Called by key_hook, which replaces its entry. */
    .section .text.key_original, "axR", %progbits
    .global key_original
    .type key_original, %function
    .thumb_func
key_original:
    push.w  {r4, r5, r6, r7, r8, sb, sl, lr}
    JUMP 0x80036a45               /* 0x80036a44 with the Thumb bit */

/* Linked AUX limiter detectors. The copied audio code's two AUX output
 * limiters each read their own side; the master pair's reads the louder of
 * left and right. Each AUX detector loop's
 *   vldr s0,[r5]; bl fabsf; vcmp.f32 s0,s16
 * (r5: this side's sample, r7: its index 0-63, s16: the envelope) becomes a
 * call here. In stereo both loops use the louder of the two sides, so they
 * compute the same gain series and the image holds; otherwise this side
 * alone, as stock. AUX 1's limiter runs first and writes its output over its
 * own block before AUX 2's runs, so AUX 1's routine keeps the louder values
 * in sa_louder for AUX 2's. Returns with the FPSCR flags of vcmp s0,s16,
 * which the loop reads with vmrs. Clobbers r0 and s2, which the loops do not
 * keep across the call. */
    .macro STEREO_OR skip
    movw    r0, #:lower16:aux_mode
    movt    r0, #:upper16:aux_mode
    ldr     r0, [r0]
    cbz     r0, \skip
    .endm

    .section .text.sa_limit_a, "axR", %progbits
    .global sa_limit_a
    .type sa_limit_a, %function
    .thumb_func
sa_limit_a:                  /* AUX 1's loop: AUX 2's block follows at +0x100 */
    vldr    s0, [r5]
    vabs.f32 s0, s0
    STEREO_OR 1f
    vldr    s2, [r5, #0x100]
    vabs.f32 s2, s2
    vmaxnm.f32 s0, s0, s2
    movw    r0, #:lower16:sa_louder
    movt    r0, #:upper16:sa_louder
    add.w   r0, r0, r7, lsl #2
    vstr    s0, [r0]
1:  vcmp.f32 s0, s16
    bx      lr

    .section .text.sa_limit_b, "axR", %progbits
    .global sa_limit_b
    .type sa_limit_b, %function
    .thumb_func
sa_limit_b:                  /* AUX 2's loop: the louder values AUX 1's kept */
    vldr    s0, [r5]
    vabs.f32 s0, s0
    STEREO_OR 1f
    movw    r0, #:lower16:sa_louder
    movt    r0, #:upper16:sa_louder
    add.w   r0, r0, r7, lsl #2
    vldr    s0, [r0]
1:  vcmp.f32 s0, s16
    bx      lr

    .section .bss.sa_louder, "aw", %nobits
    .global sa_louder
    .balign 4
sa_louder:
    .space 256               /* 64 floats: the louder side per sample of the block */
    .type sa_louder, %object
    .size sa_louder, 256
