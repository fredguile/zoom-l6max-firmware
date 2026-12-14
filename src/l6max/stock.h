#ifndef L6MAX_STOCK_H
#define L6MAX_STOCK_H
/* Stock L6max v1.10 addresses the added code calls or reads.
 *
 * tools/firmware/l6max_stereo_aux_sites.json holds each address with the L6
 * address it replaces and how it was found. docs/porting.md has the reading.
 * tools/firmware/build_l6max.py lists the functions again and refuses a build
 * whose added code calls anything else.
 */
#include <stdint.h>

/* An entry the linker must keep. The image reaches it through a patched site,
 * which the linker cannot see. */
#define KEEP __attribute__((used, retain))

#define W(a) (*(volatile uint32_t *)(a))
#define B8(a) (*(volatile uint8_t *)(a))

/* Stock functions, with the Thumb bit. */
#define RECEIVE    ((int32_t (*)(uint32_t *))0x80027b31u)                 /* Main's event queue, five words */
#define POST       ((void (*)(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t))0x80028089u)
#define UPDATE     ((void (*)(uint32_t, uint32_t, uint32_t))0x8005fec1u)  /* lane, row (0 master, 1 AUX 1, 2 AUX 2), ramp */
#define MONO_PAN   ((void (*)(uint32_t, uint32_t, uint32_t, uint32_t))0x80012059u)
#define BALANCE    ((void (*)(uint32_t, uint32_t, uint32_t, uint32_t))0x80011081u)
#define RECOMPUTE  ((void (*)(uint32_t))0x80010bf1u)                      /* every gain again, ramped when the argument is not 0 */
#define KEY        ((uint32_t (*)(uint32_t))0x80045491u)                  /* 1 while the key is held */
#define SELECT_LED ((void (*)(uint32_t, uint32_t))0x8000c451u)            /* the view number, 1 for on */
#define CREATE     ((int32_t (*)(void (*)(void *), const char *, uint32_t, void *, uint32_t, void **))0x80091361u)
#define DELAY      ((void (*)(uint32_t))0x8008e771u)                      /* milliseconds */

/* Stock variables. */
#define TICKS         W(0x8020ab4cu)   /* the 1 ms tick */
#define REC_STATE     B8(0x8020a9ecu)  /* the recorder: 1 recording, 2 playing, else 0 */
#define RECORDER_BUSY W(0x8020a9f0u)   /* the recorder is running a callback, which includes finalizing */
#define VIEW          B8(0x80462d2cu)  /* the selected view, 0 to 9 */

/* The mixer's gain block B and channel block C in RAM. */
#define B 0x2000e400u
#define C 0x20016ad0u

#endif
