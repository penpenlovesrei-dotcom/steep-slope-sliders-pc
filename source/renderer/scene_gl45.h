// Steep Slope Sliders PC: the 3D scene drawn by the graphics card at the window's size (DESIGN.md 7 and 8).
#pragma once
#include "scene.h"
#include <cstddef>
#include <cstdint>
#include <vector>

struct SceneOptions {
    bool wide = true;                           // as wide as the window, up to 21:9; false: 4:3
    bool smooth = true;                         // textures filtered; false: their dots, with clean edges
    bool interpolate = true;                    // images in between the game's own
    int samples = 4;                            // for the edges
};

// How far, in dots of the 352 x 224 screen, the corners of image `middle` are from where drawing it in between the two
// around it would put them; one value a model seen, for terrain and riders. Empty: the camera has cut.
struct SceneError { std::vector<float> terrain, riders, menu; };    // menu: every model of a choice of course or rider
SceneError scene_error(const SceneImage& before, const SceneImage& middle, const SceneImage& after);

class SceneGl45 {
public:
    bool open();
    // The texture with the picture, w x h, its bottom line first. `vdp1`: VDP1's memory; the three others: Vdp2Gl45's.
    unsigned draw(const SceneView& view, const uint8_t* vdp1, unsigned memory, unsigned setup, unsigned sky, int w, int h, const SceneOptions& options);
    size_t quads() const { return drawn_; }     // of the last picture

private:
    struct Quad {                               // the shader's
        float p[4][3], u[4], v[4];
        uint32_t texture, size, colour, mode, kind;
        float fog, nearer, bend[4][3];
        uint32_t normal[4];
    };
    struct Globals {
        float scale_x, scale_y, near_z, wide;
        float sky_x, sky_y, sky_cos, sky_sin;
        int32_t smooth_textures, width, height, spare;
        float to_world[3][4];                   // from the view; the place is kept within a tile of the relief
        struct { float x, y, z, half; } cast[2];        // the riders' shadows: the middle of each from the eye, the height it falls from being y, its half side; 0: none
    };
    struct Range { size_t first, count; };
    struct Caster { const SceneModel* model; Matrix34 world; };

    void target(int w, int h, int samples);
    // Everything goes from a to b by `part`; the way the camera looks, from c to d by `turn`
    struct Blend { const SceneImage &a, &b; float part; const SceneImage &c, &d; float turn; };
    void gather(const Blend& blend, const std::vector<SceneFlat>& flats, const SceneOptions& options, float half_width);
    void model(const SceneQuad* quads, const SceneQuad* later, float part, size_t count, const Matrix34& to_view, float fog, uint32_t kind, float margin, float half_width, float focal, bool all_thin);
    int farthest_ = 0;
    bool flat_ = false;                         // SSS_SCENE_FLAT: textures without perspective
    void range(Range r, int side, float closer = 0);    // side: pieces along a quad's side; closer: units towards the eye, for depth only
    void cast(const SceneImage& image);         // the riders seen from above, for their shadows
    void over_ground(Range r, int side, float closer);  // brought closer where the ground is what is seen, and not before scenery

    unsigned program_ = 0, plain_program_ = 0, sky_program_ = 0;
    unsigned relief_ = 0;                       // the snow's grain: two slopes and a height
    Matrix34 camera_{};
    unsigned shadow_map_ = 0, shadow_framebuffer_ = 0;  // two squares, one a rider
    std::vector<Caster> casters_;
    Range cast_[2]{};
    double cast_at_[2][4]{};
    unsigned quads_ = 0, globals_ = 0, vdp1_ = 0;
    size_t room_ = 0, drawn_ = 0;
    unsigned colour_ = 0, depth_ = 0, framebuffer_ = 0, resolved_ = 0, resolve_ = 0;
    int w_ = 0, h_ = 0, samples_ = 0;
    std::vector<uint8_t> last_vdp1_;
    std::vector<Quad> list_, plain_list_;
    float sunk_ = 0, shadow_sunk_ = 0;
    bool shaded_ = false;                       // what is drawn gets the riders' shadows
    bool split_ = false;                        // parallelograms go to plain_list_
    std::vector<int> keys_;
    Range ground_{}, plain_ground_{}, objects_{}, plain_objects_{}, shadow_{}, riders_{}, ghosts_{}, snow_{}, flats_{};
};
