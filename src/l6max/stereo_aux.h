#ifndef L6MAX_STEREO_AUX_H
#define L6MAX_STEREO_AUX_H
/* The stereo AUX send, its switch and the lights that show it. */
#include <stdint.h>

#define SA_TOGGLE_EVENT 3u            /* an event category Main's dispatcher does not handle */
#define SA_TOGGLE_MAGIC 0x4c364d58u   /* 'L6MX': the AUX 1 hold */

#define VIEW_AUX1 4u                  /* the view number is also the LED's index */
#define VIEW_AUX2 5u
#define VIEW_EFX 6u
#define VIEW_SUBMIX 7u
#define VIEW_PAN 8u

extern volatile uint32_t aux_mode;    /* 0: the stock two mono sends, 1: the stereo pair */

int stereo(void);
void sa_enter(void);
void sa_leave(void);
int panel_recording(void);
void panel_draw(uint32_t view);
#endif
