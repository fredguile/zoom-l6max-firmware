# Porting the stereo AUX send to the L6max

This fork carries three things from the L6 project: the stereo AUX send with
its mono/stereo switch, the linked AUX limiters, and the browser patcher. The
take chain, the history files and the REAPER importer are out of scope.

## Where the L6 material is

The L6 sources, tools, checks and experiments are not in this tree. They are
in the `upstream` remote, which is `thade/zoom-l6-firmware`. A local `l6`
branch in this clone points at its `main`.

To bring a file in, run `git checkout upstream/main -- <path>`, or
`git checkout l6 -- <path>` in this clone.

## What to port

| L6 file | Becomes | What it does |
|---|---|---|
| `src/capture/master/stereo_aux.c`, `.h` | `src/l6max/stereo_aux.c`, `.h` | The stereo filter on the stock gain requests. Written. |
| `src/capture/master/panel.c` | `src/l6max/panel.c` | The AUX 1 hold, the task that times it and the two AUX lights. Written. |
| `src/capture/master/master_hooks.S` | `src/l6max/hooks.S` | The displaced stock instructions, the two limiter routines and the Firmware page label. Written. |
| `src/capture/master/stock.h` | `src/l6max/stock.h` | The stock addresses, one column for the L6max. Written. |
| `src/capture/hook_macros.inc` | none | Not needed. Each adapter on the L6max is a plain C function or a short routine of its own. |
| `tools/firmware/build_release.py` and the modules it uses | `tools/firmware/build_l6max.py` | The build and the allowed-span checks. Written. The patcher recipe is still to do. |
| `tests/emulation/verify_stereo_aux*.py`, `verify_aux_limiter.py`, `verify_long_uptime.py`, `verify_patcher.py` | `tests/emulation/` | The emulator checks. Started. |
| `tools/device/l6_aux_*.py`, `l6_panel_monitor.py`, `install_release.py`, `l6_transfer_mode.py` | `tools/device/` | The host helpers, with the L6max port names. Not started. |

`patcher/` is still the L6 page with the L6 recipes. It stays as the base for
the L6max page until the first L6max recipe exists. `docs/research/` holds the
L6's 165 research notes. They describe the stock code, which is the same
codebase on both mixers, so they are the guide for reading the L6max image.
Their addresses are L6 addresses.

## Order of work

1. **Round trip.** Done. `tools/firmware/build_roundtrip.py` makes an image
   that differs from stock in two bytes. The mixer ran it and sent the changed
   USB name, and the stock file restored with PLAY/STOP held at power-on.
2. **Flash backup and recovery.** The backup image wrote the mixer's flash to
   the card on 13 December 2026. `docs/flash-dump.md` says what the dump
   holds, and `docs/bootloader.md` says what the bootloader does with it. The
   bootloader reads the keys itself, and it re-flashes the system region from
   a valid file on the card when PLAY/STOP is held at power-on. That is what
   the mixer did on 13 and 14 December 2026. With the file on the card and no
   key held, the mixer started on the firmware it already had. A deliberately
   broken image is not part of the plan, because a broken system image is put
   right by a valid file on the card and the key held, which the mixer has
   now done twice.
3. **Addresses.** Done. `tools/firmware/l6max_stereo_aux_sites.json` holds
   the L6max address for every site the feature uses, with how it was found.
   One site was added when the features were written, the view drawing
   function at 0x80053c30, which the lights in stereo need.
4. **Build.** Done. `tools/firmware/build_l6max.py` assembles the image: the
   patched sites in MAIN, the two call sites in the audio code, the added code
   in the freed source span, two more loader records, and the checksum.
   Everything else stays stock.
5. **Features.** Written. The stereo AUX send, the AUX 1 hold, both AUX
   lights lit in stereo and the linked AUX limiters are in the image. Four
   images ran on the mixer on 14 December 2026 and none of them turned the
   pair on from a hold. The first two read the hold from the key state word.
   The third timed it from the moment AUX 1 was let go. The fourth timed it
   from the press but looked for the wrong id, and the diagnostic image showed
   that the mixer sends the id 25 for the AUX 1 button. The fifth uses that
   id and has not been on the mixer.
6. **Checks.** Started. `tests/emulation/verify_l6max.py` runs the loader's
   records, the patch sites and the Firmware page hook in an emulator.
   `tests/emulation/verify_hold.py` runs the stock key handler and the stock
   view switch on the two AUX 1 events, then the image's hold from the key
   hook to the mode. The checks for the stereo filter, the lights and the
   limiters are still to write, and the browser patcher still needs a recipe
   for `L6max.BIN`.

## Address map

`tools/firmware/l6max_stereo_aux_sites.json` holds the L6max address for each
of the 40 sites the stereo AUX send, its switch and the linked limiters use,
with the L6 address it replaces and how it was found. The alignment tool,
`tools/firmware/map_l6_to_l6max.py`, lines up 125,644 of the L6's 268,694
instructions (46.8%) and 8,850 of its 55,012 audio bytes (16.1%), and places
four of the sites on its own. The rest were placed by reading the L6max code
on 14 December 2026.

| Kind | Placed | Not placed |
|---|---|---|
| Patch sites in MAIN (12) | `sa_ramp` 0x80014000, `sa_mono_pan` 0x80004380, `sa_balance` 0x800040d8, `sa_reset1` 0x8002fbd8, `sa_reset2` 0x80004abe, `startup_init` 0x8007eeee, `startup_idle` 0x8008ecb8, `receive_1` 0x8003633e | `receive_2` to `receive_5`, which the one L6max receive call covers |
| Stock functions (16) | `RECEIVE` 0x80027b30, `POST` 0x80028088, `SAVE` 0x8000c168, `UPDATE` 0x8005fec0, `MONO_PAN` 0x80012058, `BALANCE` 0x80011080, `RECOMPUTE` 0x80010bf0, `KEY` 0x80045490, `SELECT_LED` 0x8000c450, `LOCK` 0x80091048, `UNLOCK` 0x80090ad0, `ALLOC` 0x80085478, `CREATE` 0x80091360, `DELAY` 0x8008e770 | `RESET1`, `RESET2` |
| Stock variables (10) | `TICKS` 0x8020ab4c, `REC_STATE` 0x8020a9ec, `RECORDER_BUSY` 0x8020a9f0, `CONFIG` 0x8045ff84, `VIEW` 0x80462d2c, `LED_LOCK` 0x8020a81c, `LED_BASE` 0x805db2e8, `CURRENT_TCB` 0x808a3af0, `AUX_GAINS` 0x2000e400, `PAN_FACTORS` 0x20016ad0 | none |
| Audio sites (2) | `limiter_aux1` 0x2022bd4a, `limiter_aux2` 0x2022bfce | none |

### Main has one receive call

The L6's Main loop has five event receive calls, one in each of five loop
states, and the switch is toggled at each of them. The L6max's Main loop has
one receive call, at 0x8003633e in the loop at 0x80036070, and it sends the
event to one of three handlers by category. One hook covers all five L6 sites.
An event whose category the stock code does not handle is ignored, as on the
L6, so the switch can post an event of its own.

### The reset path differs

The L6 patches two Editor reset veneers. They store the gain rows directly, so
they go past the stereo filter. The L6max has no veneer of that shape. Its two
reset paths are the reset of all channels at 0x8002fa10 and the reset of one
channel pair at 0x80004430, and both end with a call to the bulk recompute
with argument 0, which stores the gains directly. The hook goes on those two
calls, at 0x8002fbd8 and 0x80004abe. It makes the same call the stock code
makes and then, in stereo, calls the recompute again with argument 1, so every
gain goes through the filter.

### The panel keys and LEDs

`KEY`, at 0x80045490, reads the live key state. It takes the panel key value,
and the ten view keys are 0x15 to 0x1e. Main's key handler at 0x80036a40 names
each of them and draws the view it selects, which gives the mapping the switch
needs.

The panel MCU reads the keys from a matrix of five pins and eight columns, and
one key outside the matrix. It sends a message for each change: 0x90 when the
key line goes high and 0x91 when it goes low. The dispatcher at 0x8004c490
turns those into the two kinds the panel handler at 0x8004c578 takes, and the
handler posts the event to Main. The table at 0x800c4a0c marks four keys as
inverted, the group 2 keys 0 to 3, which are the ids 13 to 16, and the stock
code watches their state.

The key state word is not a usable held state on the mixer. The panel handler
at 0x8004c578 writes it on every key message, and the state dump handler at
0x8004c248 rewrites it from the panel's dump. On the mixer the word reads 1
for AUX 1 and AUX 2 whatever the buttons do. The first image treated 1 as
held, so it switched to stereo by itself about three seconds after start-up
and never switched again. The second image treated 0 as held, so it never
switched at all. The hold is therefore timed from the button's own press and
release events, which the stock code already uses to switch views.

Main's key events carry AUX 1 as id 25. The panel handler at 0x8004c578 makes
the event from the panel's message. It takes the category, the key id and two
zero words from the table at 0x800c4a0c, and writes the second word itself.
The table marks four keys as inverted, and for them the second word is 0 for
the panel's 0x90 message and 1 for its 0x91 message. For the other keys it is
the other way round, so the second word is 0 for the key down either way.

The key handler turns that second word into the key's state. The function at
0x80028020 reads the table at 0x80028034, which holds 1, 0, 2, 3, 4, 5, so a
second word of 0 gives 1 and a second word of 1 gives 0. The handler passes
the result to the view switch at 0x800550c8. The view switch stores it as the
key's state and reports 1 as a press and 0 as a release. In these events the
second word is therefore 0 for a press and 1 for a release.

The third image had that the wrong way round, so it timed the hold from the
release and never turned the pair on while the button was down.
`tests/emulation/verify_hold.py` runs the stock handler and the stock view
switch on both events, so the reading is checked against the stock code.

The id of AUX 1 took longer. The stock key tables give the id 13 to the key
of the view 4 in the stock code's own numbering: the table at 0x800c48c4
maps the key value 0x19 to the panel's group 2 key 0, and the table at
0x800c4a0c gives that key the id 13. The mixer does not send that id for the
AUX 1 button. The diagnostic image read the id out of the event on
14 December 2026: the light of the view 0, EFX and SUBMIX came on, which is
the id 25. The id 25 is the panel's group 4 key 0, and its case in the key
handler selects the view 4, the view of AUX 1. The light of the view 0 is the
HIGH button's light.

AUX 1 and AUX 2 are bits 0 and 1 of one state word at 0x8088355c, so they are
adjacent bits of one panel bank, as on the L6, where that made the pair
reliable to hold.

`SELECT_LED`, at 0x8000c450, takes the LED index and 1 for on. The index is the
view number, so AUX 1 is 4 and AUX 2 is 5, the same numbers the L6 uses for
them. EFX is 6 and PAN is 8, because the L6max has SUBMIX at 7. The light of
the view 0 is the HIGH button's light, so the view numbers are the L6max's
own.

The key handler does not act on every event. It returns early when the
interface state pointer is 0x8020029c or 0x80200280. The ids below 17 always
reach the dispatch. The id 25 reaches it when the mode from 0x8000b528 is
not 7 and the bit 1 of the byte at 0x80200408 is set, which is the case on
the home screen.

The mixer confirmed the panel behaviour on 14 December 2026, on the stock
firmware. Pressing AUX 1 lit exactly the AUX 1 LED, and pressing AUX 2 lit
exactly the AUX 2 LED. Holding AUX 1 and pressing AUX 2 switched the view to
AUX 2 and did nothing else. Holding both for more than two seconds did nothing.
The switch now holds AUX 1 alone, which the stock firmware treats as a press
of AUX 1.

### The mixer block is larger

The L6max has twelve input lanes where the L6 has ten, and its rows are 0x30
bytes apart where the L6's are 0x28. Lanes 0 to 3 are mono and the stereo
pairs start at lane 4, where the L6 has mono lanes 0 and 1 and pairs from lane
2. The stereo filter's own constants follow from that. B is 0x2000e400 and C
is 0x20016ad0 on the L6max.

| What | L6 | L6max |
|---|---|---|
| AUX 1 gain row | B+0x5e84 | B+0x7604, which is 0x20015a04 |
| AUX 2 gain row | B+0x5eac | B+0x7634, which is 0x20015a34 |
| AUX 1 ramp state, lane j | B+0x5fc4+12j | B+0x78a4+16j |
| AUX 2 ramp state, lane j | B+0x603c+12j | B+0x7964+16j |
| Pan factors, lane j | C+0xc0+8j | C+0x110+8j |

The saved settings block is CONFIG+0x25c, 0x9bc bytes, where the L6 has
CONFIG+0x308, 0x488 bytes. The two bytes that hold the mode are not placed.
The L6 keeps them in a gap of 16 bytes between two runs of settings, and the
L6max has no such gap. Its first bytes are words and bytes that the settings
accessors, a range check and the settings file load all touch. The last 257
bytes of the block, CONFIG+0xb17 to CONFIG+0xc17, have no settings accessor and
are zero in the flash dump, and nothing else is known about them yet.

The probe image ran on the mixer on 14 December 2026.
`tools/firmware/build_probe.py` makes an image whose Firmware page writes a5 5a
to CONFIG+0xb1c and CONFIG+0xb1d, asks for a settings save and shows the letter
c. On every run the first look after a power cycle showed c and the second look
in the same boot showed d. The probe writes the bytes on every look where they
are missing, so the second look shows d whatever the flash holds, and only the
first look answers the question. The settings did not carry the two bytes back
in any run, although a save had been asked for before each power cycle.

The mode is not persisted. The user decided that on 14 December 2026. It is a
variable in the added code's globals, which the loader's record zeroes at
start-up, so the mixer starts mono at every power-on and the switch turns
stereo on until the power goes off.

### The limiters

The L6max audio code has two AUX detector loops, at 0x2022bd4a and
0x2022bfce, each over 64 samples, and the AUX 2 block follows the AUX 1 block
by 0x100 bytes. That is the shape the linked limiters were written for. The
L6max also has three loops that already read the louder of two sides.

The alignment tool's pattern search reported one L6max loop instead of two
because it checked the wrong byte of the call. That is fixed, and
`tools/firmware/l6_to_l6max_map.json` now lists both.

The release links them as the L6 does. Each detector's three instructions
become a call of a routine in the added code. In stereo AUX 1's routine takes
the louder of the two sides and keeps it in a 64-float buffer, and AUX 2's
routine reads it back, because AUX 1's block has already written its output
over its own samples. In mono each routine takes its own side, as stock.

The L6max keeps the two limiter states 0x30 bytes apart, at B+0x81c4 and
B+0x81f4, and their output level factors at B+0x81a0 and B+0x81ac. The stock
initialiser at 0x8001705c gives both the same attack, release, lookahead and
level factor, and it sets both enables from one register.

## The release image

`tools/firmware/build_l6max.py` assembles `release/l6max/L6max.BIN` from
Zoom's stock package. `tests/emulation/verify_l6max.py` runs the loader's
records, the patch sites and the Firmware page hook in an emulator. The image
has not been on the mixer.

### What changes in the package

- Ten sites in MAIN become a branch or a call into the added code.
- The two AUX limiter detectors of the audio code call the added code's
  routines, and the audio code is stored packed. The stock decoder expands it
  to 0x20220000 at start-up, so the mixer runs the audio code with those two
  call sites changed and nothing else.
- The span the audio copy read from is then free. Two more loader records go
  in the empty slots after the table. The first expands the added code to its
  place in that span, and the second zeroes its globals.
- The table's end pointer moves by two records, and the checksum is
  recomputed.

| Site | Address | Becomes |
|---|---|---|
| the gain-ramp request | 0x80014000 | a branch to `sa_ramp` |
| the mono pan veneer | 0x80004380 | a branch to `sa_mono_pan` |
| the stereo balance veneer | 0x800040d8 | a branch to `sa_balance` |
| the end of the reset of all channels | 0x8002fbd8 | a call of `sa_reset` |
| the end of the reset of one channel pair | 0x80004abe | a call of `sa_reset` |
| after the idle task exists | 0x8008ecb8 | a call of `startup_register` |
| Main's event receive | 0x8003633e | a call of `main_receive` |
| the view drawing | 0x80053c30 | a branch to `panel_draw` |
| Main's key handler | 0x80036a40 | a branch to `key_hook` |
| the Firmware page's formatter call | 0x80039486 | a branch to `label_hook` |
| AUX 1's limiter detector, in the audio code | 0x2022bd4a | a call of `sa_limit_a` |
| AUX 2's limiter detector, in the audio code | 0x2022bfce | a call of `sa_limit_b` |

| What | Address | Bytes |
|---|---|---|
| Packed audio code | 0x800f4a48 | 0xa676 |
| Added code | 0x800ff100 | 0x540 |
| Globals | 0x80100100 | 0x194 |
| Packed added code | 0x80100294 | 0x473 |

The span ends at 0x80104e70, and the rest of it is 0xff. The added code is
`src/l6max/hooks.S`, `src/l6max/stereo_aux.c` and `src/l6max/panel.c`.

### The stereo filter

The filter works as it does on the L6. An AUX 1 gain request carries G[j], the
gain the stock code computes for lane j's AUX 1 send. In stereo it becomes a
request for each side of the pair, G[j] times the lane's left factor and G[j]
times its right factor, each through the stock ramp with that row's own ramp
state. AUX 2 requests are dropped, and everything else passes through
unchanged.

The L6max has twelve lanes and rows 0x30 bytes apart, so the filter's row
check is 0x60 bytes where the L6's is 0x50. Lanes 0 to 3 are mono and the
stereo pairs start at lane 4, so the mono pan hook refreshes lanes 0 to 3 and
the balance hook maps channel c to lanes 4+2c and 5+2c.

### The switch

Holding AUX 1 for 1.5 s turns the pair on, and holding it again turns it off.
Main's key handler at 0x80036a40 is hooked. It notes the tick of the AUX 1
press and clears it on the release, and a task of our own posts one private
event to Main when the hold is long enough. The event has category 3, which
Main's dispatcher does not handle. A press message that arrives more than a
second after the last event starts a new hold, so a release message that went
missing does not leave the button down for good.

The task is created at 0x8008ecb8, where the stock code has just created its
idle task and has not started the scheduler. It runs at priority 1, above the
idle task and below every stock task, and its stack is 512 words. If the task
cannot be created, nothing posts the event and the mixer stays stock mono.

Both directions are refused while a recording runs or is being finalized.
Holds are ignored until one second after Main first received an event.

The first two images used a hold of AUX 1 and AUX 2 read from the key state
word. That word is not usable on the mixer, as the section on the panel keys
says. The hold on one button follows the user's suggestion of 14 December
2026. The third image read the press and release events the wrong way round.
The fourth image reads them as the stock code does, and it still did nothing
while the button was held.

The diagnostic image shows the id of the last key event. The six lights with
a name on the panel carry it in binary: LEVEL is 1, AUX 1 is 2, AUX 2 is 4,
EFX is 8, SUBMIX is 16 and PAN is 32.
`python tools/firmware/build_l6max.py --diagnostic` writes it, and
`tests/emulation/verify_hold.py --diagnostic` checks the lights.

The first diagnostic image lit EFX when the key hook had run for a key event,
SUBMIX when it had seen an AUX 1 event and PAN when it had seen the press. On
the mixer on 14 December 2026 only EFX came on. The key hook runs, and no
AUX 1 event carries the id 13 that the stock key tables give it. The id is not
known yet, and the second diagnostic image reads it out of the event.

### The stereo send is a third value

While the pair is on, the stock AUX 1 send slot holds the stereo send and the
mono AUX 1 send is parked in the added code's globals. Leaving stereo puts
the mono send back, so the two never mix. The AUX 2 send is not touched, so
it is the mono value throughout and comes back with it. The first time the
pair is turned on after a power cycle, the stereo send starts at the mono
AUX 1 send. After that it keeps its own value until the power goes off.

The user found on 14 December 2026 that this reads confusingly: with the AUX
1 send at 0.25, the stereo send reads 0.25 as well. Setting the send values
to zero instead does not help on its own. The knob keeps its own position for
the send of a track, so a send that was set to zero behind the knob's back
jumps back to that position on the first turn. Resetting the knob state would
mean touching the state of every track, which has side effects that have not
been measured. The stereo send therefore starts at the mono AUX 1 send, and
the caveat is recorded here.

The view drawing function at 0x80053c30 is hooked. In stereo the AUX 2 view
is drawn as the AUX 1 view, so the screen and the knob work on the one stereo
send whichever AUX button was pressed last.

The pre/post choice is still the stock AUX 1 one. It is not parked.

### The lights in stereo

The requirement is that in stereo both AUX lights stay lit and do not blink.
On the L6 the lights show the new mode for two seconds and then the stock
view indication returns, and they blink when the mode is stereo. Here the
view drawing hook lights both AUX lights again after every redraw, whichever
view is drawn, so they stay on for as long as the mode is stereo. When the
hold turns the pair off, the stock indication returns.

### The mode is not saved

The mode is a word in the added code's globals, which the loader's record
zeroes at start-up. The mixer starts mono at every power-on, and the hold
turns stereo on until the power goes off.

### The screen

A message on the screen when the mode changes is not in the image. The
display code has been read as far as the home page's text line, which the
stock code draws through 0x80005da8, and the text itself comes from the
page's state rather than from that call. Showing a message needs one more
experiment on the mixer before it can be built.

## Bring-up functions

The flash backup needs the stock flash read and the stock file calls. The
address map places the file calls (`tools/firmware/l6_bringup_sites.json`):

| L6 v1.20 | L6max | Function |
|---|---|---|
| 0x800616a9 | 0x800771a0 | open a file |
| 0x8005d8b9 | 0x800733e0 | close a handle |
| 0x80061ce1 | 0x800777c8 | read from a handle |
| 0x80063971 | 0x800795c8 | write to a handle |
| 0x80063639 | 0x800792a0 | delete a file |

The L6max's own update code shows how they are called. Paths are UTF-16 and
start with `A:\`, for example `A:\L6max.BIN` at 0x800c416c. Reading uses mode
0 and size 0x100. Writing a new file uses mode 0x102 and size 0x180, as the
code that writes `A:\ZOOM_L6max.sys` does.

The flash read is at 0x80021a30, which the version display calls for the
three installed versions. It takes an offset, a destination and a length, and
refuses a read that would pass 0x200000. The flash is 2 MB. The bootloader
occupies 0x0 to 0x50000, the system 0x50000 to 0x1f8000, and the last 32 KB
holds settings.

The stock compressor packs the audio code from 0x10428 bytes to 0xa673, and
the packed bytes expand back to the same code. That leaves 0x5db5 bytes in
the audio source span for packed added code, which is the room the release
layout needs.

## Flash backup image

`tools/firmware/build_backup.py` makes the image, and
`tests/emulation/verify_backup.py` checks it in an emulator. The added code
is `src/l6max/label_hook.S` and `src/l6max/backup.c`. When the Firmware page
is drawn, the hook makes the page's own formatting call, appends the letter c,
and then runs the backup once. The backup writes the whole flash, 0x200000
bytes, to `A:\FLASH.BIN` in 512 pieces of 4096 bytes. Each piece is sixteen
flash reads of 256 bytes.

The added code is 360 bytes, which is more than the 104 empty bytes after the
loader's table. It goes in the span the audio code's loader record reads from,
which is free once that record has run.

| What | Address | Bytes |
|---|---|---|
| Packed audio code | 0x800f4a48 | 0xa673 |
| Added code | 0x800ff0bc | 0x168 |
| Globals | 0x800ff8c0 | 0x1020 |
| Packed added code | 0x801008e0 | 0x157 |

The audio code's record now uses the stock decoder, so the audio code is the
stock one after start-up. Two more records in the empty slots after the table
expand the added code to its place and zero its globals. The table's end
pointer moves from 0x800e8c98 to 0x800e8cb8.

The file calls follow the L6max's own code. Opening for reading uses mode 0
and size 0x100, and creating uses mode 0x102 and size 0x180. Both return zero
on success. The buffer's cache lines are cleaned and invalidated by writing
their addresses to 0xE000EF70 before each flash read and before each write, as
the L6's query does.

The Main task has a 32,768-byte stack. Its creation call at 0x8007eeea passes
0x2000 words for the task named "Main". A count of the direct calls below the
file open puts its deepest path at about 2.1 KB, and that count does not
follow indirect calls. The L6's worker task, which writes files, used 3,188
bytes of its 8,192-byte stack in total, measured on the mixer.

The emulator check links the added code again, so it compares the image with
the code and not with the build's record of it. The stock file calls and the
flash read are replaced by stubs. The image ran on the mixer on 13 December
2026 and wrote the dump that `docs/flash-dump.md` describes.

## Versioning

The package's version field stays at the stock value, so Zoom's Editor and the
bootloader see stock. The Firmware page shows the stock version with the letter
c appended, for example "1.10c".

The hook is one instruction site, and it exists only on the L6max. The
Firmware page's draw function, 0x80039448, copies the installed system
version into an eight-byte text buffer at 0x80039486. The patch replaces that
four-byte call with a branch to a routine in the added code. The routine makes
the same call, so the buffer holds the stock version. It then writes "c" and a
terminator after it and resumes at 0x8003948a.

Only that line of the page changes. The version string the rest of the
firmware uses, at 0x8020aa86, stays stock, and so do the update screen and the
"Version: %s" message. The letter is a constant in the routine, and the label
follows whichever stock version the build was made from. The page has room
for the fifth character. The mixer showed 1.10c with the first image that
carried the hook.
