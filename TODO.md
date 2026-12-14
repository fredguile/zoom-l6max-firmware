# What is left to do

The stereo AUX send is done and is on the mixer. What is left is one caveat
and a few small things.

## The caveat

The stereo send starts at the mono AUX 1 send, so with the AUX 1 send at 0.25
the stereo send reads 0.25 as well. Setting the send values to zero on a mode
change does not fix that on its own. The knob keeps its own position for the
send of a track, so a send that was set to zero behind the knob's back jumps
back on the first turn. Resetting that knob state would mean touching the
state of every track, and the side effects of that have not been measured.

## Small things

- A message on the screen when the mode changes is not built. It needs one
  experiment on the mixer.
- The emulator checks for the stereo filter, the lights, the limiters and a
  long run are not written yet. The loader, the patch sites, the Firmware
  page and the hold are checked.
- The browser patcher has no recipe for `L6max.BIN`.
- The host helpers in `tools/device/`, for a computer that can see the mixer
  over USB, are not written.

## Notes

`docs/porting.md` has the plan and the findings. `docs/bootloader.md` has the
two questions that are still open about the stock bootloader: the code that
gates the update on PLAY/STOP, and what the update state shows after a failed
write.
