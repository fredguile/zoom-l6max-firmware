/* Stereo AUX send for the L6max: AUX 1 carries left and AUX 2 right, switched
 * to the stock two mono sends by holding AUX 1 + AUX 2 for 1.5 s (panel.c).
 *
 * In stereo each input lane j feeds the pair with the gain the stock code
 * computes for its AUX 1 send (send amount, pre/post, and level and mute when
 * post), times the lane's own pan factors, so the send follows the channel
 * pan. The AUX 2 knob and pre/post choice are kept but unused. Pads and
 * internal effects are not part of the stock AUX sends and are not added.
 *
 * The mode is not saved. It is a word in the added code's globals, which the
 * loader zeroes at start-up, so the mixer starts mono at every power-on.
 */
#include <stdint.h>
#include "stock.h"
#include "stereo_aux.h"

#define AUX1_ROW (B + 0x7604u)   /* twelve float gains, lane j at +4j */
#define AUX2_ROW (B + 0x7634u)
#define ROW 0x30u                 /* the distance from one row to the next */
#define AUX1 ((volatile float *)AUX1_ROW)
#define AUX2 ((volatile float *)AUX2_ROW)
#define STATE1(j) ((void *)(B + 0x78a4u + 16u * (j)))   /* the stock ramp state of a row's gain */
#define STATE2(j) ((void *)(B + 0x7964u + 16u * (j)))
#define PAN(j) ((volatile const float *)(C + 0x110u + 8u * (j)))   /* the lane's left and right factors */

typedef uint32_t Ramp(volatile float *dst, uint32_t ms, void *state, float target);
extern Ramp sa_ramp_original;   /* the stock request 0x80014000, its displaced prologue replayed */

/* Zeroed by the loader's record at start-up. */
KEEP volatile uint32_t aux_mode;
KEEP uint32_t sa_toggles, sa_refused;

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
 * event. Refused while any recording runs or is being finalized. In stereo
 * both AUX lights come on with the redraw; in mono the stock view indication
 * comes back. */
KEEP void sa_toggle(void) {
    if (panel_recording()) { sa_refused++; return; }
    aux_mode = !aux_mode;
    RECOMPUTE(1);   /* every gain again, through the filter, as 16 ms ramps */
    panel_draw(VIEW);
    sa_toggles++;
}
