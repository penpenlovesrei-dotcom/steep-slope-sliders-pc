// Steep Slope Sliders PC: scene_gl45.h.
//
// Each quad is a grid of 4 x 4 pieces of the bilinear surface through its corners, so that its texture does not break
// along a diagonal; one that is a parallelogram, or nearly, does with one piece. The ground and the objects use a depth buffer; a rider's own quads are drawn far to near, as the
// game sorts them, since its parts go into each other. Textures are read straight from VDP1's memory, and colours
// through VDP2's, so that nothing has to be told when the game changes one.
#include "scene_gl45.h"
#include "gl45.h"
#include "saturn.h"
#include "vdp2_gl45.h"
#include <SDL3/SDL_video.h>
#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <string>
#include <tuple>

namespace {

enum : uint32_t { kGround = 0, kOver = 1, kAbove = 2 };     // Quad::kind: in the view's space, dots of the screen, or a shadow's square
const int kShadowSide = 128;
enum : uint32_t { kFrontOnly = 0x10000, kBackOnly = 0x20000 };     // Quad::mode, above CMDPMOD: the pieces to show
const float kNear = 176.0f / 512.0f;            // where the game's own 3D library holds the corners
const float kInside = -2;                       // Quad::fog of what is cut at the sides of the 4:3 screen
const int kSide = 4;                            // pieces along a side

const char* const kGlobals = R"(
layout(std430, binding = 2) readonly buffer Globals {
    float scale_x, scale_y, near_z, wide;
    float sky_x, sky_y, sky_cos, sky_sin;
    int smooth_textures, width_px, height_px, spare_px;
    float to_world[12], caster[8];
};
)";

// FLAT is for the comparison with the game's picture: textures are stretched over the screen as VDP1 does, and a quad
// that goes behind the camera, which the game cuts in its own way, is plain magenta. One point is read for each dot.
const char* const kSceneVertex = R"(
struct Quad { float p[12], u[4], v[4]; uint texture, size, colour, mode, kind; float fog, nearer, bend[12]; uint normal[4]; };
layout(std430, binding = 4) readonly buffer Quads { Quad quads[]; };
layout(location = 0) out vec2 uv;
layout(location = 1) flat out uvec4 what;       // texture, size, colour, mode
layout(location = 2) flat out float fog;
layout(location = 3) out vec3 normal;           // snow relief: the ground's, and its place in the world
layout(location = 4) out vec3 place;
layout(location = 5) flat out uint relief;
layout(location = 0) uniform float closer;      // units nearer than it is, for depth only
float brought(float z) { return closer > 0.0 ? 1.0 / (1.0 - min(closer / max(z, near_z), 0.5)) : 1.0; }
bool whole(int q) {                             // the game keeps corners within 512 dots of the centre, and before the camera
    for (int i = 0; i < 4; ++i) {
        float z = quads[q].p[i * 3 + 2];
        if (z < near_z || max(abs(quads[q].p[i * 3] * scale_x * 176.0), abs(quads[q].p[i * 3 + 1] * scale_y * 112.0)) > 512.0 * z) return false;
    }
    return true;
}
const vec2 kCorner[6] = vec2[6](vec2(0, 0), vec2(1, 0), vec2(1, 1), vec2(0, 0), vec2(1, 1), vec2(0, 1));
void main() {
    int q = gl_VertexID / (SIDE * SIDE * 6), k = gl_VertexID % (SIDE * SIDE * 6), piece = k / 6;
    vec2 at = (vec2(piece % SIDE, piece / SIDE) + kCorner[k % 6]) / float(SIDE);
    vec4 w = vec4((1.0 - at.x) * (1.0 - at.y), at.x * (1.0 - at.y), at.x * at.y, (1.0 - at.x) * at.y);
    vec3 p = vec3(0.0);
    uv = vec2(0.0);
    for (int i = 0; i < 4; ++i) {
        p += w[i] * vec3(quads[q].p[i * 3], quads[q].p[i * 3 + 1], quads[q].p[i * 3 + 2]);
        uv += w[i] * vec2(quads[q].u[i], quads[q].v[i]);
    }
    if (SIDE > 1) {                             // curved sides, and what is between them follows (a Coons patch)
        vec2 c = 4.0 * at * (1.0 - at);
        vec4 b = vec4(c.x * (1.0 - at.y), c.y * at.x, c.x * at.y, c.y * (1.0 - at.x));
        for (int i = 0; i < 4; ++i) p += b[i] * vec3(quads[q].bend[i * 3], quads[q].bend[i * 3 + 1], quads[q].bend[i * 3 + 2]);
    }
    what = uvec4(quads[q].texture, quads[q].size, quads[q].colour, quads[q].mode);
    fog = quads[q].fog;
    relief = quads[q].normal[0] & quads[q].normal[1] & quads[q].normal[2] & quads[q].normal[3] & 0x40000000u;
    normal = place = vec3(0.0);
    if (relief != 0u)
        for (int i = 0; i < 4; ++i) {
            int n = int(quads[q].normal[i]);
            normal += w[i] * vec3(n << 22 >> 22, n << 12 >> 22, n << 2 >> 22) / 511.0;
        }
    if (relief != 0u || caster[3] + caster[7] > 0.0)
        for (int r = 0; r < 3; ++r) place[r] = dot(vec4(to_world[r * 4], to_world[r * 4 + 1], to_world[r * 4 + 2], to_world[r * 4 + 3]), vec4(p, 1.0));
    if (quads[q].kind == 2u) gl_Position = vec4(p.xy, 0.5, 1.0);
    else if (quads[q].kind == 1u) gl_Position = vec4((p.x / 176.0 - 1.0) * wide, 1.0 - p.y / 112.0, 0.5, 1.0);
    else if (FLAT && whole(q)) {
        vec3 s = vec3(0.0);
        for (int i = 0; i < 4; ++i) {
            float z = quads[q].p[i * 3 + 2];
            s += w[i] * vec3(quads[q].p[i * 3] * scale_x, -quads[q].p[i * 3 + 1] * scale_y, near_z * quads[q].nearer * brought(z)) / z;
        }
        gl_Position = vec4(s, 1.0);
    } else {
        gl_Position = vec4(p.x * scale_x, -p.y * scale_y, near_z * quads[q].nearer * brought(p.z), p.z);  // depth: near / z, 1 to 0
        if (FLAT) fog = -99.0;
    }
})";

const char* const kSceneFragment = R"(
layout(std430, binding = 3) readonly buffer Vdp1 { uint vdp1[]; };
layout(location = 0) in vec2 uv;
layout(location = 1) flat in uvec4 what;
layout(location = 2) flat in float fog;
layout(location = 3) in vec3 normal;
layout(location = 4) in vec3 place;
layout(location = 5) flat in uint relief;
layout(binding = 1) uniform sampler2D grain;
layout(binding = 2) uniform sampler2D above;    // the riders seen from above
layout(location = 1) uniform float shaded;      // 1: what is drawn gets their shadows
layout(location = 0) out vec4 result;

// The slopes of the grain along the ground, a tile of it being `size` units: seen along the axes the ground faces most
vec3 slopes(vec3 w, vec3 dx, vec3 dy, float size) {
    vec3 at = place / size, s = vec3(0.0);
    dx /= size, dy /= size;
    if (w.y > 0.02) s.xz += w.y * textureGrad(grain, at.xz, dx.xz, dy.xz).rg;
    if (w.x > 0.02) s.yz += w.x * textureGrad(grain, at.yz, dx.yz, dy.yz).rg;
    if (w.z > 0.02) s.xy += w.z * textureGrad(grain, at.xy, dx.xy, dy.xy).rg;
    return s;
}

// Snow relief: a light from the side, on the ground's own shape and on a grain. Not on rock and wood, which are dark.
vec3 lit(vec3 c, vec3 dx, vec3 dy) {
    const vec3 kSun = normalize(vec3(-0.75, -0.55, 0.35));
    vec3 n = normalize(normal), w = n * n * n * n;
    w /= w.x + w.y + w.z;
    vec3 s = 0.40 * slopes(w, dx, dy, 32.0) + 0.30 * slopes(w, dx, dy, 256.0);
    float slope = dot(n, kSun) - 0.55, rough = dot(normalize(n - s + n * dot(n, s)), kSun) - dot(n, kSun);
    float snow = smoothstep(0.40, 0.70, min(c.r, min(c.g, c.b))), far = 1.0 - clamp(fog / 31.0, 0.0, 1.0);
    // Towards the light, it only gets a part of the way to white, which leaves room for the grain
    vec3 seen = slope < 0.0 ? c * (1.0 + slope * vec3(0.62, 0.54, 0.40)) : c + (vec3(0.97, 0.96, 0.95) - c) * min(slope * 1.2, 0.6);
    seen *= 1.0 + rough * vec3(0.55, 0.50, 0.40);
    return clamp(mix(c, seen, far * snow), 0.0, 1.0);
}

uint tb(uint a) { a &= 0x7FFFFu; return vdp1[a >> 2] >> ((a & 3u) * 8u) & 255u; }
uint tw(uint a) { return tb(a) << 8 | tb(a + 1u); }

// The word VDP1 would write for a texel; 0: nothing
uint texel(ivec2 at, ivec2 size) {
    uint i = uint(at.y * size.x + at.x), raw, mode = what.w >> 3 & 7u, word;
    bool ends = (what.w & 0x80u) == 0u, end;
    if (mode < 2u) {
        raw = tb(what.x + i / 2u);
        raw = (i & 1u) != 0u ? raw & 15u : raw >> 4;
        end = raw == 15u;
        word = mode == 0u ? (what.z & 0xFFF0u) | raw : tw(what.z * 8u + raw * 2u);
    } else if (mode < 5u) {
        raw = tb(what.x + i);
        end = raw == 255u;
        uint mask = mode == 2u ? 0x3Fu : mode == 3u ? 0x7Fu : 0xFFu;
        word = (what.z & ~mask) | (raw & mask);
    } else {
        raw = tw(what.x + i * 2u);
        end = raw == 0x7FFFu;
        word = raw;
    }
    return (raw == 0u && (what.w & 0x40u) == 0u) || (ends && end) ? 0u : word;
}

vec3 faded(vec3 c) {                            // VDP2's colour offset, which the game fades to black with
    if (offset == 0) return c;
    int o = (offset - 1) * 3;
    return clamp(c + vec3(offsets[o], offsets[o + 1], offsets[o + 2]), 0.0, 255.0);
}

// Its colour, as VDP2 shows a sprite dot (sprite_dot in vdp2_gl45.cpp), multiplied by alpha
vec4 shown(uint v) {
    if (v == 0u) return vec4(0.0);
    vec3 c;
    int p, r;
    bool msb = true;
    if (mixed != 0 && (v & 0x8000u) != 0u) {
        c = vec3(rgb555(v));
        p = prio[0];
        r = ratio[0];
    } else {
        uint dots = uint(kDots[type]), dc = v & dots;
        if (dc == 0u) return vec4(0.0);
        if (dc == dots - 1u) return vec4(0.0, 0.0, 0.0, 0.5);     // a shadow
        ivec4 t = kPrio[type];
        p = prio[v >> t.x & uint(t.y)];
        r = ratio[v >> t.z & uint(t.w)];
        uint k = colour(dc + uint(colour_base));
        c = vec3(rgb555(k));
        msb = (k & 0x8000u) != 0u;
    }
    if (blend != 0 && (blend_mode == 0 ? p <= blend_prio : blend_mode == 1 ? p == blend_prio : blend_mode == 2 ? p >= blend_prio : msb)
        && (line_colour_under >> 5 & 1) != 0) {
        vec3 under = vec3(rgb555(colour(vw(uint(line_colour)) & 0x7FFu)));
        float k = fog >= 0.0 ? fog : float(r);
        c = add != 0 ? min(c + under, vec3(255.0)) : (c * (31.0 - k) + under * (k + 1.0)) / 32.0;
    }
    if (relief == 0u) c = faded(c);             // the ground with relief is lit first
    return vec4(c / 255.0, 1.0);
}

// How much of the light the riders leave: their shapes, dropped straight down, softer the farther they fall
float light_left(vec3 dx, vec3 dy) {
    const vec2 kDisc[8] = vec2[8](vec2(-0.33, -0.94), vec2(0.42, -0.42), vec2(0.94, -0.33), vec2(-0.42, 0.42), vec2(-0.94, 0.33), vec2(0.33, 0.94), vec2(-0.35, -0.25), vec2(0.35, 0.25));
    float left = 1.0;
    vec3 n = cross(dx, dy);
    float flat_ = smoothstep(0.10, 0.35, abs(n.y) / max(length(n), 1e-9));      // trees and walls stand along the fall
    for (int i = 0; i < 2; ++i) {
        float side = caster[i * 4 + 3];
        if (side <= 0.0) continue;
        vec3 d = place - vec3(to_world[3], to_world[7], to_world[11]) - vec3(caster[i * 4], caster[i * 4 + 1], caster[i * 4 + 2]);     // both from the eye
        if (max(abs(d.x), abs(d.z)) >= side || d.y < -1.2 * side) continue;
        float fall = max(d.y, 0.0), soft = min(0.7 + 0.04 * fall, 3.0), texel = 2.0 * side / 128.0, sum = 0.0;
        for (int k = 0; k < 8; ++k) {
            vec2 at = clamp((d.xz + kDisc[k] * soft) / side * 0.5 + 0.5, 0.01, 0.99);
            sum += textureLod(above, vec2((at.x + float(i)) * 0.5, at.y), max(log2(soft / texel), 0.0)).a;
        }
        left = min(left, 1.0 - flat_ * mix(0.55, 0.38, clamp(fall / 80.0, 0.0, 1.0)) * sum / 8.0);      // two riders in one place do not make it darker
    }
    return left;
}

void main() {
    if ((what.w & (gl_FrontFacing ? 0x20000u : 0x10000u)) != 0u) discard;
    if (fog < -50.0) { result = vec4(1.0, 0.0, 1.0, 1.0); return; }
    if (fog == -2.0 && abs(gl_FragCoord.x - 0.5 * float(width_px)) > 0.5 * wide * float(width_px)) discard;
    ivec2 size = ivec2(what.y & 0xFFFFu, what.y >> 16);
    vec4 sum = vec4(0.0);
    if (size.x == 0) {
        sum = shown(what.z);
    } else {
        vec2 dx = dFdx(uv) * vec2(size), dy = dFdy(uv) * vec2(size), at = clamp(uv, 0.0, 1.0) * vec2(size);
        ivec2 last = size - 1;
        if (FLAT) {
            sum = shown(texel(clamp(ivec2(floor(at)), ivec2(0), last), size));
        } else if (smooth_textures != 0 && max(dot(dx, dx), dot(dy, dy)) < 1.0) {
            vec2 low = floor(at - 0.5), f = at - 0.5 - low;
            for (int i = 0; i < 4; ++i) {
                ivec2 o = ivec2(i & 1, i >> 1);
                vec2 w = mix(1.0 - f, f, vec2(o));
                sum += w.x * w.y * shown(texel(clamp(ivec2(low) + o, ivec2(0), last), size));
            }
        } else {                                // four points of the pixel, each its nearest texel
            const vec2 kAt[4] = vec2[4](vec2(-0.125, -0.375), vec2(0.375, -0.125), vec2(-0.375, 0.125), vec2(0.125, 0.375));
            for (int i = 0; i < 4; ++i)
                sum += 0.25 * shown(texel(clamp(ivec2(floor(at + dx * kAt[i].x + dy * kAt[i].y)), ivec2(0), last), size));
        }
    }
    if (FLAT && (what.w & 0x100u) != 0u && size.x != 0) {
        if (sum.a < 0.02 || (int(gl_FragCoord.x) + int(gl_FragCoord.y) & 1) == 0) discard;
        result = sum;
        return;
    }
    vec3 dx = dFdx(place), dy = dFdy(place);
    if (sum.a < 0.02) discard;
    if (relief != 0u) sum.rgb = faded(lit(sum.rgb / sum.a, dx, dy) * 255.0) / 255.0 * sum.a;
    if (shaded > 0.0) sum.rgb *= light_left(dx, dy);
    result = vec4(sum.rgb / sum.a, sum.a * ((what.w & 0x100u) != 0u ? 0.5 : 1.0));  // every other dot becomes half of it
})";

const char* const kSkyVertex = R"(#version 450 core
layout(location = 0) out vec2 ndc;
void main() {
    ndc = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 4.0 - 1.0;
    gl_Position = vec4(ndc, 0.0, 1.0);          // as far as can be
})";

const char* const kSkyFragment = R"(
layout(binding = 0) uniform sampler2D map;
layout(location = 0) in vec2 ndc;
layout(location = 0) out vec4 result;
void main() {
    vec2 p = vec2(ndc.x / wide * 176.0, -ndc.y * 112.0) - (FLAT ? 0.5 : 0.0);
    vec2 at = vec2(sky_cos * p.x - sky_sin * p.y + sky_x, sky_sin * p.x + sky_cos * p.y + sky_y);
    if (smooth_textures == 0) at = floor(at) + 0.5;
    vec3 c = texture(map, at / vec2(textureSize(map, 0))).rgb * 255.0;
    if (layer[0].blend != 0 && (line_colour_under >> 4 & 1) != 0) {
        vec3 under = vec3(rgb555(colour(vw(uint(line_colour)) & 0x7FFu)));
        float r = float(second_ratio != 0 ? line_colour_ratio : layer[0].ratio);
        c = add != 0 ? min(c + under, vec3(255.0)) : (c * (31.0 - r) + under * (r + 1.0)) / 32.0;
    }
    if (layer[0].offset != 0) {
        int o = (layer[0].offset - 1) * 3;
        c = clamp(c + vec3(offsets[o], offsets[o + 1], offsets[o + 2]), 0.0, 255.0);
    }
    result = vec4(c / 255.0, 1.0);
})";

struct V3 { float x, y, z; };
V3 at(const Matrix34& m, const float* p) {
    return {m.m[0][0] * p[0] + m.m[0][1] * p[1] + m.m[0][2] * p[2] + m.m[0][3], m.m[1][0] * p[0] + m.m[1][1] * p[1] + m.m[1][2] * p[2] + m.m[1][3],
            m.m[2][0] * p[0] + m.m[2][1] * p[1] + m.m[2][2] * p[2] + m.m[2][3]};
}
Matrix34 product(const Matrix34& a, const Matrix34& b) {
    Matrix34 o;
    for (int r = 0; r < 3; ++r)
        for (int c = 0; c < 4; ++c)
            o.m[r][c] = a.m[r][0] * b.m[0][c] + a.m[r][1] * b.m[1][c] + a.m[r][2] * b.m[2][c] + (c == 3 ? a.m[r][3] : 0);
    return o;
}
float lerp(float a, float b, float t) { return a + (b - a) * t; }

// A model's place between two: each axis turns towards its later self and keeps its length. False: too far apart.
bool between(const Matrix34& a, const Matrix34& b, float t, float reach, Matrix34& o) {
    float gap = 0;
    for (int r = 0; r < 3; ++r) gap += (b.m[r][3] - a.m[r][3]) * (b.m[r][3] - a.m[r][3]);
    if (gap > reach * reach) return false;
    for (int c = 0; c < 3; ++c) {
        float la = 0, lb = 0, dot = 0, n = 0;
        for (int r = 0; r < 3; ++r) la += a.m[r][c] * a.m[r][c], lb += b.m[r][c] * b.m[r][c], dot += a.m[r][c] * b.m[r][c];
        la = std::sqrt(la), lb = std::sqrt(lb);
        if (dot < 0.3f * la * lb) return false;
        for (int r = 0; r < 3; ++r) o.m[r][c] = lerp(a.m[r][c], b.m[r][c], t), n += o.m[r][c] * o.m[r][c];
        const float k = n > 0 ? lerp(la, lb, t) / std::sqrt(n) : 0;
        for (int r = 0; r < 3; ++r) o.m[r][c] *= k;
    }
    for (int r = 0; r < 3; ++r) o.m[r][3] = lerp(a.m[r][3], b.m[r][3], t);
    return true;
}

// The camera has jumped to another place from an image to the next. Seen in play: 21 units at most, 37 at least when it jumps.
bool cut(const SceneImage& a, const SceneImage& b) {
    float gap = 0;
    for (int r = 0; r < 3; ++r) gap += (b.eye[r] - a.eye[r]) * (b.eye[r] - a.eye[r]);
    if (gap > 80.0f * 80.0f || (gap > 30.0f * 30.0f && gap > 6.25f * a.way * a.way)) return true;
    for (int i = 0; i < 3; ++i) {
        float dot = 0;
        for (int c = 0; c < 3; ++c) dot += a.view.m[i][c] * b.view.m[i][c];
        if (dot < 0.9f) return true;            // some 25 degrees in one image
    }
    return false;
}

// The camera's: the eye moves from a to b, and the axes, still square to each other, turn from c to d.
void between_views(const SceneImage& a, const SceneImage& b, float t, const SceneImage& c, const SceneImage& d, float turn, Matrix34& o) {
    float eye[3], axis[3][3];
    for (int r = 0; r < 3; ++r) eye[r] = lerp(a.eye[r], b.eye[r], t);
    for (int i = 0; i < 3; ++i)
        for (int k = 0; k < 3; ++k) axis[i][k] = lerp(c.view.m[i][k], d.view.m[i][k], turn);
    auto unit = [](float* v) { const float n = 1 / std::sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]); for (int c = 0; c < 3; ++c) v[c] *= n; };
    auto cross = [](const float* p, const float* q, float* r) { r[0] = p[1] * q[2] - p[2] * q[1], r[1] = p[2] * q[0] - p[0] * q[2], r[2] = p[0] * q[1] - p[1] * q[0]; };
    unit(axis[2]);
    cross(axis[1], axis[2], axis[0]);
    unit(axis[0]);
    cross(axis[2], axis[0], axis[1]);
    for (int r = 0; r < 3; ++r) {
        for (int c = 0; c < 3; ++c) o.m[r][c] = axis[r][c];
        o.m[r][3] = -(axis[r][0] * eye[0] + axis[r][1] * eye[1] + axis[r][2] * eye[2]);
    }
}

unsigned buffer(size_t size, const void* data) {
    unsigned b = 0;
    sss_glCreateBuffers(1, &b);
    sss_glNamedBufferStorage(b, (GLsizeiptr)size, data, GL_DYNAMIC_STORAGE_BIT);
    return b;
}

// The snow's grain, a tile that repeats: slopes in red and green, 4 being the most, from noise at five sizes
unsigned grain() {
    const int n = 256;
    std::vector<float> high((size_t)n * n);
    auto hash = [](uint32_t x, uint32_t y, uint32_t seed) {
        uint32_t h = x * 0x9E3779B1u ^ y * 0x85EBCA77u ^ seed * 0xC2B2AE3Du;
        h = (h ^ h >> 15) * 0x2C1B3C6Du, h = (h ^ h >> 12) * 0x297A2D39u, h ^= h >> 15;
        return (float)(h & 0xFFFF) / 65535.0f;
    };
    for (uint32_t cells = 8, seed = 1; cells <= 128; cells *= 2, ++seed)
        for (int y = 0; y < n; ++y)
            for (int x = 0; x < n; ++x) {
                const float fx = (float)(x * (int)cells) / n, fy = (float)(y * (int)cells) / n;
                const uint32_t ix = (uint32_t)fx, iy = (uint32_t)fy, jx = (ix + 1) % cells, jy = (iy + 1) % cells;
                auto smooth = [](float t) { return t * t * t * (t * (t * 6 - 15) + 10); };
                const float u = smooth(fx - (float)ix), v = smooth(fy - (float)iy);
                high[(size_t)y * n + x] += 8 / (float)cells * lerp(lerp(hash(ix, iy, seed), hash(jx, iy, seed), u), lerp(hash(ix, jy, seed), hash(jx, jy, seed), u), v);
            }
    std::vector<float> slope((size_t)n * n * 2);
    double sum = 0;
    for (int y = 0; y < n; ++y)
        for (int x = 0; x < n; ++x) {
            auto h = [&](int a, int b) { return high[(size_t)((b + n) % n) * n + (a + n) % n]; };
            float* s = &slope[((size_t)y * n + x) * 2];
            s[0] = h(x + 1, y) - h(x - 1, y), s[1] = h(x, y + 1) - h(x, y - 1);
            sum += s[0] * s[0] + s[1] * s[1];
        }
    const float k = 127 / 4.0f / (float)std::sqrt(sum / (n * n * 2));       // 1: as steep as they are on the whole
    std::vector<int8_t> texels((size_t)n * n * 2);
    for (size_t i = 0; i < texels.size(); ++i) texels[i] = (int8_t)std::clamp(std::lround(slope[i] * k), -127L, 127L);
    unsigned t = 0;
    sss_glCreateTextures(GL_TEXTURE_2D, 1, &t);
    sss_glTextureStorage2D(t, 9, GL_RG8_SNORM, n, n);
    sss_glTextureSubImage2D(t, 0, 0, 0, n, n, GL_RG, GL_BYTE, texels.data());
    sss_glGenerateTextureMipmap(t);
    sss_glTextureParameteri(t, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
    sss_glTextureParameteri(t, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    if (SDL_GL_ExtensionSupported("GL_EXT_texture_filter_anisotropic")) sss_glTextureParameteri(t, 0x84FE, 4);  // GL_TEXTURE_MAX_ANISOTROPY
    return t;
}

}  // namespace

SceneError scene_error(const SceneImage& before, const SceneImage& middle, const SceneImage& after) {
    SceneError e;
    Matrix34 camera;
    const float part = 0.5f;                    // the game makes one step an image, however long that image lasts
    if (cut(before, middle) || cut(middle, after) || before.half || middle.half || after.half) return e;
    between_views(before, after, part, before, after, part, camera);
    auto find = [](const SceneImage& in, const SceneModel& m) -> const SceneModel* {
        for (const SceneModel& o : in.models)
            if (o.key == m.key && o.kind == m.kind && o.actor == m.actor && o.occurrence == m.occurrence) return &o;
        return nullptr;
    };
    for (const SceneModel& m : before.models) {
        const SceneModel *real = find(middle, m), *later = find(after, m);
        if (!real || !later || (!middle.menu && m.kind != SceneKind::Terrain && m.kind != SceneKind::Rider)) continue;
        Matrix34 world;
        if (!between(m.to_world, later->to_world, part, 160, world)) world = m.to_world;
        const Matrix34 guess = product(camera, world), truth = product(middle.view, real->to_world);
        float sum = 0;
        int n = 0;
        for (uint32_t i = 0; i < real->count; ++i)
            for (const auto& p : middle.quads[real->first + i].p) {
                const V3 a = at(guess, p), b = at(truth, p);
                if (b.z < 8 || a.z < 8 || std::fabs(b.x) > b.z || std::fabs(b.y) > b.z * 0.64f) continue;
                sum += std::hypot(a.x / a.z - b.x / b.z, a.y / a.z - b.y / b.z) * 176;
                ++n;
            }
        if (n) (middle.menu ? e.menu : m.kind == SceneKind::Terrain ? e.terrain : e.riders).push_back(sum / (float)n);
    }
    return e;
}

bool SceneGl45::open() {
    flat_ = std::getenv("SSS_SCENE_FLAT") != nullptr;
    const std::string head = std::string("#version 450 core\n") + kGlobals + "const bool FLAT = " + (flat_ ? "true" : "false") + ";\n";
    const std::string fragment = head + kVdp2Glsl + kSceneFragment;
    program_ = gl45_program((head + "const int SIDE = 4;\n" + kSceneVertex).c_str(), fragment.c_str());
    plain_program_ = gl45_program((head + "const int SIDE = 1;\n" + kSceneVertex).c_str(), fragment.c_str());
    sky_program_ = gl45_program(kSkyVertex, (head + kVdp2Glsl + kSkyFragment).c_str());
    if (!program_ || !plain_program_ || !sky_program_) return false;
    last_vdp1_.assign(sizeof g_vdp1_vram, 0);
    vdp1_ = buffer(last_vdp1_.size(), last_vdp1_.data());
    globals_ = buffer(sizeof(Globals), nullptr);
    relief_ = grain();
    sss_glCreateTextures(GL_TEXTURE_2D, 1, &shadow_map_);
    sss_glTextureStorage2D(shadow_map_, 5, GL_RGBA8, kShadowSide * 2, kShadowSide);
    for (GLenum side : {GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T}) sss_glTextureParameteri(shadow_map_, side, GL_CLAMP_TO_EDGE);
    sss_glTextureParameteri(shadow_map_, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);
    sss_glTextureParameteri(shadow_map_, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    sss_glCreateFramebuffers(1, &framebuffer_);
    sss_glCreateFramebuffers(1, &resolve_);
    sss_glCreateFramebuffers(1, &shadow_framebuffer_);
    sss_glNamedFramebufferTexture(shadow_framebuffer_, GL_COLOR_ATTACHMENT0, shadow_map_, 0);
    return true;
}

void SceneGl45::target(int w, int h, int samples) {
    if (w == w_ && h == h_ && samples == samples_) return;
    for (unsigned* t : {&colour_, &depth_, &resolved_})
        if (*t) glDeleteTextures(1, t);
    w_ = w, h_ = h, samples_ = samples;
    sss_glCreateTextures(GL_TEXTURE_2D_MULTISAMPLE, 1, &colour_);
    sss_glTextureStorage2DMultisample(colour_, samples, GL_RGBA8, w, h, GL_TRUE);
    sss_glCreateTextures(GL_TEXTURE_2D_MULTISAMPLE, 1, &depth_);
    sss_glTextureStorage2DMultisample(depth_, samples, GL_DEPTH32F_STENCIL8, w, h, GL_TRUE);
    sss_glNamedFramebufferTexture(framebuffer_, GL_COLOR_ATTACHMENT0, colour_, 0);
    sss_glNamedFramebufferTexture(framebuffer_, GL_DEPTH_STENCIL_ATTACHMENT, depth_, 0);
    sss_glCreateTextures(GL_TEXTURE_2D, 1, &resolved_);
    sss_glTextureStorage2D(resolved_, 1, GL_RGBA8, w, h);
    for (GLenum side : {GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T}) sss_glTextureParameteri(resolved_, side, GL_CLAMP_TO_EDGE);
    for (GLenum side : {GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER}) sss_glTextureParameteri(resolved_, side, GL_LINEAR);
    sss_glNamedFramebufferTexture(resolve_, GL_COLOR_ATTACHMENT0, resolved_, 0);
    const GLenum state = sss_glCheckNamedFramebufferStatus(framebuffer_, GL_FRAMEBUFFER);
    if (state != GL_FRAMEBUFFER_COMPLETE) sat_note("OpenGL: the scene's framebuffer is not complete (%04X)", state);
}

// VDP1 always lights the dots of a side: a rope or a pole seen from afar stays a dot wide. `focal`: dots at a depth of 1.
static bool thicken(V3 (&v)[4], float focal) {
    for (const V3& c : v) if (c.z < kNear) return false;
    auto x = [&](int k) { return v[k].x / v[k].z * focal; };
    auto y = [&](int k) { return v[k].y / v[k].z * focal; };
    for (int s = 0; s < 2; ++s) {               // the sides 0-1 and 3-2 as the short ones, then 0-3 and 1-2
        const int a = 0, b = s ? 3 : 1, c = 2, d = s ? 1 : 3;
        const float lx = x(d) + x(c) - x(a) - x(b), ly = y(d) + y(c) - y(a) - y(b), length = std::hypot(lx, ly);
        if (length < 4) continue;               // twice the way along it
        const float nx = -ly / length, ny = lx / length;
        const float one = (x(b) - x(a)) * nx + (y(b) - y(a)) * ny, two = (x(c) - x(d)) * nx + (y(c) - y(d)) * ny;
        if (std::fabs(one) >= 1 || std::fabs(two) >= 1) continue;
        const float sign = one + two < 0 ? -1.0f : 1.0f;
        for (const auto [from, to, width] : {std::tuple<int, int, float>{a, b, one}, {d, c, two}}) {
            const float more = (sign - width) / 2 / focal;
            v[from].x -= nx * more * v[from].z, v[from].y -= ny * more * v[from].z;
            v[to].x += nx * more * v[to].z, v[to].y += ny * more * v[to].z;
        }
        return true;
    }
    return false;
}

// A model's quads that face the viewer and are not all beyond one side of the screen, into list_
void SceneGl45::model(const SceneQuad* quads, const SceneQuad* later, float part, size_t count, const Matrix34& to_view, float fog, uint32_t kind,
                      float margin, float half_width, float focal, bool all_thin) {
    const float half_height = half_width * (float)h_ / (float)w_;
    const auto& t = to_view.m;                  // a mirrored rider: the way round of its corners tells the opposite side
    const float side = t[0][0] * (t[1][1] * t[2][2] - t[1][2] * t[2][1]) - t[0][1] * (t[1][0] * t[2][2] - t[1][2] * t[2][0]) +
                       t[0][2] * (t[1][0] * t[2][1] - t[1][1] * t[2][0]) < 0 ? -1.0f : 1.0f;
    int key = 0;
    for (size_t i = 0; i < count; ++i) {
        const SceneQuad& q = quads[i];
        V3 v[4];
        for (int k = 0; k < 4; ++k) {
            float p[3] = {q.p[k][0], q.p[k][1], q.p[k][2]};
            if (later) for (int c = 0; c < 3; ++c) p[c] = lerp(p[c], later[i].p[k][c], part);
            v[k] = at(to_view, p);
        }
        // The game's sort only sees whole numbers; a quad without a rule of its own goes with the one before it
        const float z0 = std::min({v[0].z, v[1].z, v[2].z, v[3].z}), z1 = std::max({v[0].z, v[1].z, v[2].z, v[3].z});
        if (q.sort) key = (int)(q.sort == 1 ? z0 : q.sort == 2 ? z1 : (v[0].z + v[1].z + v[2].z + v[3].z) / 4);
        if (z1 < kNear || (farthest_ && key > farthest_)) continue;
        int left = 0, right = 0, up = 0, down = 0;
        for (const V3& c : v) left += c.x < -half_width * c.z, right += c.x > half_width * c.z, up += c.y < -half_height * c.z, down += c.y > half_height * c.z;
        if (left == 4 || right == 4 || up == 4 || down == 4) continue;
        const V3 e{v[2].x - v[0].x, v[2].y - v[0].y, v[2].z - v[0].z}, f{v[3].x - v[1].x, v[3].y - v[1].y, v[3].z - v[1].z};
        const V3 n{e.y * f.z - e.z * f.y, e.z * f.x - e.x * f.z, e.x * f.y - e.y * f.x};
        const float x = v[0].x + v[1].x + v[2].x + v[3].x, y = v[0].y + v[1].y + v[2].y + v[3].y, z = v[0].z + v[1].z + v[2].z + v[3].z;
        const float facing = side * (n.x * x + n.y * y + n.z * z);
        const bool away = !q.two_sided && facing >= 0;
        // A strip that is thin in itself has no side to speak of: in whole dots the game takes it to face the camera
        const bool strip = n.x * n.x + n.y * n.y + n.z * n.z < 0.0064f * (e.x * e.x + e.y * e.y + e.z * e.z) * (f.x * f.x + f.y * f.y + f.z * f.z);
        const bool thin = (strip || (all_thin && !away)) && thicken(v, focal);
        bool bent = false;
        for (const auto& b : q.bend) for (float c : b) bent |= std::fabs(c) > 1e-3f;
        // Of a curved face seen nearly from its side, a part can turn towards the viewer: the shader sorts its pieces
        const bool edge = bent && facing * facing < 0.25f * (n.x * n.x + n.y * n.y + n.z * n.z) * (x * x + y * y + z * z);
        if (away && !thin && !edge) continue;
        Quad o{};
        for (int k = 0; k < 4; ++k) {
            o.p[k][0] = v[k].x, o.p[k][1] = v[k].y, o.p[k][2] = v[k].z;
            o.u[k] = (k == 1 || k == 2) != (bool)(q.flip & 1) ? 1.0f : 0.0f;
            o.v[k] = (k >= 2) != (bool)(q.flip & 2) ? 1.0f : 0.0f;
        }
        for (int k = 0; k < 4 && bent; ++k)
            for (int r = 0; r < 3; ++r) o.bend[k][r] = t[r][0] * q.bend[k][0] + t[r][1] * q.bend[k][1] + t[r][2] * q.bend[k][2];
        std::copy(q.normal, q.normal + 4, o.normal);
        o.texture = q.texture, o.size = (uint32_t)q.h << 16 | q.w, o.colour = q.colour, o.mode = q.mode;
        if (edge && !q.two_sided && !thin) o.mode |= side < 0 ? kBackOnly : kFrontOnly;
        o.kind = kind, o.fog = fog, o.nearer = 1 + std::min(margin * 0.08f, margin / std::max(z0, 1.0f));
        // How far it is from a parallelogram, against its size and its distance
        const float off = std::fabs(v[0].x - v[1].x + v[2].x - v[3].x) + std::fabs(v[0].y - v[1].y + v[2].y - v[3].y) + std::fabs(v[0].z - v[1].z + v[2].z - v[3].z);
        const float size = std::fabs(v[2].x - v[0].x) + std::fabs(v[2].y - v[0].y) + std::fabs(v[2].z - v[0].z) + std::fabs(v[3].x - v[1].x) + std::fabs(v[3].y - v[1].y) + std::fabs(v[3].z - v[1].z);
        const bool plain = !bent && (off < 0.01f * size || off < 0.002f * std::max(z0, kNear));
        if (plain && split_) { plain_list_.push_back(o); continue; }
        list_.push_back(o);
        keys_.push_back(key);
    }
}

// The quads of each rider that has a shadow, from above, in a square around them; what is higher leans a little away from the
// snow's light. The game's own shadow is a flat octagon, smaller than a board.
void SceneGl45::cast(const SceneImage& image) {
    for (int actor = 0; actor < 2; ++actor) {
        cast_[actor] = {list_.size(), 0};
        bool wanted = false;
        for (const SceneModel& m : image.models) wanted |= m.kind == SceneKind::Shadow && m.actor == actor;
        if (!wanted) continue;
        float base = -1e9f, low[2] = {1e9f, 1e9f}, high[2] = {-1e9f, -1e9f};
        auto each = [&](auto&& what) {
            for (const Caster& c : casters_)
                if (c.model->actor == actor)
                    for (uint32_t i = 0; i < c.model->count; ++i) {
                        const SceneQuad& q = image.quads[c.model->first + i];
                        V3 v[4];
                        for (int k = 0; k < 4; ++k) v[k] = at(c.world, q.p[k]);
                        what(q, v);
                    }
        };
        each([&](const SceneQuad&, const V3 (&v)[4]) { for (const V3& c : v) base = std::max(base, c.y); });     // y grows downwards
        auto leant = [&](const V3& c, float* o) { o[0] = c.x + 0.63f * (base - c.y), o[1] = c.z - 0.29f * (base - c.y); };
        each([&](const SceneQuad&, const V3 (&v)[4]) {
            for (const V3& c : v) {
                float o[2];
                leant(c, o);
                for (int k = 0; k < 2; ++k) low[k] = std::min(low[k], o[k]), high[k] = std::max(high[k], o[k]);
            }
        });
        const float size = std::max(high[0] - low[0], high[1] - low[1]);
        if (!(size > 0 && size < 160)) continue;
        const float half = std::ceil((size / 2 + 4) / 4) * 4, x = (low[0] + high[0]) / 2, z = (low[1] + high[1]) / 2;
        each([&](const SceneQuad& q, const V3 (&v)[4]) {
            Quad o{};
            for (int k = 0; k < 4; ++k) {
                float to[2];
                leant(v[k], to);
                o.p[k][0] = (to[0] - x) / half, o.p[k][1] = (to[1] - z) / half, o.p[k][2] = 1;
                o.u[k] = (k == 1 || k == 2) != (bool)(q.flip & 1) ? 1.0f : 0.0f;
                o.v[k] = (k >= 2) != (bool)(q.flip & 2) ? 1.0f : 0.0f;
            }
            o.texture = q.texture, o.size = (uint32_t)q.h << 16 | q.w, o.colour = q.colour, o.mode = q.mode, o.kind = kAbove, o.fog = -1, o.nearer = 1;
            list_.push_back(o);
        });
        cast_[actor].count = list_.size() - cast_[actor].first;
        cast_at_[actor][0] = x, cast_at_[actor][1] = base, cast_at_[actor][2] = z, cast_at_[actor][3] = half;
    }
}

void SceneGl45::gather(const Blend& blend, const std::vector<SceneFlat>& flats, const SceneOptions& options, float half_width) {
    const SceneImage &a = blend.a, &b = blend.b;
    const float part = blend.part;
    list_.clear();
    keys_.clear();
    plain_list_.clear();
    farthest_ = a.farthest;
    Matrix34 camera = a.view;
    if (part > 0 || blend.turn > 0) between_views(a, b, part, blend.c, blend.d, blend.turn, camera);
    camera_ = camera;
    casters_.clear();
    auto pass = [&](auto wanted, float margin) {       // margin: units nearer than it is, for what lies on the ground
        const size_t first = list_.size();
        for (size_t i = 0; i < a.models.size(); ++i) {
            const SceneModel& m = a.models[i];
            if (!wanted(m)) continue;
            Matrix34 world = m.to_world;
            float fog = m.fog;
            const SceneQuad* later = nullptr;
            if (part > 0) {
                const SceneModel* same = nullptr;
                for (size_t k = 0; k < b.models.size() && !same; ++k) {     // as a rule at the same rank
                    const SceneModel& o = b.models[(i + k) % b.models.size()];
                    if (o.key == m.key && o.kind == m.kind && o.actor == m.actor && o.occurrence == m.occurrence) same = &o;
                }
                if (same && between(m.to_world, same->to_world, part, 80, world)) {
                    if (fog >= 0 && same->fog >= 0) fog = lerp(fog, same->fog, part);
                    if (m.bends && same->count == m.count) later = b.quads.data() + same->first;    // lies on the ground
                } else world = m.to_world;
            }
            if (m.kind == SceneKind::Rider && !m.bends) casters_.push_back({&m, world});
            model(a.quads.data() + m.first, later, part, m.count, product(camera, world), fog, kGround, margin, half_width, a.distance, m.kind == SceneKind::Object || m.sheet);
        }
        return Range{first, list_.size() - first};
    };
    sunk_ = std::max(a.sunk, part > 0 ? b.sunk : 0), shadow_sunk_ = std::max(a.shadow_sunk, part > 0 ? b.shadow_sunk : 0);
    if (part > 0 && part < 1) sunk_ += 3, shadow_sunk_ += 3;    // half way over an edge of the ground, they are deeper than on both sides
    auto world = [&](SceneKind kind, Range& curved, Range& plain) {
        split_ = true;
        curved = pass([&](const SceneModel& m) { return m.kind == kind; }, 0.0f);
        split_ = false;                         // the others keep their order
        plain = {list_.size(), plain_list_.size()};
        list_.insert(list_.end(), plain_list_.begin(), plain_list_.end());
        plain_list_.clear();
        keys_.resize(list_.size());
    };
    world(SceneKind::Terrain, ground_, plain_ground_);
    world(SceneKind::Object, objects_, plain_objects_);
    shadow_ = pass([](const SceneModel& m) { return m.kind == SceneKind::Shadow; }, 0.5f);
    riders_ = pass([](const SceneModel& m) { return m.kind == SceneKind::Rider; }, 0.4f);

    std::vector<size_t> order(riders_.count);   // far to near, and in the game's order where equal
    for (size_t i = 0; i < order.size(); ++i) order[i] = riders_.first + i;
    std::stable_sort(order.begin(), order.end(), [&](size_t x, size_t y) { return keys_[x] > keys_[y]; });
    const auto ghosts = std::stable_partition(order.begin(), order.end(), [&](size_t i) { return !(list_[i].mode & 0x100); });
    ghosts_ = {riders_.first + (size_t)(ghosts - order.begin()), (size_t)(order.end() - ghosts)};
    std::vector<Quad> sorted;
    sorted.reserve(order.size());
    for (size_t i : order) sorted.push_back(list_[i]);
    std::copy(sorted.begin(), sorted.end(), list_.begin() + (ptrdiff_t)riders_.first);
    riders_.count -= ghosts_.count;

    snow_.first = list_.size();
    size_t hint = 0;
    for (const SceneSprite& s : a.sprites) {
        float w[3] = {s.world[0], s.world[1], s.world[2]};
        if (part > 0)
            for (size_t k = 0; k < b.sprites.size(); ++k) {
                const SceneSprite& o = b.sprites[(hint + k) % b.sprites.size()];
                if (o.key != s.key) continue;
                hint = (hint + k + 1) % b.sprites.size();
                float gap = 0;
                for (int c = 0; c < 3; ++c) gap += (o.world[c] - w[c]) * (o.world[c] - w[c]);
                if (gap < 20.0f * 20.0f && o.age >= s.age)        // farther: it has come back on the other side of the camera
                    for (int c = 0; c < 3; ++c) w[c] = lerp(w[c], o.world[c], part);
                break;
            }
        const V3 c = at(camera, w);
        if (c.z < 1 || c.z > 1800) continue;
        const float rx = s.size * s.w / 2, ry = s.size * s.h / 2;
        Quad o{};
        for (int k = 0; k < 4; ++k) {
            o.u[k] = k == 1 || k == 2, o.v[k] = k >= 2;
            o.p[k][0] = c.x + rx * (2 * o.u[k] - 1), o.p[k][1] = c.y + ry * (2 * o.v[k] - 1), o.p[k][2] = c.z;
        }
        o.texture = s.texture, o.size = (uint32_t)s.h << 16 | s.w, o.colour = s.colour, o.mode = s.mode, o.kind = kGround, o.fog = -1, o.nearer = 1;
        list_.push_back(o);
    }
    snow_.count = list_.size() - snow_.first;

    flats_.first = list_.size();
    const float beyond = 176 * (half_width / (176 / a.distance) - 1);   // what a wide screen adds on each side
    for (const SceneFlat& f : flats) {
        Quad o{};
        const float moved = f.gauge ? beyond : 0;
        for (int k = 0; k < 4; ++k) o.p[k][0] = f.at[k].x - moved, o.p[k][1] = f.at[k].y, o.p[k][2] = 1, o.u[k] = f.at[k].u, o.v[k] = f.at[k].v;
        o.texture = f.texture, o.size = (uint32_t)f.h << 16 | f.w, o.colour = f.colour, o.mode = f.mode, o.kind = kOver, o.fog = -1, o.nearer = 1;
        if ((f.mode & 7) == 3) o.mode |= 0x100;                 // half-transparent
        if ((f.mode & 7) == 1) o.mode |= 0x100, o.size = 0, o.colour = 0x8000;  // darkens
        // A panel that reaches a side of the 4:3 screen goes on to the window's, with its last texels; the rest stays within
        const SceneDot *l = &f.at[0], *r = &f.at[2];
        const bool straight = f.at[1].y == l->y && f.at[3].x == l->x && f.at[1].x == r->x && f.at[3].y == r->y;
        const bool panel = options.wide && straight && std::fabs(r->x - l->x) >= 88 && std::fabs(r->y - l->y) >= 56 && std::min(l->x, r->x) < 352 && std::max(l->x, r->x) > 0;
        o.fog = panel || moved > 0 ? -1.0f : kInside;
        list_.push_back(o);
        if (!panel) continue;
        for (const bool left : {true, false}) {
            const float end = left ? std::min(l->x, r->x) : std::max(l->x, r->x), side = left ? -beyond - 1 : 353 + beyond;
            if (left ? end > 0.5f || end <= side : end < 351.5f || end >= side) continue;
            Quad band = o;
            for (int k = 0; k < 4; ++k) {
                const bool first = (f.at[k].x == std::min(l->x, r->x)) == left;
                band.p[k][0] = first ? end : side;
                band.u[k] = (l->x == end ? l : r)->u;
            }
            list_.push_back(band);
        }
    }
    flats_.count = list_.size() - flats_.first;
    drawn_ = list_.size();
    cast_[0] = cast_[1] = {0, 0};
    if (options.smooth && !flat_) cast(a);
    if (cast_[0].count + cast_[1].count) shadow_.count = 0;     // in place of the game's
}

void SceneGl45::over_ground(Range r, int side, float closer) {
    glStencilFunc(GL_EQUAL, 0, 0xFF);
    range(r, side, closer);
    glStencilFunc(GL_EQUAL, 1, 0xFF);
    range(r, side);
}

void SceneGl45::range(Range r, int side, float closer) {
    if (!r.count) return;
    if (flat_) side = kSide;
    sss_glUseProgram(side == 1 ? plain_program_ : program_);
    sss_glUniform1f(0, closer);
    sss_glUniform1f(1, shaded_ ? 1.0f : 0.0f);
    glDrawArrays(GL_TRIANGLES, (GLint)r.first * side * side * 6, (GLsizei)r.count * side * side * 6);
}

unsigned SceneGl45::draw(const SceneView& view, const uint8_t* vdp1, unsigned memory, unsigned setup, unsigned sky, int w, int h, const SceneOptions& options) {
    target(w, h, options.samples);
    // In slow motion the game makes a step every other image: the step is spread over the two, or it would move and stop by
    // turns. Its camera and its sky roll in every image (0600ECA0), and keep to theirs.
    const SceneImage &a = *view.from, &b = *view.to;
    float part = options.interpolate && &a != &b && !cut(a, b) ? view.part : 0;
    const bool whole = options.interpolate && b.half == 2 && view.before && !cut(*view.before, a) && !cut(a, b);
    const Blend blend = whole ? Blend{*view.before, a, 0.5f + part / 2, a, b, part} : Blend{a, b, b.half == 1 ? part / 2 : part, a, b, part};
    const float narrow = options.wide ? std::min(4.0f / 3.0f * (float)h / (float)w, 1.0f) : 1.0f;   // the 4:3 screen's part of the width
    Globals u{};
    u.wide = narrow;
    u.scale_x = a.distance / 176 * narrow;
    u.scale_y = a.distance / 112;
    u.near_z = kNear;
    gather(blend, view.flats, options, 1 / u.scale_x);
    float turn = b.sky_angle - a.sky_angle;
    float dx = b.sky_x - a.sky_x;
    dx -= 1024 * std::round(dx / 1024);         // the picture comes round every 1024 dots
    turn -= 6.2831853f * std::round(turn / 6.2831853f);
    if (std::fabs(dx) > 90 || std::fabs(b.sky_y - a.sky_y) > 90) part = 0;
    const float angle = a.sky_angle + turn * part;
    u.sky_x = a.sky_x + dx * part;
    u.sky_y = lerp(a.sky_y, b.sky_y, part);
    u.sky_cos = std::cos(angle);
    u.sky_sin = std::sin(angle);
    u.smooth_textures = options.smooth;
    u.width = w, u.height = h;
    double from[3];
    for (int r = 0; r < 3; ++r) {               // the camera's axes are square to each other
        double eye = 0;
        for (int c = 0; c < 3; ++c) u.to_world[r][c] = camera_.m[c][r], eye -= (double)camera_.m[c][r] * camera_.m[c][3];
        u.to_world[r][3] = (float)std::fmod(eye, 256.0);
        from[r] = eye;
    }
    const bool shadows = cast_[0].count + cast_[1].count > 0;
    for (int i = 0; i < 2 && shadows; ++i)
        if (cast_[i].count) u.cast[i] = {(float)(cast_at_[i][0] - from[0]), (float)(cast_at_[i][1] - from[1]), (float)(cast_at_[i][2] - from[2]), (float)cast_at_[i][3]};
    sss_glNamedBufferSubData(globals_, 0, sizeof u, &u);

    if (list_.size() > room_) {
        if (quads_) sss_glDeleteBuffers(1, &quads_);
        room_ = list_.size() * 3 / 2 + 512;
        quads_ = buffer(room_ * sizeof(Quad), nullptr);
    }
    if (!list_.empty()) sss_glNamedBufferSubData(quads_, 0, (GLsizeiptr)(list_.size() * sizeof(Quad)), list_.data());
    const size_t kPage = 0x1000;
    for (size_t p = 0; p < last_vdp1_.size();) {
        size_t end = p;
        while (end < last_vdp1_.size() && std::memcmp(vdp1 + end, &last_vdp1_[end], kPage)) end += kPage;
        if (end == p) { p += kPage; continue; }
        sss_glNamedBufferSubData(vdp1_, (GLintptr)p, (GLsizeiptr)(end - p), vdp1 + p);
        std::memcpy(&last_vdp1_[p], vdp1 + p, end - p);
        p = end;
    }

    sss_glClipControl(GL_LOWER_LEFT, GL_ZERO_TO_ONE);
    glDisable(GL_BLEND);
    glDisable(GL_DEPTH_TEST);
    shaded_ = false;
    unsigned slot = 0;
    for (unsigned id : {memory, setup, globals_, vdp1_, quads_}) sss_glBindBufferBase(GL_SHADER_STORAGE_BUFFER, slot++, id);
    sss_glBindTextureUnit(1, relief_);
    if (shadows) {
        sss_glBindTextureUnit(2, 0);
        sss_glBindFramebuffer(GL_FRAMEBUFFER, shadow_framebuffer_);
        glClearColor(0, 0, 0, 0);
        glClear(GL_COLOR_BUFFER_BIT);
        for (int i = 0; i < 2; ++i) {
            glViewport(i * kShadowSide, 0, kShadowSide, kShadowSide);
            range(cast_[i], 1);
        }
        sss_glGenerateTextureMipmap(shadow_map_);
    }
    sss_glBindTextureUnit(2, shadow_map_);
    shaded_ = shadows;

    sss_glBindFramebuffer(GL_FRAMEBUFFER, framebuffer_);
    glViewport(0, 0, w, h);
    glEnable(GL_MULTISAMPLE);
    glEnable(GL_DEPTH_TEST);
    glDepthMask(GL_TRUE);
    glClearDepth(0);
    glClearColor(0, 0, 0, 1);
    glClearStencil(0);
    glStencilMask(0xFF);
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT | GL_STENCIL_BUFFER_BIT);
    glEnable(GL_SAMPLE_ALPHA_TO_COVERAGE);      // the edges cut into textures are as clean as the shapes'
    glDepthFunc(GL_GREATER);
    glEnable(GL_STENCIL_TEST);                  // 0: the ground or the sky is what is seen there, 1: scenery
    glStencilOp(GL_KEEP, GL_KEEP, GL_REPLACE);
    glStencilFunc(GL_ALWAYS, 0, 0xFF);
    range(ground_, kSide);
    range(plain_ground_, 1);
    glStencilFunc(GL_ALWAYS, 1, 0xFF);
    range(objects_, kSide);
    range(plain_objects_, 1);
    shaded_ = false;
    glStencilOp(GL_KEEP, GL_KEEP, GL_KEEP);
    glStencilFunc(GL_ALWAYS, 0, 0xFF);
    glDisable(GL_SAMPLE_ALPHA_TO_COVERAGE);

    glDepthMask(GL_FALSE);
    glDepthFunc(GL_GEQUAL);
    if (sky) {
        sss_glUseProgram(sky_program_);
        sss_glBindTextureUnit(0, sky);
        glDrawArrays(GL_TRIANGLES, 0, 3);
    }

    glDepthFunc(GL_GREATER);
    glEnable(GL_BLEND);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    over_ground(shadow_, kSide, shadow_sunk_);
    over_ground(riders_, kSide, sunk_);
    glDepthMask(GL_TRUE);                       // for the snow before and behind them, which comes as close as they do
    glColorMask(GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE);
    over_ground(riders_, kSide, sunk_);
    over_ground(ghosts_, kSide, sunk_);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    glDepthMask(GL_FALSE);
    glDepthFunc(GL_EQUAL);                      // a ghost is half of its nearest side: its other parts do not show through
    over_ground(ghosts_, kSide, sunk_);
    glDepthFunc(GL_GREATER);
    over_ground(snow_, 1, sunk_);
    glDisable(GL_STENCIL_TEST);

    glDisable(GL_DEPTH_TEST);
    range(flats_, kSide);
    glDisable(GL_BLEND);
    glDepthMask(GL_TRUE);
    sss_glBlitNamedFramebuffer(framebuffer_, resolve_, 0, 0, w, h, 0, 0, w, h, GL_COLOR_BUFFER_BIT, GL_NEAREST);
    sss_glBindFramebuffer(GL_FRAMEBUFFER, 0);
    sss_glClipControl(GL_LOWER_LEFT, GL_NEGATIVE_ONE_TO_ONE);
    return resolved_;
}
