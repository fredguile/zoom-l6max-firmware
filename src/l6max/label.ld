/* The version label routine, linked at its place inside the span the audio
 * code's copy leaves free (0x800f4a48 to 0x80104e70). tools/firmware/build_label.py
 * links this and reads the code segment. */
ENTRY(version_label)
PHDRS { code PT_LOAD FLAGS(5); }
MEMORY { added_code (rx) : ORIGIN = 0x800f5000, LENGTH = 0x100 }
SECTIONS {
  . = 0x800f5000;
  .text : { *(.text*) } >added_code :code
  /DISCARD/ : { *(.ARM.exidx*) *(.comment*) *(.note*) }
}
