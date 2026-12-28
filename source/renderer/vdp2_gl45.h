// Steep Slope Sliders PC: VDP2's picture composed on the graphics card (DESIGN.md 6.3), the same to the bit as the
// runtime's vdp2_compose for the settings vdp2_capture takes; it refuses the others, which stay the runtime's.
#pragma once
#include "video.h"
#include <cstdint>
#include <vector>

struct Vdp2Layer {                              // in the shader's order
    int32_t on, opaque, colors, big, one_word, no_flip, supplement, plane_w, plane_h, page_bytes, colour_base;
    int32_t prio, ratio, blend, offset;         // offset: 0 none, 1 A, 2 B
    int32_t x, y, dx, dy, plane[16];
};
struct Vdp2Setup {
    int32_t width, height, colour_mask, back, back_lines, line_colour, line_colour_lines, line_colour_under;
    int32_t add, second_ratio, shadows, back_offset, back_ratio, line_colour_ratio;
    int32_t type, window, mixed, blend_mode, blend_prio, clear_shadows, blend, offset, colour_base, prio[8], ratio[8];
    int32_t offsets[6], xp, yp, ldx, ldy, kx, ky;
    Vdp2Layer layer[5];                         // RBG0, NBG0-NBG3: the order that wins ties, after the sprites
    int32_t row_start[512];                     // RBG0's Xsp and Ysp of each line
};
struct Vdp2Capture {
    Vdp2Setup setup{};
    std::vector<uint8_t> memory;                // VRAM, then colour RAM
    std::vector<uint16_t> sprites;              // 512 x 256
};
bool vdp2_capture(Vdp2Capture& to);             // on the machine's thread; false: not a picture this draws

// GLSL: the memory, the settings, a layer's dots (cell) and the sprites' tables, at bindings 0 and 1
extern const char* const kVdp2Glsl;

class Vdp2Gl45 {
public:
    bool open();
    unsigned draw(const Vdp2Capture& c);        // the texture with the picture, its top line first
    void upload(const Vdp2Capture& c, bool with_sprites);       // memory and settings only, for the 3D scene
    unsigned sky();                             // RBG0's map: a texture that repeats, its first line first; 0: none
    unsigned memory() const { return memory_; }
    unsigned setup() const { return setup_; }
    uint64_t drawn() const { return drawn_; }   // pictures, each unlike the one before
private:
    unsigned program_ = 0, memory_ = 0, setup_ = 0, sprites_ = 0, target_ = 0, framebuffer_ = 0;
    int w_ = 0, h_ = 0;
    bool changed_ = true;                       // since the picture was drawn
    uint64_t drawn_ = 0;
    bool sky_changed_ = true;                   // since its map was
    unsigned sky_program_ = 0, sky_ = 0, sky_framebuffer_ = 0;
    int sky_size_ = 0;
    Vdp2Capture last_;                          // what the card has
};
