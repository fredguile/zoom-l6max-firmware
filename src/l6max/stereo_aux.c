/* Stereo AUX send for the L6max: AUX 1 carries left and AUX 2 right.
 *
 * Holding AUX 1 + AUX 2 for 1.5 s turns the pair on (panel.c). While it is on,
 * a press of AUX 1 or AUX 2 turns it off again and shows that view.
 *
 * In stereo each input lane j feeds the pair with the gain the stock code
 * computes for its AUX 1 send (send amount, pre/post, and level and mute when
 * post), times the lane's own pan factors, so the send follows the channel
 * pan. The AUX 2 knob and pre/post choice are kept but unused. Pads and
 * internal effects are not part of the stock AUX sends and are not added.
 *
 * The stereo send amount is a third value. While the pair is on, the stock
 * AUX 1 send slot holds it and the mono AUX 1 send is parked here; leaving
 * stereo puts the mono send back. The AUX 2 send is not touched, so it is the
 * mono value and comes back with it.
 *
 * The mode is not saved. It is a word in the added code's globals, which the
 * loader zeroes at start-up, so the mixer starts mono at every power-on.
 */
#include <stdint.h>
#include "stock.h"
#include "stereo_aux.h"

#define LANES 12u
#define AUX1_ROW (B + 0x7604u)   /* twelve float gains, lane j at +4j */
#define AUX2_ROW (B + 0x7634u)
#define ROW 0x30u                 /* the distance from one row to the next */
#define AUX1 ((volatile float *)AUX1_ROW)
#define AUX2 ((volatile float *)AUX2_ROW)
#define STATE1(j) ((void *)(B + 0x78a4u + 16u * (j)))   /* the stock ramp state of a row's gain */
#define STATE2(j) ((void *)(B + 0x7964u + 16u * (j)))
#define PAN(j) ((volatile const float *)(C + 0x110u + 8u * (j)))   /* the lane's left and right factors */
#define SEND1(j) (*(volatile float *)(C + 0x170u + 8u * (j)))      /* the stock AUX 1 send of lane j */

typedef uint32_t Ramp(volatile float *dst, uint32_t ms, void *state, float target);
extern Ramp sa_ramp_original;   /* the stock request 0x80014000, its displaced prologue replayed */

/* Zeroed by the loader's record at start-up. */
KEEP volatile uint32_t aux_mode;
KEEP uint32_t sa_switches, sa_refused;
KEEP float sa_mono_send[LANES];     /* the AUX 1 sends, parked while the pair is on */
KEEP float sa_stereo_send[LANES];   /* the stereo send, set only while the pair is on */
KEEP uint32_t sa_stereo_set;        /* 0 until the stereo send has had a value */

int stereo(void) { return aux_mode != 0; }

/* Replaces the entry of the stock gain-ramp request 0x80014000, which every
 * runtime coefficient change uses (task context only). An AUX 1 request
 * carries G[j]: it becomes a request for each side of the pair. AUX 2
 * requests are dropped; everything else passes through unchanged. */
KEEP uint32_t sa_ramp(volatile float *dst, uint32_t ms, void *state, float target) {
    uint32_t offset = (uint32_t)dst - AUX1_ROW;
    if (offset >= 2u * ROW || !stereo()) return sa_ramp_original(dst, ms, state, target);
    if (offset >= ROW) return 0;
    uint32_t j = offset >> 2;
    /* Both factors first: the first request can block, and the pan may change meanwhile. */
    float left = PAN(j)[0], right = PAN(j)[1];
    sa_ramp_original(&AUX1[j], ms, STATE1(j), target * left);
    return sa_ramp_original(&AUX2[j], ms, STATE2(j), target * right);
}

/* Replaces the mono pan veneer at 0x80004380, which updates only the master
 * rows: in stereo the pair is refreshed too. The pair is always ramped,
 * because the updater's unramped path stores AUX 1 alone. */
KEEP void sa_mono_pan(uint32_t lane, uint32_t pan, uint32_t ramp) {
    MONO_PAN(lane, pan, ramp, 1);
    if (lane <= 3u && stereo()) UPDATE(lane, 1, 1);
}

/* Replaces the stereo balance veneer at 0x800040d8, which maps channel c to
 * lanes 4+2c and 5+2c. */
KEEP void sa_balance(uint32_t channel, uint32_t pan, uint32_t ramp) {
    if (channel > 3u) return;
    uint32_t lane = 4u + 2u * channel;
    BALANCE(lane, pan, ramp, 1);
    if (!stereo()) return;
    UPDATE(lane, 1, 1);
    UPDATE(lane + 1u, 1, 1);
}

/* Replaces the two calls of the bulk recompute with argument 0 that end the
 * reset of all channels (0x8002fbd8) and the reset of one channel pair
 * (0x80004abe). They store the gains directly, past the filter: make the same
 * call, then in stereo re-issue every gain through the filter. */
KEEP void sa_reset(void) {
    RECOMPUTE(0);
    if (stereo()) RECOMPUTE(1);
}

/* On Main, from the receive hook, when the AUX 1 + AUX 2 hold has posted its
 * event. Refused while any recording runs or is being finalized. The stock
 * AUX 1 send slot takes the stereo send, the view goes to AUX 1 so that the
 * screen and the knob work on the stereo send, and both AUX lights come on. */
KEEP void sa_enter(void) {
    if (panel_recording()) { sa_refused++; return; }
    for (uint32_t j = 0; j < LANES; j++) {
        sa_mono_send[j] = SEND1(j);
        if (!sa_stereo_set) sa_stereo_send[j] = sa_mono_send[j];   /* the first time, start from AUX 1 */
        SEND1(j) = sa_stereo_send[j];
    }
    sa_stereo_set = 1;
    aux_mode = 1;
    if (VIEW == VIEW_AUX2) VIEW = VIEW_AUX1;
    RECOMPUTE(1);   /* every gain again, through the filter, as 16 ms ramps */
    panel_draw(VIEW);
    sa_switches++;
}

/* On Main, from the key hook, when AUX 1 or AUX 2 is pressed while the pair
 * is on. Refused while any recording runs or is being finalized. The stereo
 * send is kept for the next time and the mono AUX 1 send goes back. The key
 * handler then shows the view of the button that was pressed. */
KEEP void sa_leave(void) {
    if (panel_recording()) { sa_refused++; return; }
    for (uint32_t j = 0; j < LANES; j++) {
        sa_stereo_send[j] = SEND1(j);
        SEND1(j) = sa_mono_send[j];
    }
    aux_mode = 0;
    RECOMPUTE(1);
    sa_switches++;
}
