// saturn-recomp runtime — a picture shown by the game layer's own renderer instead of SDL's (host.cpp uses it when
// there is one and it opens). The window, the events and the pads stay the host's.
#pragma once
#include "video.h"
#include <SDL3/SDL.h>

struct HostOverlay { const uint32_t* px; int stride; SDL_Rect area; };      // ARGB, colours multiplied by alpha: `area` of the output, which px starts
struct HostGpu {
    virtual SDL_WindowFlags window_flags() = 0;             // set before the window is made, with what else it needs
    virtual bool open(SDL_Window* win) = 0;                 // false: it cannot, and has said why
    // Takes VDP2's memory and the sprites as they are now, to compose the picture itself: f gets its size and no pixels, and
    // comes back to show(). False: not a picture it composes, so vdp2_compose does.
    virtual bool compose(Frame& f) = 0;
    // The picture (null: the last one again) at `dst` of an out_w x out_h window, the overlay over it. Does not wait
    // for the display: the arguments are copied.
    virtual void show(const Frame* f, SDL_FRect dst, int out_w, int out_h, const HostOverlay* over) = 0;
    // The settings' [scene] section: before the first picture, and each time a key changes them
    struct Scene { bool native = true, wide = true, smooth = true, interpolate = true; int distance = 1; bool detail = false, relief = false; };
    virtual void scene(const Scene& s) = 0;
    virtual uint64_t pictures() const = 0;                  // drawn and shown so far: one that stays for several VBlanks counts once
    virtual void close() = 0;                               // stops, and says how it went
};
extern HostGpu* g_host_gpu;                                 // null: SDL's renderer
