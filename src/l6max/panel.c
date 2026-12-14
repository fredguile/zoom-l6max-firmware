/* The AUX 1 + AUX 2 hold and the two AUX lights.
 *
 * A task of our own reads the two buttons' live state every 25 ms. A hold of
 * 1.5 s posts one private event to Main, which toggles the stereo AUX mode
 * (stereo_aux.c). While the mode is stereo both AUX lights stay lit and do
 * not blink: the view drawing function is hooked, so every redraw lights them
 * again.
 */
#include <stdint.h>
#include "stock.h"
#include "stereo_aux.h"

#define KEY_AUX1 0x19u
#define KEY_AUX2 0x1au
#define VIEW_AUX1 4u          /* the view number is also the LED's index */
#define VIEW_AUX2 5u
#define HOLD_TICKS 1500u      /* both buttons held this long toggle the mode, once per hold */
#define ARM_TICKS 1000u       /* holds count from this long after Main first received an event */
#define GAP_TICKS 500u        /* both buttons unseen for longer restart the hold: a stall may hide a release */
#define RELEASE_POLLS 3u      /* a release ends a hold once seen this many polls running: a one-off misread does not */
#define POLL_TICKS 25u
#define WORKER_WORDS 512u     /* the poll task's stack, in words */
#define WORKER_PRIORITY 1u    /* above the idle task (0) and below every stock task (8 and up) */

extern void view_draw_original(uint32_t view);   /* the stock view drawing, its displaced prologue replayed */
void panel_poll(void);

/* Zeroed by the loader's record at start-up. */
KEEP void *panel_task;               /* the poll task, 0 until it exists */
KEEP volatile uint32_t main_ready;   /* the tick (never 0) when Main first received an event */
static uint32_t armed, held_since, seen, holding, fired, up;

int panel_recording(void) { return REC_STATE == 1u || RECORDER_BUSY; }

/* The poll task. */
KEEP __attribute__((noreturn)) void panel_worker(void *unused) {
    (void)unused;
    for (;;) {
        panel_poll();
        DELAY(POLL_TICKS);
    }
}

KEEP void panel_poll(void) {
    uint32_t now = TICKS, ready = main_ready;
    /* Latched. The signed difference (Main may store after our read) turns negative once
     * the tick is 2^31 ms past Main's first event, 24.9 days. */
    if (!armed && ready && (int32_t)(now - ready) >= (int32_t)ARM_TICKS) armed = 1;
    if (!armed || KEY(KEY_AUX1) != 1 || KEY(KEY_AUX2) != 1) {
        if (holding && armed && ++up < RELEASE_POLLS) return;
        holding = fired = up = 0;
        return;
    }
    up = 0;
    uint32_t unseen = now - seen;
    seen = now;
    if (!holding || unseen > GAP_TICKS) {
        holding = 1;
        held_since = now;
        return;
    }
    if (!fired && now - held_since >= HOLD_TICKS) {
        fired = 1;
        POST(SA_TOGGLE_EVENT, SA_TOGGLE_MAGIC, 0, 0, 0);
    }
}

/* The startup site 0x8008ecb8. The stock code has just created its idle task
 * and has not started the scheduler. The site is `mov.w r0,#0x20`; the build
 * turns it into a call of this function, which creates the poll task and
 * returns that value. One attempt: without the task the mixer stays stock
 * mono, because nothing can post the event. */
KEEP uint32_t startup_register(void) {
    if (CREATE(panel_worker, "AuxSw", WORKER_WORDS, 0, WORKER_PRIORITY, &panel_task) != 1) panel_task = 0;
    return 0x20u;
}

/* Replaces Main's one event receive call, 0x8003633e. It makes the stock call
 * and then handles the event the hold posts. The stock dispatcher ignores
 * that event's category. */
KEEP int32_t main_receive(uint32_t *packet) {
    int32_t result = RECEIVE(packet);
    if (!main_ready) main_ready = TICKS | 1u;
    if (packet[0] == SA_TOGGLE_EVENT && packet[1] == SA_TOGGLE_MAGIC) sa_toggle();
    return result;
}

/* Replaces the entry of the stock view drawing function, 0x80053c30, which
 * lights the selected view's LED and turns the others off. In stereo both
 * AUX lights are lit again after it, whichever view is drawn. */
KEEP void panel_draw(uint32_t view) {
    view_draw_original(view);
    if (stereo()) {
        SELECT_LED(VIEW_AUX1, 1);
        SELECT_LED(VIEW_AUX2, 1);
    }
}
