/* The AUX 1 hold and the two AUX lights.
 *
 * Holding AUX 1 for 1.5 s turns the stereo pair on, and holding it again
 * turns it off (stereo_aux.c). A task of our own does the timing. It reads
 * the tick of the button's press, which Main's key handler records, and posts
 * one private event to Main when the hold is long enough.
 *
 * The hold is not read from the key state word. On the mixer that word reads
 * 1 for AUX 1 and AUX 2 whatever the buttons do, so the first two images could
 * not see a hold. The press and release events are the ones the stock code
 * already uses to switch views. In those events the second word is 0 for a
 * press and 1 for a release.
 *
 * AUX 1 is the id 25 in those events. The stock key tables give the id 13 to
 * the key of the view 4 in the panel's own numbering, but the mixer sends 25
 * for the AUX 1 button, which the diagnostic image reads out of the event.
 * The id 25 selects the view 4 in the stock key handler, the view of AUX 1.
 *
 * While the mode is stereo both AUX lights stay lit and do not blink, and the
 * AUX 2 view is drawn as the AUX 1 view, so that the screen and the knob work
 * on the one stereo send. The view drawing function is hooked for both.
 */
#include <stdint.h>
#include "stock.h"
#include "stereo_aux.h"

#define ID_AUX1 25u            /* AUX 1 in Main's key events; the second word is 0 for a press and 1 for a release */
#define HOLD_TICKS 1500u       /* the button held this long switches the mode, once per hold */
#define ARM_TICKS 1000u        /* holds count from this long after Main first received an event */
#define REPEAT_TICKS 1000u     /* a press message this long after the last event starts a new hold */
#define POLL_TICKS 25u
#define WORKER_WORDS 512u      /* the poll task's stack, in words */
#define WORKER_PRIORITY 1u     /* above the idle task (0) and below every stock task (8 and up) */

extern void view_draw_original(uint32_t view);   /* the stock view drawing, its displaced prologue replayed */
extern void key_original(uint32_t *packet, uint32_t *state);   /* the stock key handler, its displaced prologue replayed */
void panel_poll(void);

/* Zeroed by the loader's record at start-up. */
KEEP void *panel_task;               /* the poll task, 0 until it exists */
KEEP volatile uint32_t main_ready;   /* the tick (never 0) when Main first received an event */
KEEP volatile uint32_t aux1_down;    /* the tick of the AUX 1 press, 0 while the button is up */
static uint32_t aux1_last;           /* the tick of the last AUX 1 event, in Main */
static uint32_t armed, fired, blocked, last_mode, last_down;   /* blocked: the hold that switched must be let go first */

#ifdef L6MAX_DIAG
/* The diagnostic image's lights. The release image has none of this.
 *
 * The image shows the id of the last key event in binary, on the six lights
 * that have a name on the panel: LEVEL is 1, AUX 1 is 2, AUX 2 is 4, EFX is 8,
 * SUBMIX is 16 and PAN is 32. The id is 0 until a key event arrives, and 0
 * lights nothing. */
KEEP volatile uint32_t diag_id;
#define DIAG_VIEWS 0u, 4u, 5u, 6u, 7u, 8u
#endif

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
    uint32_t now = TICKS, ready = main_ready, down = aux1_down;
    /* Latched. The signed difference (Main may store after our read) turns negative once
     * the tick is 2^31 ms past Main's first event, 24.9 days. */
    if (!armed && ready && (int32_t)(now - ready) >= (int32_t)ARM_TICKS) armed = 1;
    if (aux_mode != last_mode) { last_mode = aux_mode; blocked = 1; }
    if (down != last_down) { last_down = down; fired = 0; blocked = 0; }   /* a new press, or a release */
    if (!armed || !down || fired || blocked) return;
    if ((int32_t)(now - down) >= (int32_t)HOLD_TICKS) {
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
    if (packet[0] == SA_TOGGLE_EVENT && packet[1] == SA_TOGGLE_MAGIC) {
        if (aux_mode) sa_leave(); else sa_enter();
    }
    return result;
}

/* Replaces the entry of Main's key handler, 0x80036a40. It notes when AUX 1
 * goes down and when it comes up, which is what the hold is timed from. A
 * press message that arrives long after the last event starts a new hold, so
 * a release message that went missing does not leave the button down for
 * good. */
KEEP void key_hook(uint32_t *packet, uint32_t *state) {
#ifdef L6MAX_DIAG
    diag_id = packet[2];
#endif
    if (packet[0] == 0 && packet[2] == ID_AUX1) {
        uint32_t now = TICKS;
        if (packet[1]) {
            aux1_down = 0;
        } else if (!aux1_down || (int32_t)(now - aux1_last) > (int32_t)REPEAT_TICKS) {
            aux1_down = now | 1u;
        }
        aux1_last = now;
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
#ifdef L6MAX_DIAG
    /* Only the lights that carry the id stay on, so the reading is clear. */
    static const uint32_t diag_views[6] = {DIAG_VIEWS};
    for (uint32_t view = 0; view < 10u; view++) {
        uint32_t on = 0;
        for (uint32_t bit = 0; bit < 6u; bit++) {
            if (diag_views[bit] == view && ((diag_id >> bit) & 1u)) on = 1;
        }
        SELECT_LED(view, on);
    }
#endif
}
