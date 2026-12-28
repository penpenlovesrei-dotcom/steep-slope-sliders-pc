// Draws the VDP1 command tables of memory dumps (saturn.exe --dump), then random ones that use every mode, and prints
// for each the hash of the framebuffer, the chip's cycles and the time. Built twice by vdp1_test.py, over the drawing
// code under test and over a reference: hashes and cycles must agree.
#include VDP1_SOURCE
#include <chrono>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <random>
SaturnConfig g_cfg;
bool g_perf_on;
uint64_t g_perf_vdp1, g_perf_sound;
uint64_t perf_thread_cycles() { return 0; }
SH2Context* g_cpu;
uint8_t g_vdp2_regs[0x200];
void sat_note(const char*, ...) {}
[[noreturn]] void sat_fatal(const char* f, ...) { std::puts(f); std::abort(); }
[[noreturn]] void state_fail(const char*) { std::abort(); }
uint64_t sat_now() { return 0; }
uint64_t onchip_phi_ns(uint64_t n) { return n; }
void scu_raise(int) {}
void scu_frame_event(int) {}
void sat_trace(const char*, ...) {}

static void run(const char* name, int repeat) {
    double best = 1e9;
    for (int k = 0; k < repeat; ++k) {
        std::memset(g_fb, 0, sizeof g_fb);
        std::memset(g_hi, 0, sizeof g_hi);
        g_sys_x = 319, g_sys_y = 223, g_ux0 = g_uy0 = 0, g_ux1 = 319, g_uy1 = 223, g_local_x = g_local_y = 0;
        auto t = std::chrono::steady_clock::now();
        draw();
        best = std::min(best, std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t).count());
    }
    uint64_t h = 1469598103934665603ull;
    for (auto& fb : g_fb) for (uint16_t p : fb) h = (h ^ p) * 1099511628211ull;
    for (auto& fb : g_hi) for (uint16_t p : fb) h = (h ^ p) * 1099511628211ull;
    std::printf("%s %016llx %llu %.2f\n", name, (unsigned long long)h, (unsigned long long)g_draw_cycles, best);
}

static void w16(uint32_t a, int v) { g_vdp1_vram[a] = (uint8_t)(v >> 8); g_vdp1_vram[a + 1] = (uint8_t)v; }

int main(int argc, char** argv) {
    for (int i = 1; i < argc; ++i) {
        FILE* f = std::fopen(argv[i], "rb");
        if (!f || std::fread(g_vdp1_vram, 1, sizeof g_vdp1_vram, f) != sizeof g_vdp1_vram) return 1;
        std::fclose(f);
        run(argv[i], 5);
    }
    std::mt19937 r(12345);
    auto in = [&](int a, int b) { return a + (int)(r() % (unsigned)(b - a + 1)); };
    for (int n = 0; n < 300; ++n) {
        const bool plain = n % 3 == 0;                       // what the game uses; the rest takes any mode
        for (auto& b : g_vdp1_vram) b = (uint8_t)(r() & (r() & 1 ? 0xFF : 0xF0));
        g_reg[TVMR] = n % 10 == 9;
        g_reg[FBCR] = n % 10 >= 8 ? 8 | (n & 4) : 0;
        uint32_t a = 0;
        auto cmd = [&](int ctrl, int pmod) { std::memset(g_vdp1_vram + a, 0, 32); w16(a, ctrl); w16(a + 4, pmod); };
        cmd(9, 0); w16(a + 20, in(100, 511)); w16(a + 22, in(100, 255)); a += 32;
        cmd(10, 0); w16(a + 12, in(-50, 250)); w16(a + 14, in(-50, 200)); a += 32;
        for (int k = 0; k < 60; ++k) {
            if (k % 20 == 0) {
                cmd(8, 0); w16(a + 12, in(0, 200)); w16(a + 14, in(0, 100)); w16(a + 20, in(100, 511)); w16(a + 22, in(80, 255)); a += 32;
            }
            int pmod = plain ? (in(0, 5) << 3 | 0x80 | (r() & 0x540)) : (int)(r() & 0x87FF);
            cmd(in(0, plain ? 4 : 7) | (int)(r() & 0x30) | in(0, 15) << 8, pmod);
            w16(a + 6, (int)r());
            w16(a + 8, 0x4000 + in(0, 0x7FFF)); w16(a + 10, in(0, 12) << 8 | in(0, 90));
            int reach = k % 10 == 0 ? 1500 : 160, x = in(-200, 300), y = in(-150, 200);
            for (int v = 0; v < 4; ++v) { w16(a + 12 + v * 4, x + in(-reach, reach)); w16(a + 14 + v * 4, y + in(-reach, reach)); }
            w16(a + 28, 0x4000 + in(0, 0x7FFF)); a += 32;
        }
        w16(a, 0x8000);
        char name[32];
        std::snprintf(name, sizeof name, "random-%d", n);
        run(name, 1);
    }
}
