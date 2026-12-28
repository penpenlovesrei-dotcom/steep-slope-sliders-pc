// Steep Slope Sliders PC: the window's picture shown with OpenGL 4.5, from a thread of its own.
//
// The machine hands over each picture and goes on: show() copies it into a mailbox that keeps the latest only, and the
// display thread uploads, draws and waits for the screen's refresh. A slow display skips pictures and never slows the
// game. The context is made on the window's thread, then given to the display thread through WGL itself, since SDL
// keeps SDL_GL_MakeCurrent and SDL_GL_SwapWindow to the window's thread.
//
// VDP2's picture is composed there too when vdp2_gl45.h takes it; otherwise the runtime hands over its own. On a
// course, the scene is drawn anew at the window's size (scene_gl45.h) from what scene_capture.cpp took.
//
// SSS_RENDERER: sdl: SDL's renderer; soft: this one, with the pictures composed by the runtime; 2d: the game's own
// picture always. SSS_SCENE_SHOT=N,N and
// SSS_SCENE_SIZE=WxH: the pictures of these VBlanks, saved in the run's folder.
// SSS_GL_CHECK=1 in the environment: a debug context, and each picture read back and compared with the runtime's
// own.
#include "gl45.h"
#include "host_gpu.h"
#include "saturn.h"
#include "scene_gl45.h"
#include "vdp2_gl45.h"
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdlib>
#include <cstring>
#include <future>
#include <mutex>
#include <string>
#include <thread>
#include <utility>
#include <vector>
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>

namespace {

const char* const kVertex = R"(#version 450 core
out vec2 at;
void main() {
    vec2 p = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2.0;
    at = vec2(p.x, 1.0 - p.y);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
})";

// Dots with straight edges a screen pixel wide, whatever the scale: linear filtering squeezed around the seams.
const char* const kPicture = R"(#version 450 core
layout(binding = 0) uniform sampler2D picture;
in vec2 at;
out vec4 colour;
void main() {
    vec2 size = vec2(textureSize(picture, 0)), p = at * size, seam = floor(p + 0.5);
    p = seam + clamp((p - seam) / max(fwidth(p), 1e-6), -0.5, 0.5);
    colour = vec4(texture(picture, p / size).rgb, 1.0);
})";

const char* const kScene = R"(#version 450 core
layout(binding = 0) uniform sampler2D picture;
in vec2 at;
out vec4 colour;
void main() { colour = vec4(texture(picture, vec2(at.x, 1.0 - at.y)).rgb, 1.0); })";

const char* const kOverlay = R"(#version 450 core
layout(binding = 0) uniform sampler2D picture;
in vec2 at;
out vec4 colour;
void main() { colour = texture(picture, at); })";

struct Packet {
    enum { Again, Pixels, Captured, Scene } kind = Again;       // Again: the last picture
    Frame frame;                                // Captured: the runtime's own, to check, or empty
    Vdp2Capture vdp2;
    SceneView scene;
    SceneOptions options;
    std::vector<uint8_t> vdp1;                  // with a scene: its textures
    std::string save;                           // the picture goes there too, save_w x save_h
    int save_w = 0, save_h = 0;
    SDL_FRect dst{};
    int out_w = 0, out_h = 0;
    std::vector<uint32_t> over;                 // empty: none
    SDL_Rect over_at{};
    std::chrono::steady_clock::time_point made{};   // when the machine handed it over
    float refresh = 0;                          // the screen's, in Hz
};

struct Texture {
    GLuint id = 0;
    int w = 0, h = 0;
    void put(const uint32_t* px, int width, int height, GLint filter) {
        if (width != w || height != h) {
            if (id) glDeleteTextures(1, &id);
            sss_glCreateTextures(GL_TEXTURE_2D, 1, &id);
            sss_glTextureStorage2D(id, 1, GL_RGBA8, width, height);
            for (GLenum side : {GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T}) sss_glTextureParameteri(id, side, GL_CLAMP_TO_EDGE);
            for (GLenum side : {GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER}) sss_glTextureParameteri(id, side, filter);
            w = width, h = height;
        }
        sss_glTextureSubImage2D(id, 0, 0, 0, w, h, GL_BGRA, GL_UNSIGNED_INT_8_8_8_8_REV, px);
    }
};

class PresentGl45 final : public HostGpu {
public:
    SDL_WindowFlags window_flags() override {
        check_ = std::getenv("SSS_GL_CHECK") != nullptr;
        if (const char* size = std::getenv("SSS_SCENE_SIZE"))
            if (std::sscanf(size, "%dx%d", &shot_w_, &shot_h_) != 2 || shot_w_ < 16 || shot_h_ < 16 || shot_w_ > 8192 || shot_h_ > 8192) shot_w_ = 1920, shot_h_ = 1080;
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 4);
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 5);
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, SDL_GL_CONTEXT_PROFILE_CORE);
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_FLAGS, check_ ? SDL_GL_CONTEXT_DEBUG_FLAG : 0);
        SDL_GL_SetAttribute(SDL_GL_DEPTH_SIZE, 0);
        return SDL_WINDOW_OPENGL;
    }

    bool open(SDL_Window* win) override {
        win_ = win;
        SDL_GLContext context = SDL_GL_CreateContext(win);
        if (!context) { sat_note("OpenGL 4.5: %s", SDL_GetError()); return false; }
        dc_ = wglGetCurrentDC();
        gl_ = wglGetCurrentContext();
        const char* missing = gl45_load();
        if (missing) sat_note("OpenGL 4.5: the driver has no %s", missing);
        else sat_note("OpenGL: %s, %s", (const char*)glGetString(GL_RENDERER), (const char*)glGetString(GL_VERSION));
        SDL_GL_MakeCurrent(win, nullptr);
        // Other programs at work must not make the game late: its sound would have gaps
        SetPriorityClass(GetCurrentProcess(), ABOVE_NORMAL_PRIORITY_CLASS);
        if (!missing) {
            std::promise<bool> ready;
            auto opened = ready.get_future();
            thread_ = std::thread([this, &ready] { run(ready); });
            if (opened.get()) return true;
            thread_.join();
        }
        SDL_GL_DestroyContext(context);
        return false;
    }

    void scene(const Scene& s) override {
        native_ = can_native_ && s.native;
        options_.wide = s.wide, options_.smooth = s.smooth, options_.interpolate = s.interpolate;
        scene_distance(s.distance);
        scene_detail(s.detail);
        scene_relief(s.relief);
    }

    bool compose(Frame& f) override {
        if (!compose_ || !vdp2_capture(spare_.vdp2)) { ++by_runtime_; return false; }
        ++by_card_;
        scene_ = native_ && scene_view(spare_.scene) && only_sky(spare_.vdp2.setup);
        if (scene_) {
            ++scenes_;
            if (check_) check_between(spare_.scene.to);
            spare_.vdp1.assign(g_vdp1_vram, g_vdp1_vram + sizeof g_vdp1_vram);
            spare_.options = options_;
        }
        if (check_ && !scene_) vdp2_compose(spare_.frame);
        if (scene_ && !shots_.empty() && ("," + shots_ + ",").find("," + std::to_string(sat_vblanks()) + ",") != std::string::npos) save_shot();
        f.w = spare_.vdp2.setup.width;
        f.h = spare_.vdp2.setup.height;
        f.px.clear();
        return true;
    }

    void show(const Frame* f, SDL_FRect dst, int out_w, int out_h, const HostOverlay* over) override {
        spare_.kind = !f ? Packet::Again : !f->px.empty() ? Packet::Pixels : scene_ ? Packet::Scene : Packet::Captured;
        if (spare_.kind == Packet::Pixels) spare_.frame = *f;
        spare_.save.clear();
        spare_.dst = dst;
        spare_.out_w = out_w;
        spare_.out_h = out_h;
        spare_.over.clear();
        spare_.made = std::chrono::steady_clock::now();
        const SDL_DisplayMode* mode = SDL_GetCurrentDisplayMode(SDL_GetDisplayForWindow(win_));
        spare_.refresh = mode ? mode->refresh_rate : 0;
        if (over) {
            const SDL_Rect at = spare_.over_at = over->area;
            spare_.over.resize((size_t)at.w * at.h);
            for (int y = 0; y < at.h; ++y) std::memcpy(&spare_.over[(size_t)y * at.w], over->px + (size_t)y * over->stride, (size_t)at.w * 4);
        }
        {
            std::lock_guard lock(mutex_);
            if (waiting_ && f) ++skipped_;
            if (waiting_ && !f) {               // the picture in the box has not been shown: it stays
                box_.dst = dst, box_.out_w = out_w, box_.out_h = out_h;
                std::swap(box_.over, spare_.over), box_.over_at = spare_.over_at;
            } else std::swap(spare_, box_);
            waiting_ = true;
            SetEvent(wake_);                    // under the lock: the display thread resets it with the box it takes
        }
    }

    uint64_t pictures() const override { return pictures_; }

    void close() override {
        if (!thread_.joinable()) return;
        { std::lock_guard lock(mutex_); quit_ = true; }
        SetEvent(wake_);
        thread_.join();
        std::fprintf(stderr, "  OpenGL: %llu pictures shown, %llu skipped, %llu errors", (unsigned long long)shown_,
                     (unsigned long long)skipped_, (unsigned long long)errors_);
        std::fprintf(stderr, "; composed: %llu by the card, %llu by the processor", (unsigned long long)by_card_, (unsigned long long)by_runtime_);
        const char* why = "";
        const uint64_t images = scene_count(&why);
        std::fprintf(stderr, "; 3D scene: %llu pictures of %llu images%s%s", (unsigned long long)scenes_, (unsigned long long)images,
                     *why ? ", last refused for " : "", why);
        if (timed_) std::fprintf(stderr, ", %.1f ms each on the card, %.1f at most", (double)time_sum_ / 1e6 / (double)timed_, (double)time_most_ / 1e6);
        if (check_) std::fprintf(stderr, "; read back: %llu pictures, %llu different", (unsigned long long)checked_, (unsigned long long)different_);
        if (shown_) std::fprintf(stderr, "; screen %.2f Hz, swap %.1f ms on average, %.1f at most, drawing %.1f ms, %.1f at most, %llu in between", refresh_, (double)swap_sum_ / 1e3 / (double)shown_,
                                 (double)swap_most_ / 1e3, (double)draw_sum_ / 1e3 / (double)shown_, (double)draw_most_ / 1e3, (unsigned long long)between_);
        if (held_[1] + held_[2] + held_[3] + held_[4])
            std::fprintf(stderr, "; 3D pictures held 1 draw: %llu, 2: %llu, 3: %llu, more: %llu", (unsigned long long)held_[1], (unsigned long long)held_[2],
                         (unsigned long long)held_[3], (unsigned long long)held_[4]);
        std::fprintf(stderr, "\n");
        for (auto [name, all] : {std::pair<const char*, std::vector<float>*>{"terrain", &terrain_error_}, {"riders", &rider_error_}, {"menu", &menu_error_}}) {
            if (all->empty()) continue;
            std::sort(all->begin(), all->end());
            std::fprintf(stderr, "  in between: %s: %zu models, off by %.2f dots (median), %.2f (95%%), %.2f (99%%), %.2f (most); %llu cuts\n", name, all->size(),
                         (*all)[all->size() / 2], (*all)[all->size() * 95 / 100], (*all)[all->size() * 99 / 100], all->back(), (unsigned long long)cuts_);
        }
    }

private:
    // The scene stands for the sprites and RBG0; with another layer shown, the game's own picture is
    static bool only_sky(const Vdp2Setup& u) {
        for (int n = 1; n < 5; ++n) if (u.layer[n].on) return false;
        return true;
    }

    void save_shot() {                          // waits for the display thread before and after, so that none is skipped
        auto idle = [this] {
            for (;;) {
                { std::lock_guard lock(mutex_); if (!waiting_ && !busy_) return; }
                Sleep(1);
            }
        };
        spare_.kind = Packet::Scene;
        spare_.save = g_cfg.out + "/scene-" + std::to_string(sat_vblanks()) + ".png";
        spare_.save_w = shot_w_, spare_.save_h = shot_h_;
        idle();
        const Packet copy = spare_;
        { std::lock_guard lock(mutex_); std::swap(spare_, box_); waiting_ = true; }
        SetEvent(wake_);
        idle();
        spare_ = copy;
        spare_.save.clear();
    }

    // SSS_GL_CHECK=1: each image guessed from the two around it, a way twice as long as the one really filled
    void check_between(const std::shared_ptr<const SceneImage>& image) {
        if (last_ && last_->number == image->number) return;
        if (older_ && last_ && older_->number + 2 == image->number && older_->place == image->place && last_->place == image->place) {
            const SceneError e = scene_error(*older_, *last_, *image);
            if (e.terrain.empty() && e.riders.empty() && e.menu.empty()) ++cuts_;
            terrain_error_.insert(terrain_error_.end(), e.terrain.begin(), e.terrain.end());
            rider_error_.insert(rider_error_.end(), e.riders.begin(), e.riders.end());
            menu_error_.insert(menu_error_.end(), e.menu.begin(), e.menu.end());
            static const bool trace = std::getenv("SSS_SCENE_TRACE") != nullptr;
            if (trace && !e.menu.empty()) sat_note("trace: in between at %llu: menu off by %.2f at most", (unsigned long long)image->shown, *std::max_element(e.menu.begin(), e.menu.end()));
        }
        older_ = std::exchange(last_, image);
    }

    static void APIENTRY on_message(GLenum, GLenum type, GLuint, GLenum, GLsizei, const GLchar* text, const void* self) {
        if (type != GL_DEBUG_TYPE_ERROR) return;
        if (++((PresentGl45*)self)->errors_ <= 10) sat_note("OpenGL: %s", text);
    }

    void run(std::promise<bool>& ready) {
        if (!wglMakeCurrent(dc_, gl_)) {
            sat_note("OpenGL 4.5: the display thread cannot take the context (error %lu)", GetLastError());
            ready.set_value(false);
            return;
        }
        if (check_) {
            glEnable(GL_DEBUG_OUTPUT);
            glEnable(GL_DEBUG_OUTPUT_SYNCHRONOUS);
            sss_glDebugMessageCallback(on_message, this);
        }
        picture_program_ = gl45_program(kVertex, kPicture);
        overlay_program_ = gl45_program(kVertex, kOverlay);
        scene_program_ = gl45_program(kVertex, kScene);
        GLuint vertices = 0;
        sss_glCreateVertexArrays(1, &vertices);
        sss_glBindVertexArray(vertices);
        if (auto interval = (BOOL(WINAPI*)(int))SDL_GL_GetProcAddress("wglSwapIntervalEXT")) interval(1);
        const bool ok = picture_program_ && overlay_program_ && scene_program_ && vdp2_.open() && scene_gl_.open();
        sss_glGenQueries(4, queries_);
        if (!ok) wglMakeCurrent(nullptr, nullptr);
        ready.set_value(ok);                    // `ready` is gone from here on
        if (!ok) return;
        Packet now;
        float drawn = -1;                       // the part of the scene's last picture
        auto swapped = std::chrono::steady_clock::now();
        for (;;) {
            // On a screen faster than the machine's 60 VBlanks, the scene goes on towards the next VBlank's picture at each
            // refresh, by the clock; otherwise a picture is drawn when the machine hands one over. Windows' own event and
            // timer: a timed wait of the C++ library wakes at the system clock's 15.6 ms steps, and pictures were lost.
            const bool more = now.kind == Packet::Scene && now.save.empty() && part_at(now, 1.0f) > drawn;
            if (more) {
                const auto left = swapped + std::chrono::nanoseconds((int64_t)(0.5e9 / now.refresh)) - std::chrono::steady_clock::now();
                if (left > std::chrono::microseconds(100)) {
                    LARGE_INTEGER due;
                    due.QuadPart = -(LONGLONG)(std::chrono::duration_cast<std::chrono::nanoseconds>(left).count() / 100);
                    SetWaitableTimer(timer_, &due, 0, nullptr, nullptr, FALSE);
                    const HANDLE both[2] = {wake_, timer_};
                    WaitForMultipleObjects(2, both, FALSE, INFINITE);
                    CancelWaitableTimer(timer_);
                }
            } else WaitForSingleObject(wake_, INFINITE);
            {
                std::unique_lock lock(mutex_);
                if (quit_) break;
                if (waiting_) {
                    if (box_.kind == Packet::Again && now.kind == Packet::Scene && box_.save.empty()) {     // the scene goes on
                        now.dst = box_.dst, now.out_w = box_.out_w, now.out_h = box_.out_h, now.over_at = box_.over_at;
                        std::swap(now.over, box_.over);
                    } else std::swap(now, box_), drawn = -1;
                    waiting_ = false;
                    ResetEvent(wake_);              // a timer's wake may have left it set for the packet just taken
                } else if (!more) continue;
                else ++between_;
                busy_ = true;
            }
            if (now.save.empty()) {
                const float base = now.scene.part, gone = std::chrono::duration<float>(std::chrono::steady_clock::now() - now.made).count() * kVblanks;
                if (now.kind == Packet::Scene) now.scene.part = drawn = part_at(now, std::min(gone, 1.0f));
                const auto began = std::chrono::steady_clock::now();
                draw(now);
                const auto before = std::chrono::steady_clock::now();
                const uint64_t drew = (uint64_t)std::chrono::duration_cast<std::chrono::microseconds>(before - began).count();
                draw_sum_ += drew, draw_most_ = std::max(draw_most_, drew);
                SwapBuffers(dc_);
                // One picture in hand at most: the driver would keep up to three, and the pad's effect would show that much later
                if (fence_) sss_glClientWaitSync(fence_, GL_SYNC_FLUSH_COMMANDS_BIT, 100000000), sss_glDeleteSync(fence_);
                fence_ = sss_glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0);
                swapped = std::chrono::steady_clock::now();
                const uint64_t waited = (uint64_t)std::chrono::duration_cast<std::chrono::microseconds>(swapped - before).count();
                swap_sum_ += waited, swap_most_ = std::max(swap_most_, waited), refresh_ = now.refresh;
                ++shown_;
                count(now);
                now.scene.part = base;
            } else save(now);
            { std::lock_guard lock(mutex_); busy_ = false; }
            for (GLenum e; (e = glGetError()) != GL_NO_ERROR;)
                if (++errors_ <= 10) sat_note("OpenGL: error %04X", e);
        }
        wglMakeCurrent(nullptr, nullptr);
    }

    // The scene's part `gone` VBlanks after the packet's, never past the next VBlank's: where it holds, the next packet takes over
    static float part_at(const Packet& p, float gone) {
        if (p.kind != Packet::Scene || !p.options.interpolate || p.refresh < 90 || !p.scene.to || p.scene.from == p.scene.to) return p.scene.part;
        return std::min(p.scene.part + gone / (float)std::max<uint32_t>(p.scene.to->length, 1), 1.0f);
    }

    // The counter's pictures: the game repeats one for several VBlanks when nothing is drawn in between
    void count(const Packet& p) {
        if (p.kind == Packet::Scene) {
            const SceneView& s = p.scene;
            const float part = p.options.interpolate ? s.part : 0;
            const std::pair<uint64_t, float> now = part >= 1 ? std::pair(s.to->number, 0.0f) : std::pair(s.from->number, part);
            pictures_ += now != counted_;
            if (now != counted_) ++held_[std::min<uint32_t>(held_run_, 4)], held_run_ = 1;
            else ++held_run_;
            counted_ = now;
        } else if (p.kind == Packet::Captured) {
            pictures_ += vdp2_.drawn() != counted_flat_;
            counted_flat_ = vdp2_.drawn();
        } else if (p.kind == Packet::Pixels && p.frame.px != counted_px_) {
            ++pictures_;
            counted_px_ = p.frame.px;
        }
    }

    void save(const Packet& p) {
        vdp2_.upload(p.vdp2, false);
        const GLuint sky = vdp2_.sky();
        const GLuint id = scene_gl_.draw(p.scene, p.vdp1.data(), vdp2_.memory(), vdp2_.setup(), sky, p.save_w, p.save_h, p.options);
        Frame f;
        f.w = p.save_w, f.h = p.save_h;
        std::vector<uint32_t> got((size_t)f.w * f.h);
        sss_glGetTextureImage(id, 0, GL_BGRA, GL_UNSIGNED_INT_8_8_8_8_REV, (GLsizei)(got.size() * 4), got.data());
        for (int y = f.h - 1; y >= 0; --y) f.px.insert(f.px.end(), got.begin() + (ptrdiff_t)y * f.w, got.begin() + (ptrdiff_t)(y + 1) * f.w);
        for (uint32_t& c : f.px) c &= 0xFFFFFF;
        write_png(p.save, f);
        sat_note("scene saved: %s, %zu quads", p.save.c_str(), scene_gl_.quads());
    }

    // As much of the window as the scene takes: from 4:3 to 21:9
    static SDL_FRect scene_place(const Packet& p) {
        const float widest = p.options.wide ? 21.0f / 9.0f : 4.0f / 3.0f, w = (float)p.out_w, h = (float)p.out_h;
        const float sw = std::floor(std::min(w, h * widest)), sh = std::floor(std::min(h, sw * 0.75f));
        return {std::floor((w - sw) / 2), std::floor((h - sh) / 2), sw, sh};
    }

    void draw(const Packet& p) {
        glDisable(GL_BLEND);
        if (p.kind != Packet::Again) is_scene_ = p.kind == Packet::Scene;
        const SDL_FRect dst = is_scene_ ? scene_place(p) : p.dst;
        if (p.kind == Packet::Scene && dst.w >= 1 && dst.h >= 1) {
            const int slot = (int)(query_++ % 4);           // its result is read four pictures later: no wait
            if (query_ > 4) {
                GLuint64 ns = 0;
                sss_glGetQueryObjectui64v(queries_[slot], GL_QUERY_RESULT, &ns);
                time_sum_ += ns, time_most_ = std::max<uint64_t>(time_most_, ns), ++timed_;
            }
            sss_glBeginQuery(GL_TIME_ELAPSED, queries_[slot]);
            vdp2_.upload(p.vdp2, false);
            const GLuint sky = vdp2_.sky();
            shown_id_ = scene_gl_.draw(p.scene, p.vdp1.data(), vdp2_.memory(), vdp2_.setup(), sky, (int)dst.w, (int)dst.h, p.options);
            sss_glEndQuery(GL_TIME_ELAPSED);
        }
        if (p.kind == Packet::Pixels && p.frame.w > 0) {
            picture_.put(p.frame.px.data(), p.frame.w, p.frame.h, GL_LINEAR);
            shown_id_ = picture_.id;
        } else if (p.kind == Packet::Captured) {
            shown_id_ = vdp2_.draw(p.vdp2);
        }
        if (shown_id_) {
            sss_glBindTextureUnit(0, shown_id_);
            sss_glUseProgram(picture_program_);
            if (check_ && !is_scene_ && p.kind != Packet::Again) read_back(p.frame);
        }
        glViewport(0, 0, p.out_w, p.out_h);
        glClearColor(0, 0, 0, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        if (shown_id_) {
            if (is_scene_) sss_glBindTextureUnit(0, shown_id_), sss_glUseProgram(scene_program_);
            glViewport((int)dst.x, p.out_h - (int)(dst.y + dst.h), (int)dst.w, (int)dst.h);
            glDrawArrays(GL_TRIANGLES, 0, 3);
        }
        if (p.over.empty()) return;
        overlay_.put(p.over.data(), p.over_at.w, p.over_at.h, GL_NEAREST);
        glViewport(p.over_at.x, p.out_h - p.over_at.y - p.over_at.h, p.over_at.w, p.over_at.h);
        glEnable(GL_BLEND);
        glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
        sss_glBindTextureUnit(0, overlay_.id);
        sss_glUseProgram(overlay_program_);
        glDrawArrays(GL_TRIANGLES, 0, 3);
    }

    void read_back(const Frame& f) {
        if (!target_fb_) sss_glCreateFramebuffers(1, &target_fb_);
        if (target_w_ != f.w || target_h_ != f.h) {
            if (target_) glDeleteTextures(1, &target_);
            sss_glCreateTextures(GL_TEXTURE_2D, 1, &target_);
            sss_glTextureStorage2D(target_, 1, GL_RGBA8, f.w, f.h);
            sss_glNamedFramebufferTexture(target_fb_, GL_COLOR_ATTACHMENT0, target_, 0);
            target_w_ = f.w, target_h_ = f.h;
        }
        sss_glBindFramebuffer(GL_FRAMEBUFFER, target_fb_);
        glViewport(0, 0, f.w, f.h);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        sss_glBindFramebuffer(GL_FRAMEBUFFER, 0);
        std::vector<uint32_t> got(f.px.size());
        sss_glGetTextureImage(target_, 0, GL_BGRA, GL_UNSIGNED_INT_8_8_8_8_REV, (GLsizei)(got.size() * 4), got.data());
        ++checked_;
        for (int y = 0; y < f.h; ++y)           // OpenGL's first row is the bottom one
            for (int x = 0; x < f.w; ++x)
                if ((got[(size_t)(f.h - 1 - y) * f.w + x] ^ f.px[(size_t)y * f.w + x]) & 0xFFFFFF) {
                    if (++different_ <= 5) sat_note("OpenGL: a %dx%d picture differs at %d,%d: %06X, not %06X", f.w, f.h, x, y,
                                                    got[(size_t)(f.h - 1 - y) * f.w + x] & 0xFFFFFF, f.px[(size_t)y * f.w + x]);
                    return;
                }
    }

    HDC dc_ = nullptr;
    HGLRC gl_ = nullptr;
    std::thread thread_;
    std::mutex mutex_;
    HANDLE wake_ = CreateEventW(nullptr, FALSE, FALSE, nullptr);     // a packet is in the box, or quit_
    HANDLE timer_ = [] { HANDLE h = CreateWaitableTimerExW(nullptr, nullptr, CREATE_WAITABLE_TIMER_HIGH_RESOLUTION, TIMER_ALL_ACCESS); return h ? h : CreateWaitableTimerW(nullptr, TRUE, nullptr); }();
    static constexpr float kVblanks = 59.94f;   // the machine's, a second
    SDL_Window* win_ = nullptr;
    Packet box_, spare_;                        // box_ under mutex_; spare_ the machine's
    bool waiting_ = false, busy_ = false, quit_ = false, check_ = false;
    const bool compose_ = [] { const char* r = std::getenv("SSS_RENDERER"); return !r || std::strcmp(r, "soft"); }();
    GLuint picture_program_ = 0, overlay_program_ = 0, scene_program_ = 0, target_ = 0, target_fb_ = 0;
    int target_w_ = 0, target_h_ = 0;
    GLuint shown_id_ = 0;
    Texture picture_, overlay_;
    Vdp2Gl45 vdp2_;
    // the 3D scene: the machine's thread
    const bool can_native_ = [] { const char* r = std::getenv("SSS_RENDERER"); return !r || std::strcmp(r, "2d"); }();
    bool native_ = can_native_;
    bool scene_ = false;                        // the picture being handed over is one
    SceneOptions options_;
    std::shared_ptr<const SceneImage> older_, last_;     // SSS_GL_CHECK: the images before
    std::vector<float> terrain_error_, rider_error_, menu_error_;
    uint64_t held_[5] = {};                     // how many draws each 3D picture stayed: 1, 2, 3, more
    uint32_t held_run_ = 0;
    uint64_t swap_sum_ = 0, swap_most_ = 0;     // microseconds, SwapBuffers and the wait for the picture before
    GLsync fence_ = nullptr;
    uint64_t between_ = 0;                      // pictures drawn by the clock, between two of the machine's
    uint64_t draw_sum_ = 0, draw_most_ = 0;     // microseconds, draw() on the processor
    float refresh_ = 0;
    uint64_t cuts_ = 0;
    std::string shots_ = [] { const char* s = std::getenv("SSS_SCENE_SHOT"); return std::string(s ? s : ""); }();
    int shot_w_ = 1920, shot_h_ = 1080;
    uint64_t scenes_ = 0;
    // and the display's
    SceneGl45 scene_gl_;
    bool is_scene_ = false;
    GLuint queries_[4] = {};
    uint64_t query_ = 0, time_sum_ = 0, time_most_ = 0, timed_ = 0;
    std::atomic<uint64_t> pictures_{0};
    std::pair<uint64_t, float> counted_{0, -1.0f};
    uint64_t counted_flat_ = 0;
    std::vector<uint32_t> counted_px_;
    uint64_t by_card_ = 0, by_runtime_ = 0, shown_ = 0, skipped_ = 0, errors_ = 0, checked_ = 0, different_ = 0;
};

PresentGl45 g_present;
const bool g_registered = [] {
    const char* wanted = std::getenv("SSS_RENDERER");
    if (!wanted || std::strcmp(wanted, "sdl")) g_host_gpu = &g_present;
    return true;
}();

}  // namespace
