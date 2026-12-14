#!/usr/bin/env python3
"""Check the AUX 1 hold against the stock key code in an emulator.

  python tests/emulation/verify_hold.py [release/l6max/L6max.BIN]

What it checks:

1. The stock key handler, 0x80036a40, is given the two events the panel makes
   for AUX 1, (0, 0, 25, 0, 0) and (0, 1, 25, 0, 0). It hands the first to the
   view switch with the key down and the second with the key up. The stock
   view switch, 0x80053bb0, then draws the AUX 1 view for the first and does
   nothing for the second. The hold takes the meaning of the event's second
   word from there, so it cannot read it the wrong way round again.
2. The release image's key hook starts the hold on the first event and ends
   it on the second, and the stock handler runs each time.
3. The poll task posts one event after 1.5 s of holding and none when the
   button is let go before that. Main's receive hook turns the pair on for
   that event and off for the next one.

The stock code is run with the conditions of the home screen: no pop-up, no
recording, and the screen the view keys work on.
"""
import struct, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/firmware'))
import build_l6max
import l6max_image as image
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_FPEXC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_SP)

KEY_HANDLER = 0x80036a40       # Main's key handler
VIEW_SWITCH = 0x80053bb0       # the stock switch that selects a view
VIEW_DRAWING = 0x80053c30      # the stock drawing of a view
LIVE_KEYS = 0x80200408         # the byte that says which keys are live
LOOP = 0x80000908              # the body of the loader's loop
LOOP_EXIT = 0x8000091a         # where the loop falls through when it is done
TABLE = image.SCATTER_TABLE
TICKS = 0x8020ab4c             # the 1 ms tick
RECEIVE = 0x80027b30           # Main's event receive
C = 0x20016ad0                 # the mixer's channel block in RAM
POST = 0x80028088              # Main's event post
RECOMPUTE = 0x80010bf0         # every gain again
SELECT_LED = 0x8000c450        # the view's light
VIEW = 0x80462d2c              # the selected view, 0 to 9
PACKET = 0x202b1000
STATE = 0x202b2000
STACK = 0x202b0000
RETURN = 0x202b0100
PRESS = (0, 0, 25, 0, 0)       # AUX 1 goes down: category 0, key down, id 25
RELEASE = (0, 1, 25, 0, 0)     # AUX 1 comes up: category 0, key up, id 25
TOGGLE = (3, 0x4c364d58, 0, 0, 0)
HOLD_TICKS = 1500
ARM_TICKS = 1000


def machine(data):
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x80000000, 0x1000000)      # MAIN, and the RAM its variables live in
    uc.mem_map(0x20000000, 0x2c0000)       # RAM, up to the end of the audio regions
    uc.mem_write(image.LOAD_BASE, image.main_image(data))
    uc.mem_write(RETURN, b'\x70\x47')       # bx lr, where a run ends
    uc.reg_write(UC_ARM_REG_FPEXC, 0x40000000)   # the added code moves send levels as floats
    return uc


class Run:
    """One emulated call. It stops when the code reaches the return address."""

    def __init__(self, uc):
        self.uc, self.end = uc, RETURN
        uc.hook_add(UC_HOOK_CODE, self.stop)

    def stop(self, uc, address, size, user):
        if address == self.end:
            uc.emu_stop()

    def __call__(self, address, args=()):
        self.end = RETURN
        uc = self.uc
        uc.reg_write(UC_ARM_REG_SP, STACK)
        uc.reg_write(UC_ARM_REG_LR, RETURN | 1)
        for reg, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            uc.reg_write(reg, value)
        uc.emu_start(address | 1, RETURN + 2, count=2_000_000)
        return uc.reg_read(UC_ARM_REG_R0)


def returns(value):
    """A hook that returns from the function it is on, with r0 = value."""
    def hook(uc, address, size, user):
        uc.reg_write(UC_ARM_REG_R0, value)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    return hook


def records(uc, into):
    """A hook that notes the four argument registers and the fifth word, then returns."""
    def hook(uc, address, size, user):
        fifth = struct.unpack('<I', bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_SP), 4)))[0]
        into.append([uc.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]
                    + [fifth])
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    return hook


def note(uc, address, size, user):
    """A hook that notes the three argument registers, then returns."""
    user.append([uc.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)])
    uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))


def word(uc, address):
    return struct.unpack('<I', bytes(uc.mem_read(address, 4)))[0]


def check_stock(stock):
    """The stock code's own reading of the two events."""
    uc = machine(stock)
    run = Run(uc)
    switches = []
    for address, value in ((0x80000790, 0),      # the formatter of the handler's log line
                           (0x80005f38, 0),      # a pop-up is open: no
                           (0x8000b3e0, 0),      # the recorder is busy: no
                           (0x8000b528, 0),      # the screen the view keys work on
                           (0x80024e98, 0)):     # the log
        uc.hook_add(UC_HOOK_CODE, returns(value), begin=address, end=address)
    uc.mem_write(LIVE_KEYS, bytes([2]))         # the keys that are live in this state
    watch = uc.hook_add(UC_HOOK_CODE, note, begin=VIEW_SWITCH, end=VIEW_SWITCH, user_data=switches)
    for event in (PRESS, RELEASE):
        uc.mem_write(PACKET, struct.pack('<5I', *event))
        run(KEY_HANDLER, (PACKET, STATE))
    uc.hook_del(watch)
    if [call[:2] for call in switches] != [[4, 1], [4, 0]]:
        raise SystemExit(f'the stock key handler handed the view switch {switches}, not AUX 1 down then up')

    drawn = []
    uc.hook_add(UC_HOOK_CODE, note, begin=VIEW_DRAWING, end=VIEW_DRAWING, user_data=drawn)
    uc.hook_add(UC_HOOK_CODE, returns(0), begin=0x80052e30, end=0x80052e30)   # the view did not change
    run(VIEW_SWITCH, (4, 1))
    if [call[0] for call in drawn] != [4]:
        raise SystemExit(f'the stock view switch drew {drawn} for a press, not the AUX 1 view')
    drawn.clear()
    run(VIEW_SWITCH, (4, 0))
    if drawn:
        raise SystemExit('the stock view switch drew a view for a release')
    print('stock: (0, 0, 25, 0, 0) is AUX 1 down and (0, 1, 25, 0, 0) is AUX 1 up')


def check_image(data, stock, layout):
    """The release image's hold, from the key hook to the mode."""
    uc = machine(data)
    run = Run(uc)
    names = layout.names
    code_start = build_l6max.CODE_START
    uc.reg_write(UC_ARM_REG_SP, STACK)
    uc.reg_write(UC_ARM_REG_R4, TABLE + 16 * 11)
    uc.reg_write(UC_ARM_REG_R5, TABLE + 16 * 13)
    uc.reg_write(UC_ARM_REG_LR, LOOP_EXIT | 1)
    uc.emu_start(LOOP | 1, LOOP_EXIT, count=20_000_000)
    if bytes(uc.mem_read(code_start, len(layout.code))) != layout.code:
        raise SystemExit('the loader did not put the added code at its place')

    originals, posts, drawn = [], [], []
    uc.hook_add(UC_HOOK_CODE, records(uc, originals), begin=names['key_original'] & ~1, end=names['key_original'] & ~1)
    uc.hook_add(UC_HOOK_CODE, records(uc, posts), begin=POST, end=POST)
    uc.hook_add(UC_HOOK_CODE, returns(0), begin=RECEIVE, end=RECEIVE)
    uc.hook_add(UC_HOOK_CODE, returns(0), begin=RECOMPUTE, end=RECOMPUTE)
    uc.hook_add(UC_HOOK_CODE, returns(0), begin=SELECT_LED, end=SELECT_LED)
    uc.hook_add(UC_HOOK_CODE, note, begin=names['view_draw_original'] & ~1, end=names['view_draw_original'] & ~1,
                user_data=drawn)

    def tick(now):
        uc.mem_write(TICKS, struct.pack('<I', now))

    def event(words):
        uc.mem_write(PACKET, struct.pack('<5I', *words))

    def hook(words, now):
        tick(now)
        event(words)
        run(names['key_hook'] & ~1, (PACKET, STATE))

    def poll(start, end):
        for now in range(start, end, 25):
            tick(now)
            run(names['panel_poll'] & ~1)

    def receive(words, now):
        tick(now)
        event(words)
        run(names['main_receive'] & ~1, (PACKET,))

    def mode():
        return word(uc, names['aux_mode'])

    def sends():
        return [struct.unpack('<f', bytes(uc.mem_read(C + 0x170 + 8 * j, 4)))[0] for j in range(12)]

    def down():
        return word(uc, names['aux1_down'])

    # Main has received an event, so the hold counts from one second later.
    receive((0, 0, 9, 0, 0), 10_000)
    poll(10_000, 11_000)
    if posts or down():
        raise SystemExit('the hold started without a press')

    hook(PRESS, 11_000)
    if not down():
        raise SystemExit('the press event did not start the hold')
    poll(11_000, 11_000 + HOLD_TICKS - 25)
    if posts:
        raise SystemExit('the hold fired before 1.5 s')
    poll(11_000 + HOLD_TICKS, 11_000 + HOLD_TICKS + 500)
    if len(posts) != 1 or posts[0] != list(TOGGLE):
        raise SystemExit(f'1.5 s of holding posted {posts}')
    if len(originals) != 1:
        raise SystemExit('the stock key handler did not run for the press')
    hook(RELEASE, 11_000 + HOLD_TICKS + 500)
    if down():
        raise SystemExit('the release event did not end the hold')
    if len(originals) != 2:
        raise SystemExit('the stock key handler did not run for the release')
    uc.mem_write(VIEW, bytes([4]))            # the AUX 1 view is on screen
    for j in range(12):
        uc.mem_write(C + 0x170 + 8 * j, struct.pack('<f', 0.25 + j / 100))
    mono = sends()
    receive(TOGGLE, 11_000 + HOLD_TICKS + 600)
    if mode() != 1 or [call[0] for call in drawn] != [4]:
        raise SystemExit(f'Main did not turn the pair on: mode {mode()}, drawn {drawn}')
    if sends() != mono:
        raise SystemExit(f'the stereo send did not start at the mono AUX 1 send: {sends()}')

    # A press that is let go before 1.5 s does nothing.
    hook(PRESS, 13_000)
    poll(13_000, 13_000 + HOLD_TICKS - 200)
    hook(RELEASE, 13_000 + HOLD_TICKS - 200)
    poll(13_000 + HOLD_TICKS - 200, 13_000 + HOLD_TICKS + 500)
    if len(posts) != 1:
        raise SystemExit('a short press posted an event')

    # The next hold turns the pair off again.
    hook(PRESS, 15_000)
    poll(15_000, 15_000 + HOLD_TICKS + 100)
    if len(posts) != 2:
        raise SystemExit('the second hold posted nothing')
    hook(RELEASE, 15_000 + HOLD_TICKS + 200)
    receive(TOGGLE, 15_000 + HOLD_TICKS + 300)
    if mode() != 0 or [call[0] for call in drawn] != [4, 4]:
        raise SystemExit(f'the second hold did not turn the pair off: mode {mode()}, drawn {drawn}')
    if sends() != mono:
        raise SystemExit(f'the mono AUX 1 sends did not come back: {sends()}')
    print('image: a press starts the hold, a release ends it, 1.5 s posts one event, and the event toggles the mode')
    print('image: the stereo send starts at the mono AUX 1 send and the mono sends come back')


def check_diagnostic(data, layout):
    """The diagnostic image's lights: the id of the last key event, in binary."""
    uc = machine(data)
    run = Run(uc)
    names = layout.names
    code_start = build_l6max.CODE_START
    uc.reg_write(UC_ARM_REG_SP, STACK)
    uc.reg_write(UC_ARM_REG_R4, TABLE + 16 * 11)
    uc.reg_write(UC_ARM_REG_R5, TABLE + 16 * 13)
    uc.reg_write(UC_ARM_REG_LR, LOOP_EXIT | 1)
    uc.emu_start(LOOP | 1, LOOP_EXIT, count=20_000_000)
    if bytes(uc.mem_read(code_start, len(layout.code))) != layout.code:
        raise SystemExit('the loader did not put the added code at its place')
    uc.hook_add(UC_HOOK_CODE, returns(0), begin=names['key_original'] & ~1, end=names['key_original'] & ~1)
    uc.hook_add(UC_HOOK_CODE, returns(0), begin=names['view_draw_original'] & ~1,
                end=names['view_draw_original'] & ~1)

    uc.mem_write(PACKET, struct.pack('<5I', *PRESS))
    run(names['key_hook'] & ~1, (PACKET, STATE))
    if word(uc, names['diag_id']) != 25:
        raise SystemExit('the diagnostic image did not note the id of the press')

    lights = []
    uc.hook_add(UC_HOOK_CODE, note, begin=SELECT_LED, end=SELECT_LED, user_data=lights)
    run(names['panel_draw'] & ~1, (9,))
    # The id 25 is 1, 8 and 16: the light of the view 0, EFX and SUBMIX.
    if [call[:2] for call in lights] != [[0, 1], [1, 0], [2, 0], [3, 0], [4, 0], [5, 0], [6, 1], [7, 1], [8, 0], [9, 0]]:
        raise SystemExit(f'the diagnostic image lights {lights}, not the id 25')
    print('diagnostic: the id of the last key event is shown in binary')


def main():
    diagnostic = '--diagnostic' in sys.argv[1:]
    arguments = [a for a in sys.argv[1:] if not a.startswith('--')]
    name = 'L6max-diag.BIN' if diagnostic else 'L6max.BIN'
    path = Path(arguments[0]) if arguments else ROOT / 'release/l6max' / name
    data = path.read_bytes()
    stock = image.load()
    if image.stored_checksum(data) != image.checksum(data):
        raise SystemExit(f'{path}: the checksum does not match')
    layout = build_l6max.plan(stock, diagnostic)
    check_stock(stock)
    check_image(data, stock, layout)
    if diagnostic:
        check_diagnostic(data, layout)


if __name__ == '__main__':
    main()
