// Steep Slope Sliders PC: what the game asks its 3D library to draw, taken before projection (DESIGN.md 3 and 4).
//
// scene_capture.cpp fills it from hooks in the recompiled code, on the machine's thread; nothing here is written
// back to the game. An image is one step of the game (30 a second as a rule), closed when it waits for the display.
#pragma once
#include <cstdint>
#include <memory>
#include <vector>

struct Matrix34 { float m[3][4]; };             // object to view (or view to world): rows, translation last

struct SceneQuad {                              // corners A B C D, the texture's (0,0) (1,0) (1,1) (0,1)
    float p[4][3];                              // the model's own space
    float bend[4][3];                           // rounder riders: how far the middles of AB, BC, CD and DA leave the straight side
    uint32_t normal[4];                         // snow relief: the ground's, at its corners: 10 bits each for x, y and z, and bit 30; 0: none
    uint32_t texture;                           // byte address in VDP1's memory
    uint16_t w, h;                              // 0: no texture, `colour` as it is
    uint16_t colour, mode;                      // CMDCOLR, CMDPMOD
    uint8_t flip, two_sided, sort, spare;       // flip: 1 horizontal, 2 vertical; sort: 1 nearest corner, 2 farthest, 3 mean, 0 as the one before
};

enum class SceneKind : uint8_t { Terrain, Object, Shadow, Rider };

struct SceneModel {
    SceneKind kind;
    uint8_t actor;                              // which rider, from 0
    uint16_t occurrence;                        // rank among this image's models with the same kind, actor and key
    uint32_t key;                               // what tells it from the others: PDATA's address, the scenery node's beyond the game's distance, the rank of a rider's part
    uint32_t pdata;
    uint32_t first, count;                      // its quads
    float fog;                                  // terrain, and scenery beyond the game's distance: its blend towards the line colour, 0 to 31; below 0: VDP2's registers have it
    Matrix34 to_world;
    bool sheet;                                 // a rider's part without thickness
    bool bends;                                 // its corners move from one image to the next, not only its place
};

struct SceneSprite {                            // a flake or a spray of snow: faces the screen, centred
    float world[3], size;                       // size: of a texel
    uint32_t texture, key;                      // key: the caller and its rank
    uint16_t w, h, colour, mode;
    uint32_t age;                               // a puff's: lower than before, it is another one in the same slot
};

struct SceneLetter { float x, y; uint32_t texture; };    // of the race's times and points: its middle, dots of the 352 x 224 screen

struct SceneImage {
    uint64_t number = 0, shown = 0;             // shown: the VBlank it was closed at
    uint32_t steps = 2;                         // VBlanks since the image before
    uint32_t length = 2;                        // how long the next one is expected to take: the longer of the last two, or one more than the last
    uint32_t step = 0;                          // the game's count of steps
    bool still = false;                         // the same step as the image before
    int half = 0;                               // slow motion, one step in two images: 1: the step's image, 2: the still one after it
    float way = 0;                              // the camera's since the image before
    uint32_t place = 0;                         // changes with the scene or the course: never interpolated across; cuts are told by the camera's jump
    float distance = 176;                       // the projection's, in dots; the centre is (176, 112)
    int farthest = 0;                           // the last depth at which the game keeps a quad; 0: all are drawn
    Matrix34 view{}, view_to_world{};
    float eye[3]{};
    float sky_x = 0, sky_y = 0, sky_angle = 0;  // dots, dots, radians
    bool sky = false, terrain = false;
    bool menu = false;                          // models and a sky, no ground: the choice of course and rider; the game's matrices are already to view
    float sunk = 0, shadow_sunk = 0;            // how much nearer riders and shadows must be for the ground they are in not to hide them
    std::vector<SceneQuad> quads;
    std::vector<SceneModel> models;
    std::vector<SceneSprite> sprites;
    std::vector<SceneLetter> gauges;
};

struct SceneDot { float x, y, u, v; };
struct SceneFlat {                              // a VDP1 command of the second window: what the game shows over the scene
    SceneDot at[4];                             // dots of the 352 x 224 screen, texels
    uint32_t texture;
    uint16_t w, h, colour, mode;
    bool gauge;                                 // the race's times and points: they keep to the left side of a wide screen
};

struct SceneView {                              // what to show at this VBlank
    std::shared_ptr<const SceneImage> from, to, before;   // before: the image before `from`, in slow motion
    float part = 0;                             // the way from one to the other
    std::vector<SceneFlat> flats;
};

// On the machine's thread, once a VBlank. False: no 3D scene, or something in it this does not draw.
bool scene_view(SceneView& out);
uint64_t scene_count(const char** fallback);    // images with a scene so far, and why the last one without was refused

// How far terrain and scenery are drawn, against the game's own 1240 units or so, where its fog is at its thickest; the
// fog stretches with it. 1: what the game sends and nothing more; 4: the whole course, the fog twelve times as far.
void scene_distance(int times);

// Rounder riders: their faces are curved. Off: the game's own.
void scene_detail(bool on);

// Snow relief: the ground gets a light from the side and a fine grain. Off: its textures alone.
void scene_relief(bool on);

constexpr int kSceneWidth = 352, kSceneHeight = 224;
