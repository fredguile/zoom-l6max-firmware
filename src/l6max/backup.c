/* The flash backup: the mixer's whole serial flash written to A:\FLASH.BIN on the card.
 *
 * It runs in the Main task, when the Firmware page is drawn (label_hook.S calls
 * it after the version label). The file is written in 4 KiB pieces, each made
 * of sixteen 256-byte flash reads. The mixer does not answer the panel while
 * it runs. If the file is already on the card it is left alone, so delete it
 * before a new backup. If the card is missing the backup waits for the next
 * time the page is drawn.
 *
 * Stock L6max v1.10 addresses, read from the image (docs/porting.md).
 */
#include <stdint.h>

#define OPEN ((int32_t (*)(uint32_t *, const uint16_t *, uint32_t, uint32_t))0x800771a1u)
#define WRITE ((int32_t (*)(uint32_t, const void *, uint32_t, uint32_t *))0x800795c9u)
#define CLOSE ((int32_t (*)(uint32_t))0x800733e1u)
#define FLASH_READ ((int32_t (*)(uint32_t, void *, uint32_t))0x80021a31u)

#define FLASH_SIZE 0x200000u     /* the read refuses anything past this */
#define CHUNK 256u               /* one flash read */
#define PIECE 4096u              /* one file write */

static const uint16_t PATH[] = u"A:\\FLASH.BIN";

/* Zeroed by the loader's zero record at start-up. */
uint8_t backup_piece[PIECE] __attribute__((aligned(32)));
uint32_t backup_state;           /* 0 until the backup has run, then 1 */

/* Clean and invalidate the cache lines that hold a buffer. The data is then
 * in memory whatever the flash driver and the card driver do with the cache. */
static void cache_lines(const void *p, uint32_t n) {
    uint32_t a = (uint32_t)p & ~31u, end = ((uint32_t)p + n + 31u) & ~31u;
    __asm__ volatile("dsb" ::: "memory");
    for (; a < end; a += 32) *(volatile uint32_t *)0xe000ef70u = a;
    __asm__ volatile("dsb\n\tisb" ::: "memory");
}

void backup_step(void) {
    if (backup_state) return;
    uint32_t handle = 0, got = 0;
    if (!OPEN(&handle, PATH, 0, 0x100)) {          /* the file is already on the card */
        (void)CLOSE(handle);
        backup_state = 1;
        return;
    }
    if (OPEN(&handle, PATH, 0x102, 0x180)) return; /* no card, or the file cannot be made */
    backup_state = 1;
    for (uint32_t offset = 0; offset < FLASH_SIZE; offset += PIECE) {
        uint32_t failed = 0;
        for (uint32_t i = 0; i < PIECE; i += CHUNK) {
            cache_lines(backup_piece + i, CHUNK);
            if (FLASH_READ(offset + i, backup_piece + i, CHUNK)) { failed = 1; break; }
        }
        if (failed) break;
        cache_lines(backup_piece, PIECE);
        if (WRITE(handle, backup_piece, PIECE, &got) || got != PIECE) break;
    }
    (void)CLOSE(handle);
}
