/* The AUX 1 + AUX 2 hold, the press that ends it, and the two AUX lights.
 *
 * A task of our own reads the two buttons' live state every 25 ms. Both held
 * for 1.5 s posts one private event to Main, which turns the stereo pair on
 * (stereo_aux.c). While the pair is on, a press of AUX 1 or AUX 2 turns it
 * off again; Main's key handler does that before it shows the view.
 *
 * While the mode is stereo both AUX lights stay lit and do not blink, and the
 * AUX 2 view is drawn as the AUX 1 view, so that the screen and the knob work
 * on the one stereo send. The view drawing function is hooked for both.
 */
#include <stdint.h>
#include "stock.h"
#include "stereo_aux.h"

#define KEY_AUX1 0x19u
#define KEY_AUX2 0x1au
/* The L6max keeps AUX 1, AUX 2, EFX and SUBMIX inverted in its key state: the
 * bit is 0 while the button is held and 1 when it is released. */
#define HELD(key) (KEY(key) == 0)
/* In Main's key events these two buttons are ids 13 and 14, and the second
 * word is 1 for a press and 0 for a release. */
#define ID_AUX1 13u
#define ID_AUX2 14u
#define HOLD_TICKS 1500u      /* both buttons held this long turn the pair on, once per hold */
#define ARM_TICKS 1000u       /* holds count from this long after Main first received an event */
#define GAP_TICKS 500u        /* both buttons unseen for longer restart the hold: a stall may hide a release */
#define RELEASE_POLLS 3u      /* a release ends a hold once seen this many polls running: a one-off misread does not */
#define POLL_TICKS 25u
#define WORKER_WORDS 512u     /* the poll task's stack, in words */
#define WORKER_PRIORITY 1u    /* above the idle task (0) and below every stock task (8 and up) */

extern void view_draw_original(uint32_t view);   /* the stock view drawing, its displaced prologue replayed */
extern void key_original(uint32_t *packet, uint32_t *state);   /* the stock key handler, its displaced prologue replayed */
void panel_poll(void);

/* Zeroed by the loader's record at start-up. */
KEEP void *panel_task;               /* the poll task, 0 until it exists */
KEEP volatile uint32_t main_ready;   /* the tick (never 0) when Main first received an event */
static uint32_t armed, held_since, seen, holding, fired, up;
static uint32_t blocked, last_mode;  /* after a switch the hold waits for both buttons to be let go */
static uint32_t key_down[2];         /* AUX 1, AUX 2: a press event has come and no release since */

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
    uint32_t a = HELD(KEY_AUX1), b = HELD(KEY_AUX2);
    if (aux_mode != last_mode) { last_mode = aux_mode; blocked = 1; }
    if (blocked) {
        if (!a && !b) blocked = 0;
        holding = fired = up = 0;
        return;
    }
    if (!armed || !a || !b) {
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
    if (packet[0] == SA_TOGGLE_EVENT && packet[1] == SA_TOGGLE_MAGIC && !aux_mode) sa_enter();
    return result;
}

/* Replaces the entry of Main's key handler, 0x80036a40. While the pair is on,
 * a press of AUX 1 or AUX 2 turns it off. Only a press that follows a release
 * counts, so a button still held from the hold that turned the pair on does
 * not turn it off again, and neither does a repeated press message. The stock
 * handler then shows the view of the button. */
KEEP void key_hook(uint32_t *packet, uint32_t *state) {
    if (packet[0] == 0 && (packet[2] == ID_AUX1 || packet[2] == ID_AUX2)) {
        uint32_t key = packet[2] - ID_AUX1;
        if (!packet[1]) {
            key_down[key] = 0;
        } else if (!key_down[key]) {
            key_down[key] = 1;
            if (aux_mode) sa_leave();
        }
    }
    key_original(packet, state);
}

/* Replaces the entry of the stock view drawing function, 0x80053c30, which
 * lights the selected view's LED and turns the others off. In stereo the AUX
 * 2 view is drawn as the AUX 1 view, and both AUX lights are lit again after
 * the drawing, whichever view is drawn. */
KEEP void panel_draw(uint32_t view) {
    view_draw_original(stereo() && view == VIEW_AUX2 ? VIEW_AUX1 : view);
    if (stereo()) {
        SELECT_LED(VIEW_AUX1, 1);
        SELECT_LED(VIEW_AUX2, 1);
    }
}
