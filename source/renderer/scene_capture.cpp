// Steep Slope Sliders PC: scene.h, from the game's calls to its 3D library and from VDP1's command list.
//
// The hooks (game.toml) run just after the first instruction of the function named, with its arguments still there.
#include "saturn.h"
#include "saturn/sh2.h"
#include "scene.h"
#include "video.h"
#include "../versions/version.h"
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <unordered_map>

namespace {

// at(): the same place in the release being built (version.h)
enum : uint32_t {
    kPutModel = at(0x0604AB24), kPutTerrain = at(0x060494C0), kPutSprite = at(0x0604ABD6), kFrameEnd = at(0x0603EDAA), kFrameShown = at(0x0603EDEA),
    kSkyScroll = at(0x0604A724), kSkyTurn = at(0x0604A744), kRider = at(0x06012658), kDrawView = at(0x06010AE0),
    kChunks = at(0x06080980), kChunkCount = at(0x06080B84), kCamera = at(0x06080940), kView = at(0x06072588),
    kScene = at(0x0608008C), kCourse = at(0x06080094), kStep = at(0x0607FEE4), kFogForced = at(0x06080320),
    kScenery = at(0x060A4EB0), kSceneryCounts = at(0x060596B4), kSceneryDraw = at(0x06015690), kSceneryDrawEnd = at(0x06015720),
    kFromShadow = at(0x060119CE), kFromRider = at(0x06012624), kFromRiderExtra = at(0x06011B42), kFromSky = at(0x0600FE94),
    kQueue = at(0x0606D180), kFromSpray = at(0x06011AD2), kSpray = at(0x060800A0), kMachine = 12,      // the character that is a vehicle
    kText = at(0x060143CC), kPutFlat = at(0x0604A77C), kTimes = at(0x060100E8), kTimesEnd = at(0x06010164), kPoints = at(0x0600E24C), kPointsEnd = at(0x0600E2B4),
};

struct Held {                                   // what scene_view gives, and what it is made from
    std::shared_ptr<SceneImage> building = std::make_shared<SceneImage>();
    std::shared_ptr<const SceneImage> from, to, before;
    struct List { uint64_t image = 0; std::vector<SceneFlat> flats; const char* refused = nullptr; } lists[2];     // the last one first
    const char* refused = nullptr;              // the image being built: why it is not one to draw
    const char* last_refusal = "";
    int riders = 0, skies = 0;
    uint32_t parts = 0;                         // of the rider being sent
    uint32_t character = 0;                     // and who it is
    bool again = false;                         // the image being built holds more than one view: only the last is kept
    bool hold = false;                          // the last image was such a one: the one before stays on the screen
    std::vector<uint32_t> scenery;              // the ranks of the image's models that are scenery
    uint32_t in_a_row = 0;                      // images with a scene, up to now
    uint32_t letters = 0;                       // of a gauge's text, still to come
    uint64_t images = 0, scenes = 0;
} g;
std::atomic<int> g_distance{1};
std::atomic<bool> g_detail{false}, g_relief{false};

float fixed(uint32_t a) { return (float)(int32_t)ld32(a) / 65536.0f; }
bool in_ram(uint32_t a, uint32_t size) { return SH2_IS_WRAM_H(a) ? (a & 0xFFFFF) + size <= 0x100000 : SH2_IS_WRAM_L(a) && (a & 0xFFFFF) + size <= 0x100000; }

Matrix34 current(uint32_t gbr) {                // the top of the stack: rows, as in the queue
    Matrix34 m;
    const uint32_t a = ld32(gbr + 28);
    for (int r = 0; r < 3; ++r)
        for (int c = 0; c < 4; ++c) m.m[r][c] = fixed(a + (uint32_t)(r * 4 + c) * 4);
    return m;
}

Matrix34 kept(uint32_t a) {                     // a copy the game keeps: three columns, then the translation
    Matrix34 m;
    for (int c = 0; c < 4; ++c)
        for (int r = 0; r < 3; ++r) m.m[r][c] = fixed(a + (uint32_t)(c * 3 + r) * 4);
    return m;
}

Matrix34 inverse(const Matrix34& a) {
    const auto& m = a.m;
    Matrix34 o;
    const float d = m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0]) +
                    m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);
    const float k = std::fabs(d) > 1e-9f ? 1 / d : 0;
    for (int r = 0; r < 3; ++r)
        for (int c = 0; c < 3; ++c) {
            const int r1 = (c + 1) % 3, r2 = (c + 2) % 3, c1 = (r + 1) % 3, c2 = (r + 2) % 3;
            o.m[r][c] = (m[r1][c1] * m[r2][c2] - m[r1][c2] * m[r2][c1]) * k;
        }
    for (int r = 0; r < 3; ++r) o.m[r][3] = -(o.m[r][0] * m[0][3] + o.m[r][1] * m[1][3] + o.m[r][2] * m[2][3]);
    return o;
}

Matrix34 product(const Matrix34& a, const Matrix34& b) {
    Matrix34 o;
    for (int r = 0; r < 3; ++r)
        for (int c = 0; c < 4; ++c)
            o.m[r][c] = a.m[r][0] * b.m[0][c] + a.m[r][1] * b.m[1][c] + a.m[r][2] * b.m[2][c] + (c == 3 ? a.m[r][3] : 0);
    return o;
}

struct TextureAt { uint32_t address; uint16_t w, h; };
TextureAt texture(uint32_t gbr, uint32_t number) {
    const uint32_t t = ld32(gbr + 60) + number * 8;
    if (!in_ram(t, 8)) return {0, 0, 0};
    return {ld16(t + 4) * 8, (uint16_t)ld16(t), (uint16_t)ld16(t + 2)};
}

float fog_stretch() { return g_distance >= 4 ? 12.0f : (float)g_distance; }      // 4: the whole course
float fog_at(float z) { return std::clamp(std::fabs(z - fixed(kCamera + 0x10) + 100) / (40.0f * fog_stretch()) - 0.5f, 0.0f, 31.0f); }

// Rounder riders. Each side of a face becomes a curve square to the shape's normals at both ends, as in a PN
// triangle (Vlachos and others, 2001). The curve depends on the side alone, not on the face, so two faces keep the same one and no
// gap opens. Where four faces meet at an end, the curve goes on into the side across instead: the normals alone would lift
// the rings of a dome between its corners. Sides of a sharp angle stay straight, but for such rings. Not for the ground: its flat faces are within 0.4 units of the surface the
// riders slide on (060144E0), and curved ones were farther from it for two sides in three, with nothing to see.
void round_quads(SceneQuad* quads, size_t count, bool machine) {
    struct V { float x, y, z; };
    auto sub = [](V a, V b) { return V{a.x - b.x, a.y - b.y, a.z - b.z}; };
    auto dot = [](V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; };
    auto unit = [&](V a) { const float n = std::sqrt(dot(a, a)); return n > 1e-6f ? V{a.x / n, a.y / n, a.z / n} : V{0, 0, 0}; };
    const float sharp = machine ? 0.7f : -0.17f;            // the cosine of 45 degrees, or of 100: the limbs are square boxes
    std::vector<V> normal(count), place;
    std::vector<std::array<uint32_t, 4>> corner(count);
    std::vector<std::vector<uint32_t>> faces;               // round each corner
    std::unordered_map<uint64_t, uint32_t> corners;
    std::unordered_map<uint64_t, std::vector<uint32_t>> sides;
    auto side = [&](size_t i, int k) {
        const uint32_t a = corner[i][k], b = corner[i][(k + 1) % 4];
        return (uint64_t)std::min(a, b) << 32 | std::max(a, b);
    };
    for (size_t i = 0; i < count; ++i) {
        const auto& p = quads[i].p;
        auto at = [&](int k) { return V{p[k][0], p[k][1], p[k][2]}; };
        const V e = sub(at(2), at(0)), f = sub(at(3), at(1));
        normal[i] = unit({e.y * f.z - e.z * f.y, e.z * f.x - e.x * f.z, e.x * f.y - e.y * f.x});
        for (int k = 0; k < 4; ++k) {
            uint64_t key = 0;
            for (float x : p[k]) key = key << 21 | ((uint64_t)std::llround(x * 32) & 0x1FFFFF);
            const auto [it, fresh] = corners.try_emplace(key, (uint32_t)place.size());
            if (fresh) place.push_back(at(k)), faces.emplace_back();
            corner[i][k] = it->second;
            if (faces[it->second].empty() || faces[it->second].back() != i) faces[it->second].push_back((uint32_t)i);
        }
        for (int k = 0; k < 4; ++k)
            if (corner[i][k] != corner[i][(k + 1) % 4]) sides[side(i, k)].push_back((uint32_t)i);
    }
    std::vector<std::vector<uint32_t>> next(place.size());  // the corners at the other end of each corner's sides
    for (const auto& [key, of] : sides) next[key >> 32].push_back((uint32_t)key), next[(uint32_t)key].push_back((uint32_t)(key >> 32));
    // The way through corner `c` for who comes from `from`: towards the side across, the only one that shares no face with it
    auto through = [&](uint32_t c, uint32_t from) {
        const V none{0, 0, 0};
        if (next[c].size() != 4 || faces[c].size() != 4) return none;
        auto key = [&](uint32_t o) { return (uint64_t)std::min(c, o) << 32 | std::max(c, o); };
        const auto& mine = sides[key(from)];
        uint32_t across = c;
        for (uint32_t o : next[c]) {
            const auto& of = sides[key(o)];
            if (of.size() != 2) return none;
            bool shares = o == from;
            for (uint32_t f : of) shares |= f == mine[0] || f == mine.back();
            if (!shares) across = across == c ? o : from;
        }
        if (across == c || across == from) return none;
        const V in = unit(sub(place[c], place[from])), out = unit(sub(place[across], place[c]));
        return dot(in, out) < 0.4f ? none : unit({in.x + out.x, in.y + out.y, in.z + out.z});  // 66 degrees: a box has corners
    };
    for (size_t i = 0; i < count; ++i)
        for (int k = 0; k < 4; ++k) {
            if (corner[i][k] == corner[i][(k + 1) % 4]) continue;
            const auto& of = sides[side(i, k)];
            if (of.size() > 2) continue;
            const V n0 = normal[of[0]], n1 = normal[of.back()];
            if (dot(n0, n0) == 0 || dot(n1, n1) == 0) continue;
            const uint32_t a = std::min(corner[i][k], corner[i][(k + 1) % 4]), b = std::max(corner[i][k], corner[i][(k + 1) % 4]);
            const V ta = through(a, b), tb = through(b, a);
            const bool ring = dot(ta, ta) > 0 && dot(tb, tb) > 0;
            if (dot(n0, n1) < sharp && !ring) continue;
            const V here = unit({n0.x + n1.x, n0.y + n1.y, n0.z + n1.z});
            auto normal_at = [&](uint32_t c) {
                V n{0, 0, 0};
                for (uint32_t f : faces[c])
                    if (dot(normal[f], here) >= sharp) n.x += normal[f].x, n.y += normal[f].y, n.z += normal[f].z;
                return unit(n);
            };
            const V along = sub(place[b], place[a]);
            // How the curve leaves corner c: the side, laid along the way through it or square to the normal there
            auto leaves = [&](uint32_t c, V way) {
                if (dot(way, way) > 0) { const float w = dot(along, way); return V{way.x * w, way.y * w, way.z * w}; }
                const V n = normal_at(c);
                const float w = dot(along, n);
                return V{along.x - w * n.x, along.y - w * n.y, along.z - w * n.z};
            };
            const V la = leaves(a, ta), lb = leaves(b, tb);
            const V m{(la.x - lb.x) / 8, (la.y - lb.y) / 8, (la.z - lb.z) / 8};
            float across = std::sqrt(dot(along, along));    // a long thin face does not swell more than a square one
            for (uint32_t f : of)
                for (int s = 0; s < 4; ++s)
                    if (corner[f][s] == a || corner[f][s] == b)
                        for (const uint32_t o : {corner[f][(s + 1) % 4], corner[f][(s + 3) % 4]})
                            if (o != a && o != b) { const V d = sub(place[o], place[corner[f][s]]); across = std::min(across, std::sqrt(dot(d, d))); }
            const float size = std::sqrt(dot(m, m)), most = 0.11f * across;
            const float less = size > most ? most / size : 1;
            quads[i].bend[k][0] = m.x * less, quads[i].bend[k][1] = m.y * less, quads[i].bend[k][2] = m.z * less;
        }
}

// The same for a model of the image; the shapes are the same from an image to the next, so what was found is kept.
void round_model(SceneImage& image, const SceneModel& m) {
    const bool machine = g.character == kMachine;
    if (!g_detail || !m.count || m.kind != SceneKind::Rider || m.bends || m.sheet) return;
    struct Known { uint64_t hash; std::vector<std::array<float, 12>> bends; };
    static std::unordered_map<uint32_t, Known> known;
    SceneQuad* quads = &image.quads[m.first];
    uint64_t hash = 0xCBF29CE484222325u + machine;
    for (uint32_t i = 0; i < m.count; ++i) {
        uint64_t word[6];
        std::memcpy(word, quads[i].p, sizeof word);
        for (uint64_t w : word) hash = (hash ^ w) * 0x100000001B3u, hash ^= hash >> 29;
    }
    if (known.size() > 2048) known.clear();
    Known& k = known[m.pdata];
    if (k.hash != hash || k.bends.size() != m.count) {
        round_quads(quads, m.count, machine);
        k.hash = hash;
        k.bends.resize(m.count);
        for (uint32_t i = 0; i < m.count; ++i) std::memcpy(k.bends[i].data(), quads[i].bend, sizeof quads[i].bend);
    } else
        for (uint32_t i = 0; i < m.count; ++i) std::memcpy(quads[i].bend, k.bends[i].data(), sizeof quads[i].bend);
}

// Snow relief: the normals of the course's ground at its points, by chunk (PDATA), smooth from a face and a chunk to the next.
// Worked out for the whole course when its chunks change; null when it has none for this one. Trees and fences that are part of
// a chunk have none: they stand, and are seen from both sides or hold to nothing. A wall of snow is seen from one and holds.
struct Ground { std::vector<uint32_t> normals; std::vector<bool> stands; };    // by point, by face
const Ground* ground(uint32_t pdata, uint32_t npoints, uint32_t n) {
    static std::unordered_map<uint32_t, Ground> known;
    static uint64_t known_course = 0, looked_at = ~0ull;
    if (looked_at != g.images) {                            // once an image
        looked_at = g.images;
        struct Chunk { uint32_t pdata, points, npoints, polygons, n, attributes; float at[3]; };
        std::vector<Chunk> chunks;
        uint64_t course = 0xCBF29CE484222325u;
        for (uint32_t i = 0, count = std::min(ld32(kChunkCount), 129u); i < count; ++i) {
            const uint32_t node = ld32(kChunks + i * 4);
            if (!in_ram(node, 0x2C) || !in_ram(ld32(node), 20)) continue;
            Chunk c{ld32(node), 0, 0, 0, 0, 0, {fixed(node + 4), fixed(node + 8), fixed(node + 12)}};
            c.points = ld32(c.pdata), c.npoints = ld32(c.pdata + 4), c.polygons = ld32(c.pdata + 8), c.n = ld32(c.pdata + 12), c.attributes = ld32(c.pdata + 16);
            if (!c.npoints || c.npoints > 4096 || c.n > 4096 || !in_ram(c.points, c.npoints * 12) || !in_ram(c.polygons, c.n * 20) || !in_ram(c.attributes, c.n * 12)) continue;
            const uint32_t last = c.points + (c.npoints - 1) * 12;
            for (uint32_t w : {c.pdata, c.npoints, c.n, ld32(node + 4), ld32(node + 8), ld32(node + 12), ld32(c.points), ld32(c.points + 4), ld32(last), ld32(last + 4)})
                course = (course ^ w) * 0x100000001B3u, course ^= course >> 29;
            chunks.push_back(c);
        }
        if (course != known_course) {
            known_course = course;
            known.clear();
            std::unordered_map<uint64_t, std::array<float, 3>> sums;
            // A point's number. Those of two chunks where they meet can be some hundredths of a unit apart: they are one
            struct Known { float p[3]; uint64_t number; };
            std::unordered_map<uint64_t, Known> cells;          // of an eighth of a unit
            auto place = [&cells](const Chunk& c, uint32_t v, float* p) {
                for (uint32_t k = 0; k < 3; ++k) p[k] = c.at[k] + fixed(c.points + v * 12 + k * 4);
                auto cell = [&](float dx, float dy, float dz) {
                    uint64_t key = 0;
                    for (float x : {p[0] + dx, p[1] + dy, p[2] + dz}) key = key << 21 | ((uint64_t)std::llround(x * 8) & 0x1FFFFF);
                    return key;
                };
                const uint64_t own = cell(0, 0, 0);
                if (const auto it = cells.find(own); it != cells.end()) return it->second.number;
                const float e = 0.05f;
                for (float dx : {-e, e})
                    for (float dy : {-e, e})
                        for (float dz : {-e, e}) {
                            const auto it = cells.find(cell(dx, dy, dz));
                            if (it == cells.end()) continue;
                            const Known o = it->second;
                            if (std::fabs(o.p[0] - p[0]) > e || std::fabs(o.p[1] - p[1]) > e || std::fabs(o.p[2] - p[2]) > e) continue;
                            cells[own] = {{p[0], p[1], p[2]}, o.number};
                            return o.number;
                        }
                cells[own] = {{p[0], p[1], p[2]}, own};
                return own;
            };
            struct Face { uint64_t key[4]; float n[3]; bool good, both, steep; };
            std::vector<Face> faces;
            std::unordered_map<uint64_t, uint32_t> sides;       // how many faces each has; a clash of two only makes a face hold
            auto side = [](const Face& f, int k) {
                const uint64_t p = f.key[k], q = f.key[(k + 1) % 4];
                return std::min(p, q) * 0x9E3779B97F4A7C15u ^ std::max(p, q);
            };
            for (const Chunk& c : chunks)
                for (uint32_t i = 0; i < c.n; ++i) {
                    float p[4][3];
                    Face f{};
                    f.good = true, f.both = ld8(c.attributes + i * 12) != 0;
                    for (uint32_t k = 0; k < 4 && f.good; ++k) {
                        const uint32_t v = ld16(c.polygons + i * 20 + 12 + k * 2);
                        if ((f.good = v < c.npoints)) f.key[k] = place(c, v, p[k]);
                    }
                    if (f.good) {
                        float d[3], e[3];
                        for (int k = 0; k < 3; ++k) d[k] = p[2][k] - p[0][k], e[k] = p[3][k] - p[1][k];
                        f.n[0] = d[1] * e[2] - d[2] * e[1], f.n[1] = d[2] * e[0] - d[0] * e[2], f.n[2] = d[0] * e[1] - d[1] * e[0];
                        f.steep = std::fabs(f.n[1]) < 0.35f * std::hypot(f.n[0], f.n[1], f.n[2]);
                        for (int k = 0; k < 4; ++k) if (f.key[k] != f.key[(k + 1) % 4]) ++sides[side(f, k)];
                    }
                    faces.push_back(f);
                }
            size_t at = 0;
            for (const Chunk& c : chunks) {
                std::vector<bool>& stands = known[c.pdata].stands;
                stands.assign(c.n, true);
                for (uint32_t i = 0; i < c.n; ++i, ++at) {
                    Face& f = faces[at];
                    int loose = 0;
                    for (int k = 0; k < 4 && f.good; ++k) loose += f.key[k] != f.key[(k + 1) % 4] && sides[side(f, k)] == 1;
                    if (!f.good || (f.steep && (f.both || loose >= 2))) continue;
                    stands[i] = false;
                    if (f.both && f.n[1] > 0) for (float& x : f.n) x = -x;      // seen from both sides: from above
                    for (int k = 0; k < 4; ++k) {
                        bool again = false;             // a triangle has one corner twice
                        for (int o = 0; o < k; ++o) again |= f.key[o] == f.key[k];
                        if (!again) for (int x = 0; x < 3; ++x) sums[f.key[k]][x] += f.n[x];
                    }
                }
            }
            for (const Chunk& c : chunks) {
                std::vector<uint32_t>& to = known[c.pdata].normals;
                to.assign(c.npoints, 0);
                for (uint32_t v = 0; v < c.npoints; ++v) {
                    float p[3];
                    const auto it = sums.find(place(c, v, p));
                    if (it == sums.end()) continue;
                    const auto& n = it->second;
                    const float size = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
                    if (size < 1e-6f) continue;
                    for (int x = 0; x < 3; ++x) to[v] |= ((uint32_t)std::lround(n[x] / size * 511) & 1023) << (x * 10);
                    to[v] |= 1u << 30;
                }
            }
        }
    }
    const auto it = known.find(pdata);
    return it != known.end() && it->second.normals.size() == npoints && it->second.stands.size() == n ? &it->second : nullptr;
}

// Adds a model's quads and the model. Not null: why it cannot, and nothing is added.
const char* add_model(SceneModel m, uint32_t pdata, uint32_t gbr, uint32_t caller) {
    SceneImage& image = *g.building;
    if (!in_ram(pdata, 20)) return "a model outside the work RAM";
    const uint32_t points = ld32(pdata), npoints = ld32(pdata + 4), polygons = ld32(pdata + 8), n = ld32(pdata + 12), attributes = ld32(pdata + 16);
    if (npoints > 4096 || n > 4096 || !in_ram(points, npoints * 12) || !in_ram(polygons, n * 20) || !in_ram(attributes, n * 12)) return "a model out of bounds";
    m.first = (uint32_t)image.quads.size();
    const Ground* snow = g_relief && m.kind == SceneKind::Terrain ? ground(pdata, npoints, n) : nullptr;
    auto no = [&](const char* why) { image.quads.resize(m.first); return why; };
    for (uint32_t i = 0; i < n; ++i) {
        const uint32_t p = polygons + i * 20 + 12, a = attributes + i * 12, type = ld16(a + 10);
        SceneQuad q{};
        for (int k = 0; k < 4; ++k) {
            const uint32_t v = ld16(p + (uint32_t)k * 2);
            if (v >= npoints) return no("a model with a corner it does not have");
            for (int x = 0; x < 3; ++x) q.p[k][x] = fixed(points + v * 12 + (uint32_t)x * 4);
            if (snow && !snow->stands[i]) q.normal[k] = snow->normals[v];
            // 060118C8 flattens the shadow's heights to 16 h / (|h| + 16), below the ground where it rises: back to h
            if (m.kind == SceneKind::Shadow) q.p[k][1] = 16 * q.p[k][1] / std::max(16 - std::fabs(q.p[k][1]), 8.0f);
        }
        q.two_sided = ld8(a) != 0;
        q.sort = ld8(a + 1) & 3;
        q.mode = (uint16_t)ld16(a + 4);
        q.colour = (uint16_t)ld16(a + 6);
        q.flip = type >> 4 & 3;
        if ((type & 15) != 4) {
            const TextureAt t = texture(gbr, ld16(a + 2));
            if (!t.w || !t.h) continue;
            q.texture = t.address, q.w = t.w, q.h = t.h;
        }
        if (q.w && (q.mode & 7 || (q.mode >> 3 & 7) > 5)) {
            static int told;
            if (told++ < 5) sat_note("scene: CMDPMOD %04X, CMDCOLR %04X in the model at %08X, from %08X", q.mode, q.colour, pdata, caller);
            return no("a model's colour calculation");
        }
        image.quads.push_back(q);
    }
    m.count = (uint32_t)image.quads.size() - m.first;
    if (m.kind == SceneKind::Rider && m.count) {
        float low[3] = {1e9f, 1e9f, 1e9f}, high[3] = {-1e9f, -1e9f, -1e9f};
        for (uint32_t i = 0; i < m.count * 4; ++i)
            for (int k = 0; k < 3; ++k) {
                const float x = image.quads[m.first + i / 4].p[i % 4][k];
                low[k] = std::min(low[k], x), high[k] = std::max(high[k], x);
            }
        const float a = high[0] - low[0], b = high[1] - low[1], c = high[2] - low[2];
        m.sheet = std::min({a, b, c}) < 0.02f * std::max({a, b, c});      // the boards: 0.014
    }
    round_model(image, m);
    image.models.push_back(m);
    return nullptr;
}

// The opening skips time by drawing views over and over without waiting for the display.
void view_begins(SH2Context& c, uint32_t) {
    if (c.cpu || !g.skies) return;
    g.building->models.clear(), g.building->quads.clear(), g.building->sprites.clear(), g.building->gauges.clear(), g.scenery.clear();
    g.building->terrain = g.building->sky = g.building->menu = false;
    g.riders = g.skies = 0;
    g.refused = nullptr;
    g.again = true;
}

void put_model(SH2Context& c, uint32_t at) {
    if (c.cpu) return;
    uint32_t pdata = c.r[4];
    const uint32_t gbr = c.gbr, caller = c.pr;
    SceneImage& image = *g.building;
    SceneModel m{};
    m.fog = -1;
    if (at == kPutTerrain) {
        m.kind = SceneKind::Object;            // unless it is found among the chunks
        image.terrain = true;
        // Near the camera the game sends a copy without the quads it takes to be out of sight: the chunk's own is drawn
        const uint32_t points = in_ram(pdata, 20) ? ld32(pdata) : 0, count = std::min(ld32(kChunkCount), 129u);
        for (uint32_t i = 0; i < count; ++i) {
            const uint32_t node = ld32(kChunks + i * 4);
            if (!in_ram(node, 0x2C) || !in_ram(ld32(node), 20) || ld32(ld32(node)) != points) continue;
            m.kind = SceneKind::Terrain;
            pdata = ld32(node);
            m.fog = ld32(kFogForced) ? 16.0f : fog_at(fixed(node + 12));
            break;
        }
    } else {
        m.kind = caller == kFromShadow ? SceneKind::Shadow : caller == kFromRider || caller == kFromRiderExtra ? SceneKind::Rider : SceneKind::Object;
        if (m.kind != SceneKind::Object) m.actor = (uint8_t)std::max(g.riders - 1, 0);
    }
    m.key = m.pdata = pdata;
    if (at != kPutTerrain && caller == kFromRider) m.key = g.parts++;    // one of them can change its model from an image to the next
    m.bends = m.kind == SceneKind::Shadow || (at != kPutTerrain && caller == kFromRiderExtra);
    for (const SceneModel& o : image.models) m.occurrence += o.key == m.key && o.kind == m.kind && o.actor == m.actor;
    m.to_world = current(gbr);        // to view, until the image is closed
    if (caller >= kSceneryDraw && caller < kSceneryDrawEnd) g.scenery.push_back((uint32_t)image.models.size());
    if (const char* why = add_model(m, pdata, gbr, caller)) g.refused = why;
    static const bool trace = std::getenv("SSS_SCENE_TRACE") != nullptr;
    if (trace && !image.terrain) {                  // SSS_SCENE_TRACE=1: each model of an image without ground
        const Matrix34 v = current(gbr);
        sat_note("trace:   model %08X from %08X at %.1f %.1f %.1f", pdata, caller, v.m[0][3], v.m[1][3], v.m[2][3]);
    }
}

void put_sprite(SH2Context& c, uint32_t) {
    if (c.cpu) return;
    const uint32_t at = c.r[4] & ~3u, attributes = c.r[5] & ~1u, gbr = c.gbr;
    if (!in_ram(at, 16) || !in_ram(attributes, 10)) return;
    const Matrix34 m = current(gbr);
    const float p[3] = {fixed(at), fixed(at + 4), fixed(at + 8)};
    SceneSprite s{};
    for (int r = 0; r < 3; ++r) s.world[r] = m.m[r][0] * p[0] + m.m[r][1] * p[1] + m.m[r][2] * p[2] + m.m[r][3];
    const TextureAt t = texture(gbr, ld16(attributes));
    s.texture = t.address, s.w = t.w, s.h = t.h;
    s.mode = (uint16_t)ld16(attributes + 2);
    s.colour = (uint16_t)ld16(attributes + 4);
    // On screen: texels x size x [GBR+104] / z, where a point goes to x * [GBR+108] / z
    s.size = std::fabs(fixed(at + 12)) * fixed(gbr + 104) / std::max(fixed(gbr + 108), 1.0f);
    if (!s.w || !s.h || s.mode & 7 || s.mode >> 3 & 7) return;
    uint32_t rank = 0;
    for (auto i = g.building->sprites.rbegin(); i != g.building->sprites.rend(); ++i)
        if (i->key >> 16 == (c.pr & 0xFFFF)) { rank = (i->key & 0xFFFF) + 1; break; }
    if (c.pr == kFromSpray) rank = (c.r[10] - kSpray) / 36, s.age = ld32(c.r[10]);     // its slot: others come and go before it
    s.key = c.pr << 16 | (rank & 0xFFFF);
    g.building->sprites.push_back(s);
}

// A text at a place of the screen. Those of the race's two gauges, the times and the points, are told by their caller.
void put_text(SH2Context& c, uint32_t) {
    if (c.cpu) return;
    g.letters = 0;
    if (!(c.pr >= kTimes && c.pr < kTimesEnd) && !(c.pr >= kPoints && c.pr < kPointsEnd)) return;
    while (g.letters < 32 && in_ram(c.r[4] + g.letters, 1) && ld8(c.r[4] + g.letters)) ++g.letters;
}

void put_flat(SH2Context& c, uint32_t) {        // one of its letters, as VDP1 will get it
    if (c.cpu || !g.letters) return;
    --g.letters;
    const uint32_t at = c.r[4] & ~3u, attributes = c.r[5] & ~1u;
    if (!in_ram(at, 8) || !in_ram(attributes, 2)) return;
    g.building->gauges.push_back({176 + fixed(at), 112 + fixed(at + 4), texture(c.gbr, ld16(attributes)).address});
}

void sky_scroll(SH2Context& c, uint32_t) {
    if (c.cpu) return;
    ++g.skies;
    g.building->sky = true;
    g.building->sky_x = (float)(int32_t)c.r[4] / 65536.0f;
    g.building->sky_y = (float)(int32_t)c.r[5] / 65536.0f;
}

void sky_turn(SH2Context& c, uint32_t) {
    if (!c.cpu) g.building->sky_angle = (float)(int16_t)c.r[4] * (float)(3.14159265358979 / 32768);
}

void rider(SH2Context& c, uint32_t) {
    if (c.cpu) return;
    ++g.riders;
    g.parts = 0;
    g.character = in_ram(c.r[4], 8) ? ld32(c.r[4] + 4) : 0;
}

// The scenery's nodes, in the game's order, with the matrices 06015690 gives them: x, y, z at 4, angles about x, y and z
// at 16, 18 and 20, the next one of the same parent at 36, the first child at 40.
struct Node { uint32_t at, pdata; Matrix34 to_world; };
void scenery_nodes(uint32_t at, Matrix34 m, int depth, std::vector<Node>& out) {
    for (int guard = 0; in_ram(at, 44) && guard < 64; ++guard, at = ld32(at + 36)) {
        if (ld32(at + 40) && depth < 32) scenery_nodes(ld32(at + 40), m, depth + 1, out);
        const float p[3] = {fixed(at + 4), fixed(at + 8), fixed(at + 12)};
        for (int r = 0; r < 3; ++r) m.m[r][3] += m.m[r][0] * p[0] + m.m[r][1] * p[1] + m.m[r][2] * p[2];
        for (const auto [offset, from, to] : {std::array<uint32_t, 3>{20, 0, 1}, {18, 2, 0}, {16, 1, 2}}) {
            const float angle = (float)(int16_t)ld16(at + offset) * (float)(3.14159265358979 / 32768), s = std::sin(angle), k = std::cos(angle);
            for (int r = 0; r < 3; ++r) {
                const float a = m.m[r][from], b = m.m[r][to];
                m.m[r][from] = k * a + s * b, m.m[r][to] = k * b - s * a;
            }
        }
        out.push_back({at, ld32(at), m});
    }
}

// What the game leaves out because it is far: the course's other chunks and the rest of the scenery. All of it is in memory
// all the time. Reads the game's memory, never writes it.
void add_far(uint32_t gbr, bool check) {
    SceneImage& image = *g.building;
    const float times = g_distance >= 4 ? 1e6f : (float)g_distance, camera = fixed(kCamera + 0x10);
    auto in_front = [&](const Matrix34& m) {        // of a plane well behind the camera: the rest is culled later
        const float* v = image.view.m[2];
        return v[0] * m.m[0][3] + v[1] * m.m[1][3] + v[2] * m.m[2][3] + v[3] > -400;
    };
    if (times > 1) {
        const uint32_t count = std::min(ld32(kChunkCount), 129u);
        const size_t sent = image.models.size();
        for (uint32_t i = 0; i < count; ++i) {
            const uint32_t node = ld32(kChunks + i * 4);
            if (!in_ram(node, 0x2C) || std::fabs(fixed(node + 12) - camera) > 1500 * times) continue;
            SceneModel m{};
            m.kind = SceneKind::Terrain;
            m.key = m.pdata = ld32(node);
            bool there = false;
            for (size_t k = 0; k < sent && !there; ++k) there = image.models[k].kind == SceneKind::Terrain && image.models[k].key == m.key;
            for (int r = 0; r < 3; ++r) m.to_world.m[r][r] = 1, m.to_world.m[r][3] = fixed(node + 4 + (uint32_t)r * 4);
            m.fog = ld32(kFogForced) ? 16.0f : fog_at(fixed(node + 12));
            if (!there && in_front(m.to_world)) add_model(m, m.key, gbr, 0);
        }
    }
    if (times <= 1 && !check) return;
    const uint32_t course = ld32(kCourse), count = course < 16 ? std::min(ld32(kSceneryCounts + course * 4), 512u) : 0;
    Matrix34 one{};
    for (int r = 0; r < 3; ++r) one.m[r][r] = 1;
    static std::vector<Node> near, far, nodes;
    near.clear(), far.clear();
    for (uint32_t i = 0; i < count; ++i) {
        const uint32_t at = kScenery + i * 44;
        const float away = fixed(at + 12) - camera;
        const bool sent = away > -1800 && away < 1800;
        if (!sent && std::fabs(away) >= 1800 * times) continue;
        nodes.clear();
        scenery_nodes(at, one, 0, nodes);
        for (const Node& n : nodes)
            if (sent) near.push_back(n);
            else if (in_front(n.to_world)) far.push_back(n);
    }
    bool same = near.size() == g.scenery.size();
    float worst = 0;
    for (size_t i = 0; same && i < near.size(); ++i) {
        const SceneModel& m = image.models[g.scenery[i]];
        same = m.key == near[i].pdata;
        for (int k = 0; k < 12; ++k) worst = std::max(worst, std::fabs(m.to_world.m[k / 4][k % 4] - near[i].to_world.m[k / 4][k % 4]) * (k % 4 == 3 ? 0.02f : 1.0f));
    }
    same &= worst < 0.05f;
    if (check) {
        static uint64_t images, nodes_seen, wrong;
        nodes_seen += near.size();
        if (!same && ++wrong <= 5) sat_note("scene: scenery: %zu nodes, %zu sent by the game, off by %.3f", near.size(), g.scenery.size(), worst);
        if (++images % 100 == 0) sat_note("scene: scenery: %llu nodes placed as the game does, %llu images wrong", (unsigned long long)nodes_seen, (unsigned long long)wrong);
    }
    if (!same || times <= 1) return;
    // The game's fog leaves scenery out, which does not show at its own distance; its colours get what 06011234 puts in the ground's
    auto fogged = [&](const SceneModel& m) {
        for (uint32_t i = 0; i < m.count; ++i) {
            SceneQuad& q = image.quads[m.first + i];
            const int mode = q.mode >> 3 & 7;
            if (q.w && (mode == 0 || (mode >= 2 && mode <= 4))) q.colour = (uint16_t)((q.colour & 0xC7FF) | 0x4000);
        }
    };
    for (size_t i = 0; i < near.size(); ++i) {      // a node keeps its key when it comes near, and its fog is the terrain's
        SceneModel& m = image.models[g.scenery[i]];
        m.key = near[i].at, m.occurrence = 0;
        fogged(m);
        m.fog = ld32(kFogForced) ? 16.0f : fog_at(m.to_world.m[2][3]);
    }
    for (const Node& n : far) {
        SceneModel m{};
        m.kind = SceneKind::Object;
        m.key = n.at;
        m.to_world = n.to_world;
        m.fog = ld32(kFogForced) ? 16.0f : fog_at(n.to_world.m[2][3]);
        m.pdata = n.pdata;
        if (!add_model(m, n.pdata, gbr, 0)) fogged(image.models.back());
    }
}

// SSS_GL_CHECK=1: the models taken are those of the queue the slave SH-2 projects, in order, with the same matrices
void check_queue(const SceneImage& image, uint32_t gbr) {
    static uint64_t images, models, wrong;
    size_t next = 0;
    ++images;
    const uint32_t end = ld32(gbr + 72) & 0x0FFFFFFF;
    for (uint32_t a = ld32(kQueue) & 0x0FFFFFFF; a + 72 <= end;) {
        const uint32_t n = ld32(a + 4), polygons = ld32(a + 12);
        if (ld32(a) != 20 || !n || n > 4096 || !polygons || polygons > 4096 || !in_ram(ld32(a + 8), 12)) { a += 4; continue; }
        bool same = next < image.models.size() && ld32(image.models[next].pdata) == ld32(a + 8);
        for (uint32_t k = 0; same && k < 12; ++k) same = image.models[next].to_world.m[k / 4][k % 4] == fixed(a + 24 + k * 4);
        ++models;
        if (!same && ++wrong <= 5) sat_note("scene: model %zu of image %llu is not the queue's (points %08X)", next, (unsigned long long)g.images, ld32(a + 8));
        ++next;
        a += 72;
    }
    if (next != image.models.size() && ++wrong <= 5) sat_note("scene: %zu models taken, %zu in the queue", image.models.size(), next);
    if (images % 100 == 0) sat_note("scene: %llu images, %llu models compared with the queue, %llu wrong", (unsigned long long)images, (unsigned long long)models, (unsigned long long)wrong);
}

// The riders slide on a smooth surface (060144E0, a spline) and the ground is drawn with flat quads: on a bump they are
// in it. The game paints them over it; here depth decides, so it is told how far to bring them towards the eye. Only what is
// below the surface counts, and only up to where the line of sight comes out of it: what is behind a crest stays hidden.
void measure_sunk(SceneImage& image) {
    struct Triangle { float a[3], b[3], c[3], n[3], area; bool seen; };
    static std::vector<Triangle> ground;
    constexpr float kReach = 40, kDeep = 16;    // how far they are brought at most; deeper than that, it is a roof
    auto place = [](const Matrix34& m, const float* p, float* o) {
        for (int r = 0; r < 3; ++r) o[r] = m.m[r][0] * p[0] + m.m[r][1] * p[1] + m.m[r][2] * p[2] + m.m[r][3];
    };
    auto dot = [](const float* a, const float* b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; };
    auto normal = [](const float* a, const float* b, const float* c, const float* d, float* o) {    // (b - a) x (d - c)
        for (int k = 0; k < 3; ++k) {
            const int x = (k + 1) % 3, y = (k + 2) % 3;
            o[k] = (b[x] - a[x]) * (d[y] - c[y]) - (b[y] - a[y]) * (d[x] - c[x]);
        }
    };
    auto cross = [](const float* a, const float* b, const float* c) { return (b[0] - a[0]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[0] - a[0]); };
    image.sunk = image.shadow_sunk = 0;
    for (int actor = 0; actor < std::max(g.riders, 1); ++actor)
        for (const SceneKind kind : {SceneKind::Rider, SceneKind::Shadow}) {
            float low[2] = {1e9f, 1e9f}, high[2] = {-1e9f, -1e9f}, lowest = -1e9f, sunk = 0;
            auto each_corner = [&](auto&& what) {
                for (const SceneModel& m : image.models)
                    if (m.kind == kind && m.actor == actor && !(kind == SceneKind::Rider && m.bends))      // not the ribbon some leave behind
                        for (uint32_t i = 0; i < m.count * 4; ++i) {
                            float w[3];
                            place(m.to_world, image.quads[m.first + i / 4].p[i % 4], w);
                            what(w, m.sheet);
                        }
            };
            each_corner([&](const float* w, bool) {
                for (int k = 0; k < 2; ++k) low[k] = std::min(low[k], w[k * 2]), high[k] = std::max(high[k], w[k * 2]);
                lowest = std::max(lowest, w[1]);        // y grows downwards
            });
            if (low[0] > high[0] || high[0] - low[0] > 200 || high[1] - low[1] > 200) continue;
            float box_low[2], box_high[2];      // on the way to the eye as well
            for (int k = 0; k < 2; ++k) {
                const float way = std::clamp(image.eye[k * 2] - (low[k] + high[k]) / 2, -kReach, kReach);
                box_low[k] = low[k] + std::min(way, 0.0f), box_high[k] = high[k] + std::max(way, 0.0f);
            }
            ground.clear();
            for (const SceneModel& m : image.models) {
                if (m.kind != SceneKind::Terrain) continue;
                for (uint32_t i = 0; i < m.count; ++i) {
                    const SceneQuad& q = image.quads[m.first + i];
                    float w[4][3], front[3];
                    for (int k = 0; k < 4; ++k) place(m.to_world, q.p[k], w[k]);
                    bool beside = false;
                    for (int k = 0; k < 3; k += 2)
                        beside |= std::max({w[0][k], w[1][k], w[2][k], w[3][k]}) < box_low[k / 2] || std::min({w[0][k], w[1][k], w[2][k], w[3][k]}) > box_high[k / 2];
                    if (beside) continue;
                    normal(w[0], w[2], w[1], w[3], front);
                    if (front[1] >= 0 && !q.two_sided) continue;            // a ceiling
                    for (const auto& t : {std::array<int, 3>{0, 1, 2}, {0, 2, 3}, {0, 1, 3}, {1, 2, 3}}) {      // cut both ways: the higher one counts
                        Triangle o{};
                        std::memcpy(o.a, w[t[0]], 12), std::memcpy(o.b, w[t[1]], 12), std::memcpy(o.c, w[t[2]], 12);
                        o.area = cross(o.a, o.b, o.c);
                        normal(o.a, o.b, o.a, o.c, o.n);
                        const float length = std::sqrt(dot(o.n, o.n));
                        if (length < 1e-3f) continue;
                        for (float& n : o.n) n /= dot(o.n, front) < 0 ? -length : length;
                        const float to_eye[3] = {image.eye[0] - o.a[0], image.eye[1] - o.a[1], image.eye[2] - o.a[2]};
                        o.seen = q.two_sided || dot(o.n, to_eye) > 0;
                        ground.push_back(o);
                    }
                }
            }
            each_corner([&](const float* w, bool sheet) {
                if (kind == SceneKind::Rider && !sheet && w[1] < lowest - 10) return;       // the board, and the boots
                bool in = false;
                for (const Triangle& t : ground) {
                    if (std::fabs(t.area) < 1e-3f) continue;                        // upright
                    const float u = cross(w, t.b, t.c) / t.area, v = cross(t.a, w, t.c) / t.area;
                    if (u < -0.001f || v < -0.001f || u + v > 1.001f) continue;
                    const float under = w[1] - (u * t.a[1] + v * t.b[1] + (1 - u - v) * t.c[1]);
                    if (under > 0 && under * std::fabs(t.n[1]) <= kDeep) { in = true; break; }
                }
                if (!in) return;
                const float ray[3] = {image.eye[0] - w[0], image.eye[1] - w[1], image.eye[2] - w[2]};
                const float length = std::sqrt(dot(ray, ray)), z = dot(image.view.m[2], w) + image.view.m[2][3];
                if (length < 1 || z < 1) return;
                float out = 1e9f, last = 0;     // parts of the way to the eye: where the line first comes out, and its quad's other cut
                for (int again = 0; again < 2; ++again)
                    for (const Triangle& t : ground) {
                        const float facing = dot(t.n, ray);
                        if (!t.seen || facing <= 1e-4f * length) continue;
                        const float from[3] = {t.a[0] - w[0], t.a[1] - w[1], t.a[2] - w[2]}, at = dot(t.n, from) / facing;
                        if (at <= 0 || at * length > (again ? out * length + 3 : 2 * kReach)) continue;
                        const float p[3] = {w[0] + ray[0] * at, w[1] + ray[1] * at, w[2] + ray[2] * at};
                        const float* corners[3] = {t.a, t.b, t.c};
                        int inside = 0, outside = 0;
                        for (int k = 0; k < 3; ++k) {
                            float side[3];
                            normal(corners[k], corners[(k + 1) % 3], corners[k], p, side);
                            (dot(side, t.n) >= -0.01f ? inside : outside)++;
                        }
                        if (inside && outside) continue;
                        if (again) last = std::max(last, at);
                        else out = std::min(out, at);
                    }
                if (out < 1e9f) sunk = std::max(sunk, std::min(last * z + 0.5f, kReach));
            });
            float& result = kind == SceneKind::Rider ? image.sunk : image.shadow_sunk;
            result = std::max(result, sunk);
        }
}

// The game has sent all of an image: its matrices are put in the world's frame.
void frame_end(SH2Context& c, uint32_t) {
    if (c.cpu) return;
    SceneImage& image = *g.building;
    static const bool trace = std::getenv("SSS_SCENE_TRACE") != nullptr;
    if (trace) {                                // SSS_SCENE_TRACE=1: what each image sends, terrain or not
        std::unordered_map<uint32_t, int> by;
        for (const SceneModel& m : image.models) ++by[m.pdata];
        sat_note("trace: VB %llu terrain %d models %zu (%zu kinds) quads %zu sprites %zu skies %d centre %d,%d distance %.1f scene %u course %u refused %s",
                 (unsigned long long)sat_vblanks(), image.terrain, image.models.size(), by.size(), image.quads.size(), image.sprites.size(), g.skies,
                 (int16_t)ld16(c.gbr + 148), (int16_t)ld16(c.gbr + 150), fixed(c.gbr + 108), ld32(kScene), ld32(kCourse), g.refused ? g.refused : "-");
    }
    // The choice of course and rider (06019124 puts each model): no ground, the camera does not move
    image.menu = !image.terrain && image.sky && g.skies == 1 && !image.models.empty();
    if (!image.terrain && !image.menu) return;
    static const bool check = std::getenv("SSS_GL_CHECK") != nullptr;
    if (check && !g.again) check_queue(image, c.gbr);
    if (image.menu) {
        image.view = image.view_to_world = Matrix34{{{1, 0, 0, 0}, {0, 1, 0, 0}, {0, 0, 1, 0}}};
        image.distance = fixed(c.gbr + 108);
        image.farthest = 0;
        image.place = 0x4D454E55u ^ ld32(kScene) * 0x9E3779B1u;
        image.step = ld32(kStep);
        if ((int16_t)ld16(c.gbr + 148) != 176 || (int16_t)ld16(c.gbr + 150) != 112) g.refused = "a projection's centre";
        return;
    }
    image.view = kept(kView);
    image.view_to_world = inverse(image.view);
    for (int r = 0; r < 3; ++r) image.eye[r] = image.view_to_world.m[r][3];
    image.distance = fixed(c.gbr + 108);
    image.farthest = g_distance > 1 ? 0 : 1801;     // 0604DE24
    for (SceneModel& m : image.models) m.to_world = product(image.view_to_world, m.to_world);
    for (SceneSprite& s : image.sprites) {
        float w[3];
        for (int r = 0; r < 3; ++r) {
            const float* v = image.view_to_world.m[r];
            w[r] = v[0] * s.world[0] + v[1] * s.world[1] + v[2] * s.world[2] + v[3];
        }
        std::memcpy(s.world, w, sizeof w);
    }
    image.place = ld32(kScene) * 0x9E3779B1u ^ ld32(kCourse) * 0xC2B2AE3Du;
    image.step = ld32(kStep);
    if (g.skies > 1) g.refused = "two views in an image";
    if (!g.refused) {
        add_far(c.gbr, check);
        const auto start = std::chrono::steady_clock::now();
        measure_sunk(image);
        if (check) {
            static float total, most, sunk;
            static int images, in;
            const float spent = std::chrono::duration<float, std::micro>(std::chrono::steady_clock::now() - start).count();
            total += spent, most = std::max(most, spent), sunk = std::max(sunk, image.sunk), in += image.sunk > 0;
            if (++images % 100 == 0) sat_note("scene: riders in the ground in %d images of %d, by %.1f units at most; measured in %.0f us, %.0f at most", in, images, sunk, total / (float)images, most);
        }
    }
    if ((int16_t)ld16(c.gbr + 148) != 176 || (int16_t)ld16(c.gbr + 150) != 112) g.refused = "a projection's centre";
}

void begin() {
    g.refused = nullptr;
    g.riders = g.skies = 0;
    g.letters = 0;
    g.again = false;
    g.scenery.clear();
}

// It has waited for the display: the image is out, and the next begins.
void frame_shown(SH2Context& c, uint32_t) {
    if (c.cpu) return;
    SceneImage& image = *g.building;
    ++g.images;
    image.number = g.images;
    image.shown = sat_vblanks();
    const bool scene = image.terrain || image.menu;
    g.hold = !g.hold && g.again && scene && !g.refused && g.in_a_row >= 2;
    if (g.again && !g.hold && !g.refused) g.refused = "two views in an image";
    if (g.refused) g.last_refusal = g.refused, image.terrain = image.menu = false;
    if (g.hold) {
        g.building = std::make_shared<SceneImage>();
        begin();
        return;
    }
    g.in_a_row = scene && !g.refused ? g.in_a_row + 1 : 0;
    g.scenes += scene && !g.refused;
    if (g.to) image.steps = (uint32_t)std::clamp<uint64_t>(image.shown - g.to->shown, 1, 6);
    if (g.to) image.length = std::max(image.steps, std::min(g.to->steps, image.steps + 1));
    if (g.to && g.to->place == image.place && g.to->number + 1 == image.number) {
        const SceneImage& last = *g.to;
        float gap = 0;
        for (int r = 0; r < 3; ++r) gap += (image.eye[r] - last.eye[r]) * (image.eye[r] - last.eye[r]);
        image.way = std::sqrt(gap);
        image.still = image.step == last.step && image.way < 0.05f;
        if (last.still && !image.still && g.from && !g.from->still && g.from->way > 0) image.half = 1;
        if (image.still && last.half == 1) image.half = 2;
    }
    g.before = std::move(g.from);
    g.from = std::move(g.to);
    const size_t quads = image.quads.size(), models = image.models.size(), sprites = image.sprites.size();
    g.to = std::move(g.building);
    g.building = std::make_shared<SceneImage>();
    g.building->quads.reserve(quads + 256);
    g.building->models.reserve(models + 16);
    g.building->sprites.reserve(sprites + 16);
    begin();
}

// VDP1 is about to draw its list. What the game shows over the scene is all that comes after the second window.
void vdp1_list() {
    if (g.hold) return;                         // of an image that is not shown
    auto word = [](uint32_t a) { a &= 0x7FFFE; return (uint16_t)(g_vdp1_vram[a] << 8 | g_vdp1_vram[a + 1]); };
    auto coordinate = [&](uint32_t a) { return (float)((int32_t)((uint32_t)word(a) << 19) >> 19); };
    std::swap(g.lists[0], g.lists[1]);
    Held::List& list = g.lists[0];
    list.image = g.to ? g.to->number : 0;       // the list made from the queue of the last image closed
    list.flats.clear();
    list.refused = nullptr;
    int windows = 0;
    size_t gauges = 0;
    // The choice of course and rider has no second window: its titles, names, picture and cursor are sprites among the models'
    // faces, all with user clipping on (CMDPMOD bit 10), which the faces and the sprite that clears the screen do not have.
    // They are drawn over the scene here; the cursor's right half is two distorted sprites, mirrored.
    const bool menu = g.to && g.to->menu;
    float local_x = 0, local_y = 0;
    uint32_t a = 0, back = 0;
    for (int guard = 0; guard < 4000; ++guard) {
        const uint16_t ctrl = word(a);
        if (ctrl & 0x8000) break;
        const int jump = ctrl >> 12 & 7, what = ctrl & 15;
        static const bool trace = std::getenv("SSS_SCENE_TRACE") != nullptr;
        if (trace && g.to && g.to->menu && !(jump & 4))
            sat_note("trace:   vdp1 %05X what %X windows %d mode %04X colour %04X texture %05X size %04X at %d,%d %d,%d", a, what, windows, word(a + 4), word(a + 6),
                     (uint32_t)word(a + 8) * 8, word(a + 10), (int)coordinate(a + 12), (int)coordinate(a + 14), (int)coordinate(a + 16), (int)coordinate(a + 18));
        if (!(jump & 4)) {
            if (what == 0x8 || what == 0xB) ++windows;
            else if (what == 0xA) local_x = coordinate(a + 12), local_y = coordinate(a + 14);
            else if ((windows >= 2 && what <= 7) || (menu && windows == 1 && what <= 2 && word(a + 4) & 0x0400)) {
                SceneFlat f{};
                f.mode = word(a + 4);
                f.colour = word(a + 6);
                f.texture = (uint32_t)word(a + 8) * 8;
                const uint16_t size = word(a + 10);
                if (what < 4) f.w = (uint16_t)((size >> 8 & 0x3F) * 8), f.h = size & 0xFF;
                if (what > 4) list.refused = "a line over the scene";
                else if (f.mode & 0x8004 || (f.mode & 3) == 2) list.refused = "a colour calculation over the scene";
                float x[4], y[4];
                for (uint32_t i = 0; i < 4; ++i) x[i] = coordinate(a + 12 + i * 4) + local_x, y[i] = coordinate(a + 14 + i * 4) + local_y;
                const bool square = what < 2;
                if (what == 0) x[1] = x[2] = x[0] + f.w - 1, x[3] = x[0], y[1] = y[0], y[2] = y[3] = y[0] + f.h - 1;
                if (what == 1) {
                    const int zoom = ctrl >> 8 & 15;
                    float x0 = x[0], y0 = y[0], x1 = x[2], y1 = y[2];
                    if (zoom) {
                        const float w = coordinate(a + 16), h = coordinate(a + 18);
                        x1 = x0 + w, y1 = y0 + h;
                        if ((zoom & 3) == 2) x0 -= std::trunc(w / 2), x1 = x0 + w;
                        if ((zoom & 3) == 3) x1 = x0, x0 -= w;
                        if ((zoom >> 2 & 3) == 2) y0 -= std::trunc(h / 2), y1 = y0 + h;
                        if ((zoom >> 2 & 3) == 3) y1 = y0, y0 -= h;
                    }
                    x[0] = x[3] = x0, x[1] = x[2] = x1, y[0] = y[1] = y0, y[2] = y[3] = y1;
                }
                // Corners are the dots drawn, both ends included: the shape reaches half a dot further on each side
                const float mx = (x[0] + x[1] + x[2] + x[3]) / 4, my = (y[0] + y[1] + y[2] + y[3]) / 4;
                for (int i = 0; i < 4; ++i) {
                    const float ex = square ? (i == 1 || i == 2 ? 1.0f : -1.0f) * (x[1] >= x[0] ? 1.0f : -1.0f) : (float)((x[i] > mx) - (x[i] < mx));
                    const float ey = square ? (i >= 2 ? 1.0f : -1.0f) * (y[2] >= y[1] ? 1.0f : -1.0f) : (float)((y[i] > my) - (y[i] < my));
                    f.at[i] = {x[i] + 0.5f + ex / 2, y[i] + 0.5f + ey / 2, i == 1 || i == 2 ? 1.0f : 0.0f, i >= 2 ? 1.0f : 0.0f};
                    if (ctrl & 0x10) f.at[i].u = 1 - f.at[i].u;
                    if (ctrl & 0x20) f.at[i].v = 1 - f.at[i].v;
                }
                if (g.to && square)
                    for (const SceneLetter& l : g.to->gauges)
                        f.gauge |= l.texture == f.texture && std::fabs(l.x - mx) <= 2 && std::fabs(l.y - my) <= 2;
                gauges += f.gauge;
                if (what >= 4 || (f.w && f.h)) list.flats.push_back(f);
            }
        }
        switch (jump & 3) {
        case 0: a += 0x20; break;
        case 1: a = (uint32_t)word(a + 2) * 8; break;
        case 2: back = a + 0x20; a = (uint32_t)word(a + 2) * 8; break;
        case 3: a = back; break;
        }
        a &= 0x7FFFF;
    }
    static const bool check = std::getenv("SSS_GL_CHECK") != nullptr;
    if (check && g.to && !g.to->gauges.empty()) {
        static uint64_t lists, letters, found;
        ++lists, letters += g.to->gauges.size(), found += gauges;
        if (lists % 100 == 0) sat_note("scene: times and points: %llu lists, %llu letters sent, %llu found", (unsigned long long)lists, (unsigned long long)letters, (unsigned long long)found);
    }
}

const bool g_hooked = [] {
    const char* renderer = std::getenv("SSS_RENDERER");     // "sdl" and "soft" show the game's own picture
    if (renderer && (!std::strcmp(renderer, "sdl") || !std::strcmp(renderer, "soft"))) return false;
    sh2_hook_add(kPutModel, put_model);
    sh2_hook_add(kPutTerrain, put_model);
    sh2_hook_add(kPutSprite, put_sprite);
    sh2_hook_add(kFrameEnd, frame_end);
    sh2_hook_add(kFrameShown, frame_shown);
    sh2_hook_add(kSkyScroll, sky_scroll);
    sh2_hook_add(kSkyTurn, sky_turn);
    sh2_hook_add(kRider, rider);
    sh2_hook_add(kDrawView, view_begins);
    sh2_hook_add(kText, put_text);
    sh2_hook_add(kPutFlat, put_flat);
    g_vdp1_list = vdp1_list;
    return true;
}();

}  // namespace

void scene_detail(bool on) { g_detail = on; }
void scene_relief(bool on) { g_relief = on; }
void scene_distance(int times) { g_distance = std::clamp(times, 1, 4); }

bool scene_view(SceneView& out) {
    if (!g.to || !g.from || g.in_a_row < 2) return false;
    const bool joined = g.from->place == g.to->place && g.from->number + 1 == g.to->number;
    out.from = joined ? g.from : g.to;
    out.to = g.to;
    out.before = joined && g.to->half == 2 ? g.before : nullptr;
    const uint64_t now = sat_vblanks();
    const uint64_t gone = now > g.to->shown ? now - g.to->shown - 1 : 0;
    out.part = joined ? std::min((float)gone / (float)g.to->length, 1.0f) : 0;
    const Held::List& list = g.lists[g.lists[0].image > out.from->number];
    if (list.refused) { g.last_refusal = list.refused; return false; }
    out.flats = list.flats;
    return true;
}

uint64_t scene_count(const char** fallback) {
    if (fallback) *fallback = g.last_refusal;
    return g.scenes;
}
