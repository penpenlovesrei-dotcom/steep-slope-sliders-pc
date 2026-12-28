// Steep Slope Sliders PC: vdp2_gl45.h.
#include "vdp2_gl45.h"
#include "gl45.h"
#include "saturn.h"
#include <algorithm>
#include <cstring>
#include <string>

namespace {

uint16_t reg(uint32_t o) { return (uint16_t)(g_vdp2_regs[o] << 8 | g_vdp2_regs[o + 1]); }
uint16_t vw(uint32_t a) { a &= 0x7FFFE; return (uint16_t)(g_vdp2_vram[a] << 8 | g_vdp2_vram[a + 1]); }
uint32_t vl(uint32_t a) { return (uint32_t)vw(a) << 16 | vw(a + 2); }
int32_t sext(uint32_t v, int bits) { return (int32_t)(v << (32 - bits)) >> (32 - bits); }

// The settings the shader draws. Everything else (windows, line scroll, bitmaps, coefficient tables, special
// functions, gradation, mosaic, the high resolutions) goes to vdp2_compose.
bool drawable() {
    const uint16_t tvmd = reg(0x00), bgon = reg(0x20), ccctl = reg(0xEC);
    if (!(tvmd & 0x8000) || (tvmd & 7) > 1 || (tvmd >> 6 & 3) == 3) return false;
    if ((reg(0x0E) >> 12 & 3) > 1 || bgon & 0x20 || reg(0x22) & 0xF || reg(0x9A) & 0x0F0F) return false;
    if ((reg(0xD0) | reg(0xD2) | reg(0xD4)) & 0x2A2A || reg(0xD6) & 0x2A00) return false;
    if (reg(0xEA) || reg(0xEE) || ccctl & 0x8400) return false;
    if ((reg(0xE0) & 0xF) > 7) return false;
    if (bgon & 1 && ((reg(0x28) >> 4 & 7) > 1 || reg(0x28) & 2)) return false;
    if (bgon & 2 && ((reg(0x28) >> 12 & 3) > 1 || reg(0x28) & 0x200)) return false;
    if (bgon & 0x10 && ((reg(0xB0) & 3) || reg(0xB4) & 1 || (reg(0x2A) >> 12 & 7) > 1 || reg(0x2A) & 0x200 || reg(0x3A) >> 10 & 3)) return false;
    return !(vdp1_reg_read(0, 2) & 2) && vdp1_row(0);
}

int offset_of(int bit) { return !(reg(0x110) >> bit & 1) ? 0 : reg(0x112) >> bit & 1 ? 2 : 1; }

void names(Vdp2Layer& s, uint16_t pncn, int size, uint32_t map_offset, uint32_t maps, int planes) {
    s.one_word = pncn >> 15 & 1;
    s.no_flip = pncn >> 14 & 1;
    s.supplement = pncn & 0x3FF;
    s.plane_w = size == 0 ? 1 : 2;
    s.plane_h = size == 3 ? 2 : 1;
    s.page_bytes = (s.big ? 0x800 : 0x2000) * (s.one_word ? 1 : 2);
    const uint32_t mask = (uint32_t)(s.plane_w * s.plane_h - 1);
    for (int i = 0; i < planes; ++i) {
        const uint32_t map = reg(maps + (i / 2) * 2) >> ((i & 1) * 8) & 0x3F;
        s.plane[i] = (int32_t)(((map_offset << 6 | map) & ~mask) * (uint32_t)s.page_bytes);
    }
}

void nbg(int n, Vdp2Layer& s) {
    const uint16_t bgon = reg(0x20);
    const int shift = (n & 1) * 8;
    s.opaque = bgon >> (8 + n) & 1;
    const int chctl = n < 2 ? reg(0x28) >> shift : reg(0x2A) >> ((n - 2) * 4);
    s.colors = n < 2 ? chctl >> 4 & 7 : chctl >> 1 & 1;
    if (n == 1) s.colors &= 3;
    s.big = chctl & 1;
    names(s, reg(0x30 + n * 2), reg(0x3A) >> (n * 2) & 3, reg(0x3C) >> (n * 4) & 7, 0x40 + n * 4, 4);
    s.colour_base = (reg(0xE4) >> (n * 4) & 7) << 8;
    if (n < 2) {
        const uint32_t b = 0x70 + n * 0x10;
        s.x = (reg(b) & 0x7FF) << 8 | reg(b + 2) >> 8;
        s.y = (reg(b + 4) & 0x7FF) << 8 | reg(b + 6) >> 8;
        s.dx = (reg(b + 8) & 7) << 8 | reg(b + 10) >> 8;
        s.dy = (reg(b + 12) & 7) << 8 | reg(b + 14) >> 8;
    } else {
        const uint32_t b = 0x90 + (n - 2) * 4;
        s.x = (reg(b) & 0x7FF) << 8;
        s.y = (reg(b + 2) & 0x7FF) << 8;
        s.dx = s.dy = 0x100;
    }
    s.prio = reg(0xF8 + (n / 2) * 2) >> shift & 7;
    s.ratio = reg(0x108 + (n / 2) * 2) >> shift & 0x1F;
    s.blend = reg(0xEC) >> n & 1;
    s.offset = offset_of(n);
    s.on = (bgon >> n & 1) && s.prio;
}

void rbg0(Vdp2Setup& u) {
    Vdp2Layer& s = u.layer[0];
    s.opaque = reg(0x20) >> 12 & 1;
    s.colors = reg(0x2A) >> 12 & 7;
    s.big = reg(0x2A) >> 8 & 1;
    names(s, reg(0x38), reg(0x3A) >> 8 & 3, reg(0x3E) & 7, 0x50, 16);
    s.colour_base = (reg(0xE6) & 7) << 8;
    s.prio = reg(0xFC) & 7;
    s.ratio = reg(0x10C) & 0x1F;
    s.blend = reg(0xEC) >> 4 & 1;
    s.offset = offset_of(4);
    s.on = (reg(0x20) >> 4 & 1) && s.prio;
    if (!s.on) return;
    const uint32_t a = ((uint32_t)(reg(0xBC) & 7) << 16 | (reg(0xBE) & 0xFFFE)) * 2 & 0xFFF7C;
    auto fixed = [&](uint32_t o, int bits) { return sext(vl(a + o) >> 6, bits); };
    auto whole = [&](uint32_t o) { return sext(vw(a + o), 14); };
    int32_t m[6];
    for (int k = 0; k < 6; ++k) m[k] = fixed(0x1C + k * 4, 14);
    const int32_t px = whole(0x34), py = whole(0x36), pz = whole(0x38), cx = whole(0x3C), cy = whole(0x3E), cz = whole(0x40);
    u.xp = m[0] * (px - cx) + m[1] * (py - cy) + m[2] * (pz - cz) + cx * 1024 + fixed(0x44, 24);
    u.yp = m[3] * (px - cx) + m[4] * (py - cy) + m[5] * (pz - cz) + cy * 1024 + fixed(0x48, 24);
    const int32_t dx = fixed(0x14, 13), dy = fixed(0x18, 13);
    u.ldx = (m[0] * dx + m[1] * dy) >> 10;
    u.ldy = (m[3] * dx + m[4] * dy) >> 10;
    u.kx = sext(vl(a + 0x4C), 24);
    u.ky = sext(vl(a + 0x50), 24);
    const int64_t dxst = fixed(0x0C, 13), dyst = fixed(0x10, 13), z0 = fixed(0x08, 23) - pz * 1024;
    for (int y = 0; y < u.height; ++y) {
        const int64_t x0 = fixed(0x00, 23) + dxst * y - px * 1024, y0 = fixed(0x04, 23) + dyst * y - py * 1024;
        u.row_start[y * 2] = (int32_t)((m[0] * x0 + m[1] * y0 + m[2] * z0) >> 10);
        u.row_start[y * 2 + 1] = (int32_t)((m[3] * x0 + m[4] * y0 + m[5] * z0) >> 10);
    }
}

const char* const kVertex = R"(#version 450 core
void main() { gl_Position = vec4(vec2(gl_VertexID & 1, gl_VertexID >> 1) * 4.0 - 1.0, 0.0, 1.0); })";

}  // namespace

const char* const kVdp2Glsl = R"(
struct Layer {
    int on, opaque, colors, big, one_word, no_flip, supplement, plane_w, plane_h, page_bytes, colour_base;
    int prio, ratio, blend, offset, x, y, dx, dy, plane[16];
};
layout(std430, binding = 0) readonly buffer Memory { uint mem[]; };
layout(std430, binding = 1) readonly buffer Setup {
    int width, height, colour_mask, back, back_lines, line_colour, line_colour_lines, line_colour_under;
    int add, second_ratio, shadows, back_offset, back_ratio, line_colour_ratio;
    int type, window, mixed, blend_mode, blend_prio, clear_shadows, blend, offset, colour_base, prio[8], ratio[8];
    int offsets[6], xp, yp, ldx, ldy, kx, ky;
    Layer layer[5];
    int row_start[512];
};
struct Dot { ivec3 rgb; int prio, ratio, offset; bool blend, shade; };

uint vb(uint a) { a &= 0x7FFFFu; return mem[a >> 2] >> ((a & 3u) * 8u) & 255u; }
uint word(uint a) { uint w = mem[a >> 2] >> ((a & 2u) * 8u); return (w & 255u) << 8 | (w >> 8 & 255u); }
uint vw(uint a) { return word(a & 0x7FFFEu); }
ivec3 rgb555(uint v) { return ivec3(v & 31u, v >> 5 & 31u, v >> 10 & 31u) << 3; }
uint colour(uint i) { return word(0x80000u + (i & uint(colour_mask)) * 2u); }

// The dot of layer l at (x, y) of its map, `side` planes wide; false where it is transparent.
bool cell(int l, uint side, uint x, uint y, inout Dot d) {
    uint pw = uint(layer[l].plane_w) * 512u, ph = uint(layer[l].plane_h) * 512u, size = layer[l].big != 0 ? 16u : 8u;
    uint ix = x % pw, iy = y % ph;
    uint page = (iy / 512u) * uint(layer[l].plane_w) + ix / 512u;
    uint cx = (ix % 512u) / size, cy = (iy % 512u) / size;
    uint at = uint(layer[l].plane[(y / ph) * side + x / pw]) + page * uint(layer[l].page_bytes)
            + (cy * (512u / size) + cx) * (layer[l].one_word != 0 ? 2u : 4u);
    uint chr, pal, w = vw(at), extra = uint(layer[l].supplement);
    bool hf = false, vf = false;
    if (layer[l].one_word != 0) {
        pal = layer[l].colors == 0 ? (w >> 12 & 15u) | (extra >> 1 & 0x70u) : w >> 8 & 0x70u;
        if (layer[l].no_flip == 0) {
            hf = (w & 0x400u) != 0u;
            vf = (w & 0x800u) != 0u;
            chr = layer[l].big != 0 ? (w & 0x3FFu) << 2 | (extra & 3u) | (extra & 0x1Cu) << 10 : (w & 0x3FFu) | (extra & 0x1Fu) << 10;
        } else {
            chr = layer[l].big != 0 ? (w & 0xFFFu) << 2 | (extra & 3u) | (extra & 0x10u) << 10 : (w & 0xFFFu) | (extra & 0x1Cu) << 10;
        }
    } else {
        hf = (w & 0x4000u) != 0u;
        vf = (w & 0x8000u) != 0u;
        pal = w & 0x7Fu;
        chr = vw(at + 2u) & 0x7FFFu;
    }
    uint px = ix % size, py = iy % size;
    if (hf) px = size - 1u - px;
    if (vf) py = size - 1u - py;
    uint base = chr * 32u;
    if (layer[l].big != 0) base += ((py >> 3) * 2u + (px >> 3)) * (layer[l].colors == 0 ? 32u : 64u);
    uint i = (py & 7u) * 8u + (px & 7u), v;
    if (layer[l].colors == 0) {
        v = vb(base + i / 2u);
        v = (i & 1u) != 0u ? v & 15u : v >> 4;
    } else {
        v = vb(base + i);
    }
    if (v == 0u && layer[l].opaque == 0) return false;
    d.rgb = rgb555(colour((layer[l].colors == 0 ? pal * 16u : (pal & 0x70u) * 16u) + v + uint(layer[l].colour_base)));
    return true;
}

const ivec4 kPrio[8] = ivec4[8](ivec4(14, 3, 11, 7), ivec4(13, 7, 11, 3), ivec4(14, 1, 11, 7), ivec4(13, 3, 11, 3),
                                ivec4(13, 3, 10, 7), ivec4(12, 7, 11, 1), ivec4(12, 7, 10, 3), ivec4(12, 7, 9, 7));
const int kDots[8] = int[8](0x7FF, 0x7FF, 0x7FF, 0x7FF, 0x3FF, 0x7FF, 0x3FF, 0x1FF);
)";

namespace {

const char* const kFragment = R"(
layout(binding = 0) uniform usampler2D sprites;
layout(location = 0) out vec4 result;

// (a * b) >> 16 of the 64-bit product
int scaled(int a, int b) {
    int high, low;
    imulExtended(a, b, high, low);
    return high << 16 | int(uint(low) >> 16);
}

Dot layer_dot(int l, int x, int y) {
    Dot d = Dot(ivec3(0), 0, layer[l].ratio, layer[l].offset, layer[l].blend != 0, false);
    if (layer[l].on == 0) return d;
    bool drawn;
    if (l == 0) {
        uint ix = uint(xp + scaled(kx, row_start[y * 2] + ldx * x)) >> 10, iy = uint(yp + scaled(ky, row_start[y * 2 + 1] + ldy * x)) >> 10;
        drawn = cell(l, 4u, ix & (uint(layer[l].plane_w) * 2048u - 1u), iy & (uint(layer[l].plane_h) * 2048u - 1u), d);
    } else {
        uint sx = uint(layer[l].x + x * layer[l].dx) >> 8, sy = uint(layer[l].y + y * layer[l].dy) >> 8;
        drawn = cell(l, 2u, sx & (uint(layer[l].plane_w) * 1024u - 1u), sy & (uint(layer[l].plane_h) * 1024u - 1u), d);
    }
    if (drawn) d.prio = layer[l].prio;
    return d;
}

Dot sprite_dot(int x, int y, out int shadow) {
    Dot d = Dot(ivec3(0), 0, 0, offset, false, false);
    shadow = 0;
    int v = x < 512 && y < 256 ? int(texelFetch(sprites, ivec2(x, y), 0).r) : 0;
    if (v == 0) return d;
    bool msb = true, dark = false;
    int p;
    if (mixed != 0 && (v & 0x8000) != 0) {
        d.rgb = rgb555(uint(v));
        p = prio[0];
        d.ratio = ratio[0];
    } else {
        int dc = v & kDots[type];
        bool msb_shadow = type >= 2 && window == 0 && (v & 0x8000) != 0;
        if (dc == kDots[type] - 1) dark = true;
        else if (msb_shadow && (v & 0x7FFF) == 0) {
            if (clear_shadows == 0) return d;
            dark = true;
        } else if (dc == 0) return d;
        d.shade = msb_shadow;
        ivec4 t = kPrio[type];
        p = prio[v >> t.x & t.y];
        d.ratio = ratio[v >> t.z & t.w];
        uint c = colour(uint(dc + colour_base));
        d.rgb = rgb555(c);
        msb = (c & 0x8000u) != 0u;
    }
    d.blend = blend != 0 && (blend_mode == 0 ? p <= blend_prio : blend_mode == 1 ? p == blend_prio : blend_mode == 2 ? p >= blend_prio : msb);
    if (dark) shadow = p;
    else d.prio = p;
    return d;
}

void main() {
    int x = int(gl_FragCoord.x), y = int(gl_FragCoord.y);
    Dot back_dot = Dot(rgb555(vw(uint(back + (back_lines != 0 ? y * 2 : 0)))), 0, back_ratio, back_offset, false, false);
    int shadow, top = 0;                        // 0: the back screen; 1 sprites, 2 RBG0, 3 to 6 NBG0 to NBG3
    Dot first = back_dot, second = back_dot;
    for (int k = 1; k <= 6; ++k) {
        Dot d = k == 1 ? sprite_dot(x, y, shadow) : layer_dot(k - 2, x, y);
        if (d.prio > first.prio) { second = first; first = d; top = k; }
        else if (d.prio > second.prio) second = d;
    }
    // the bits LNCLEN and SDCTL have for each: NBG0 to NBG3, RBG0, then the sprites, or the back screen
    int bit = top == 2 ? 4 : top >= 3 ? top - 3 : 5;
    if (top > 0 && (line_colour_under >> bit & 1) != 0) {
        second.rgb = rgb555(colour(vw(uint(line_colour + (line_colour_lines != 0 ? y * 2 : 0))) & 0x7FFu));
        second.ratio = line_colour_ratio;
    }
    ivec3 c = first.rgb;
    if (top > 0 && first.blend) {
        int r = second_ratio != 0 ? second.ratio : first.ratio;
        c = add != 0 ? min(first.rgb + second.rgb, ivec3(255)) : (first.rgb * (31 - r) + second.rgb * (r + 1)) >> 5;
    }
    if (first.offset != 0) {
        int o = (first.offset - 1) * 3;
        c = clamp(c + ivec3(offsets[o], offsets[o + 1], offsets[o + 2]), 0, 255);
    }
    if (top == 1 ? first.shade : shadow != 0 && shadow >= first.prio && (shadows >> bit & 1) != 0) c >>= 1;
    result = vec4(vec3(c) / 255.0, 1.0);
})";

const char* const kSkyMap = R"(
layout(location = 0) out vec4 result;
void main() {
    uvec2 at = uvec2(gl_FragCoord.xy);
    Dot d = Dot(rgb555(vw(uint(back))), 0, 0, 0, false, false);
    cell(0, 4u, at.x & (uint(layer[0].plane_w) * 2048u - 1u), at.y & (uint(layer[0].plane_h) * 2048u - 1u), d);
    result = vec4(vec3(d.rgb) / 255.0, 1.0);
})";

}  // namespace

bool vdp2_capture(Vdp2Capture& to) {
    if (!drawable()) return false;
    Vdp2Setup& u = to.setup;
    u = Vdp2Setup{};
    u.width = reg(0x00) & 1 ? 352 : 320;
    u.height = vdp2_lines();
    u.colour_mask = (reg(0x0E) >> 12 & 3) == 1 ? 0x7FF : 0x3FF;
    u.back = (int32_t)(((uint32_t)(reg(0xAC) & 7) << 16 | reg(0xAE)) * 2);
    u.back_lines = reg(0xAC) >> 15;
    u.line_colour = (int32_t)(((uint32_t)(reg(0xA8) & 7) << 16 | reg(0xAA)) * 2);
    u.line_colour_lines = reg(0xA8) >> 15;
    u.line_colour_under = reg(0xE8);
    u.add = reg(0xEC) >> 8 & 1;
    u.second_ratio = reg(0xEC) >> 9 & 1;
    u.shadows = reg(0xE2);
    u.back_offset = offset_of(5);
    u.back_ratio = reg(0x10E) >> 8 & 0x1F;
    u.line_colour_ratio = reg(0x10E) & 0x1F;
    const uint16_t spctl = reg(0xE0);
    u.type = spctl & 0xF;
    u.window = spctl >> 4 & 1;
    u.mixed = spctl >> 5 & 1;
    u.blend_mode = spctl >> 12 & 3;
    u.blend_prio = spctl >> 8 & 7;
    u.clear_shadows = reg(0xE2) >> 8 & 1;
    u.blend = reg(0xEC) >> 6 & 1;
    u.offset = offset_of(6);
    u.colour_base = (reg(0xE6) >> 4 & 7) << 8;
    for (int i = 0; i < 8; ++i) {
        u.prio[i] = reg(0xF0 + (i / 2) * 2) >> ((i & 1) * 8) & 7;
        u.ratio[i] = reg(0x100 + (i / 2) * 2) >> ((i & 1) * 8) & 0x1F;
    }
    for (int i = 0; i < 6; ++i) u.offsets[i] = sext(reg(0x114 + i * 2) & 0x1FF, 9);
    rbg0(u);
    for (int n = 0; n < 4; ++n)
        if (reg(0x20) >> n & 1) nbg(n, u.layer[1 + n]);
    to.memory.resize(sizeof g_vdp2_vram + sizeof g_vdp2_cram);
    std::memcpy(to.memory.data(), g_vdp2_vram, sizeof g_vdp2_vram);
    std::memcpy(to.memory.data() + sizeof g_vdp2_vram, g_vdp2_cram, sizeof g_vdp2_cram);
    to.sprites.resize(512 * 256);
    std::memcpy(to.sprites.data(), vdp1_row(0), 512 * 256 * 2);
    return true;
}

bool Vdp2Gl45::open() {
    program_ = gl45_program(kVertex, (std::string("#version 450 core\n") + kVdp2Glsl + kFragment).c_str());
    sky_program_ = gl45_program(kVertex, (std::string("#version 450 core\n") + kVdp2Glsl + kSkyMap).c_str());
    if (!program_ || !sky_program_) return false;
    last_.memory.assign(sizeof g_vdp2_vram + sizeof g_vdp2_cram, 0);
    last_.sprites.assign(512 * 256, 0);
    sss_glCreateBuffers(1, &memory_);
    sss_glNamedBufferStorage(memory_, (GLsizeiptr)last_.memory.size(), last_.memory.data(), GL_DYNAMIC_STORAGE_BIT);
    sss_glCreateBuffers(1, &setup_);
    sss_glNamedBufferStorage(setup_, sizeof(Vdp2Setup), &last_.setup, GL_DYNAMIC_STORAGE_BIT);
    sss_glCreateTextures(GL_TEXTURE_2D, 1, &sprites_);
    sss_glTextureStorage2D(sprites_, 1, GL_R16UI, 512, 256);
    sss_glTextureSubImage2D(sprites_, 0, 0, 0, 512, 256, GL_RED_INTEGER, GL_UNSIGNED_SHORT, last_.sprites.data());
    for (GLenum side : {GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER}) sss_glTextureParameteri(sprites_, side, GL_NEAREST);
    sss_glCreateFramebuffers(1, &framebuffer_);
    return true;
}

void Vdp2Gl45::upload(const Vdp2Capture& c, bool with_sprites) {
    bool& changed = changed_;
    const size_t kPage = 0x1000;
    for (size_t a = 0; a < c.memory.size();) {  // the pages that changed, neighbours together
        size_t end = a;
        while (end < c.memory.size() && std::memcmp(&c.memory[end], &last_.memory[end], kPage)) end += kPage;
        if (end == a) { a += kPage; continue; }
        sss_glNamedBufferSubData(memory_, (GLintptr)a, (GLsizeiptr)(end - a), &c.memory[a]);
        // The sky's map does not read the rotation table, which changes with the camera, nor the sprites' colours
        const size_t kTable = 0x3FE00, kTableEnd = 0x40000, kColours = 0x80000, own = kColours + (size_t)c.setup.layer[0].colour_base * 2;
        auto differs = [&](size_t from, size_t to) {
            from = std::max(from, a), to = std::min(to, end);
            return from < to && std::memcmp(&c.memory[from], &last_.memory[from], to - from);
        };
        sky_changed_ |= differs(0, kTable) || differs(kTableEnd, kColours) || differs(own, own + 0x200);
        std::memcpy(&last_.memory[a], &c.memory[a], end - a);
        a = end;
        changed = true;
    }
    if (std::memcmp(&c.setup, &last_.setup, sizeof c.setup)) {
        Vdp2Layer a = c.setup.layer[0], b = last_.setup.layer[0];
        for (Vdp2Layer* l : {&a, &b}) l->ratio = l->blend = l->offset = l->prio = 0;
        sky_changed_ |= std::memcmp(&a, &b, sizeof a) != 0;
        sss_glNamedBufferSubData(setup_, 0, sizeof c.setup, &c.setup);
        last_.setup = c.setup;
        changed = true;
    }
    if (with_sprites && std::memcmp(c.sprites.data(), last_.sprites.data(), c.sprites.size() * 2)) {
        sss_glTextureSubImage2D(sprites_, 0, 0, 0, 512, 256, GL_RED_INTEGER, GL_UNSIGNED_SHORT, c.sprites.data());
        last_.sprites = c.sprites;
        changed = true;
    }
}

unsigned Vdp2Gl45::sky() {
    const Vdp2Layer& s = last_.setup.layer[0];
    if (!s.on) return 0;
    if (!sky_changed_ && sky_) return sky_;
    sky_changed_ = false;
    bool twice = s.plane_w == 1 && s.plane_h == 1;      // four planes a side, as a rule the same two by two
    for (int i = 0; i < 16; ++i) twice &= s.plane[i] == s.plane[(i >> 2 & 1) * 4 + (i & 1)];
    const int size = twice ? 1024 : 4096;
    if (size != sky_size_) {
        if (sky_) glDeleteTextures(1, &sky_);
        sss_glCreateTextures(GL_TEXTURE_2D, 1, &sky_);
        sss_glTextureStorage2D(sky_, 1, GL_RGBA8, size, size);
        for (GLenum side : {GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T}) sss_glTextureParameteri(sky_, side, GL_REPEAT);
        for (GLenum side : {GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER}) sss_glTextureParameteri(sky_, side, GL_LINEAR);
        if (!sky_framebuffer_) sss_glCreateFramebuffers(1, &sky_framebuffer_);
        sss_glNamedFramebufferTexture(sky_framebuffer_, GL_COLOR_ATTACHMENT0, sky_, 0);
        sky_size_ = size;
    }
    sss_glBindFramebuffer(GL_FRAMEBUFFER, sky_framebuffer_);
    glViewport(0, 0, size, size);
    glDisable(GL_BLEND);
    glDisable(GL_DEPTH_TEST);
    sss_glUseProgram(sky_program_);
    sss_glBindBufferBase(GL_SHADER_STORAGE_BUFFER, 0, memory_);
    sss_glBindBufferBase(GL_SHADER_STORAGE_BUFFER, 1, setup_);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    sss_glBindFramebuffer(GL_FRAMEBUFFER, 0);
    return sky_;
}

unsigned Vdp2Gl45::draw(const Vdp2Capture& c) {
    upload(c, true);
    if (w_ != c.setup.width || h_ != c.setup.height) {
        if (target_) glDeleteTextures(1, &target_);
        w_ = c.setup.width, h_ = c.setup.height;
        sss_glCreateTextures(GL_TEXTURE_2D, 1, &target_);
        sss_glTextureStorage2D(target_, 1, GL_RGBA8, w_, h_);
        for (GLenum side : {GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T}) sss_glTextureParameteri(target_, side, GL_CLAMP_TO_EDGE);
        for (GLenum side : {GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER}) sss_glTextureParameteri(target_, side, GL_LINEAR);
        sss_glNamedFramebufferTexture(framebuffer_, GL_COLOR_ATTACHMENT0, target_, 0);
        changed_ = true;
    }
    if (!changed_) return target_;              // the game draws a picture every other field or so
    changed_ = false;
    ++drawn_;
    sss_glBindFramebuffer(GL_FRAMEBUFFER, framebuffer_);
    glViewport(0, 0, w_, h_);
    glDisable(GL_BLEND);
    sss_glUseProgram(program_);
    sss_glBindBufferBase(GL_SHADER_STORAGE_BUFFER, 0, memory_);
    sss_glBindBufferBase(GL_SHADER_STORAGE_BUFFER, 1, setup_);
    sss_glBindTextureUnit(0, sprites_);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    sss_glBindFramebuffer(GL_FRAMEBUFFER, 0);
    return target_;
}
