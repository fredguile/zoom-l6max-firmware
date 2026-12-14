/* The mode-bytes probe, linked at its place inside the span the audio code's
 * copy leaves free (0x800f4a48 to 0x80104e70). tools/firmware/build_probe.py
 * links this and reads the code segment. The two stock addresses the routine
 * calls are absolute symbols, so the calls are plain Thumb-2 branches. */
ENTRY(mode_probe)
stock_formatter = 0x8009211d;     /* the Firmware page's formatter, with the Thumb bit */
settings_save = 0x8000c169;       /* the settings save request, with the Thumb bit */
PHDRS { code PT_LOAD FLAGS(5); }
MEMORY { added_code (rx) : ORIGIN = 0x800f5000, LENGTH = 0x100 }
SECTIONS {
  . = 0x800f5000;
  .text : { *(.text*) } >added_code :code
  /DISCARD/ : { *(.ARM.exidx*) *(.comment*) *(.note*) }
}
