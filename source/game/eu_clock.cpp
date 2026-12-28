// The European release at 30 steps a second: the constants of patches_eu.inc in the program the disc gives, and the
// function that writes a time (0600AB38).
//
// The disc's own takes a step for 1/25 s: its hundredths are the steps left times 4, with no division a constant could
// change. This gives the American one's text, M'SS"HH, in the same buffer.
#include "saturn.h"
#include "../versions/version.h"

#if SSS_VERSION == 1
static void patch() {
    struct Patch { uint32_t at; int size; uint32_t after; };    // size 0: `after` is the check of the disc's words
    static constexpr Patch kPatches[] = {
#include "../versions/patches_eu.inc"
    };
    uint32_t check = 0x811C9DC5, want = 0;                      // FNV-1a of the words before they change
    for (const Patch& p : kPatches)
        if (p.size == 0) want = p.after;
        else for (int i = 0; i < p.size; ++i) check = (check ^ ld8(p.at + (uint32_t)i)) * 0x01000193u;
    if (check != want) sat_fatal("the program is not the European release's");
    for (const Patch& p : kPatches)
        if (p.size == 4) st32(p.at, p.after);
        else if (p.size == 2) st16(p.at, (uint16_t)p.after);
}
static const bool g_set = [] { g_sat_program_loaded = patch; return true; }();

static void digits(int32_t value, int count, uint32_t to) {
    for (to += (uint32_t)count; count > 0; --count, value /= 10) st8(--to, (uint8_t)(value % 10 + '0'));
}
#endif

void sss_time_text(SH2Context& c) {
#if SSS_VERSION == 1
    const int32_t steps = (int32_t)c.r[4], seconds = steps / 30, minutes = seconds / 60;
    const uint32_t hundredths = ld32(0x0600ABD4);       // where the function keeps the buffer's address
    digits((steps - seconds * 30) * 100 / 30, 2, hundredths);
    digits(seconds - minutes * 60, 2, hundredths - 3);
    digits(minutes, 1, hundredths - 5);
    st8(hundredths - 4, '\'');
    st8(hundredths - 1, '"');
    st8(hundredths + 2, 0);
    c.r[0] = hundredths - 5;
#else
    (void)c;
#endif
}
