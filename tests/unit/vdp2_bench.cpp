// Composes the VDP2 pictures of memory dumps (saturn.exe --dump) and prints each picture's hash and time.
// Built twice by vdp2_test.py, over the compositor under test and over a reference, whose hashes must agree.
#include VDP2_SOURCE
#include <chrono>
#include <cstdio>
#include <cstdlib>
static uint8_t vram1[0x80000];
static uint16_t fb[512 * 256], r1[64];
void sat_note(const char*, ...) {}
[[noreturn]] void state_fail(const char*) { std::abort(); }
uint32_t vdp1_reg_read(uint32_t a, int) { return r1[a / 2]; }
uint16_t vdp1_dot(int x, int y, bool) { return x < 0 || y < 0 || x >= 512 || y >= 256 ? 0 : fb[y * 512 + x]; }
#ifdef HAS_ROW
const uint16_t* vdp1_row(int y) { return y < 256 ? fb + y * 512 : nullptr; }
#endif
int main(int argc, char** argv) {
    for (int i = 1; i < argc; ++i) {
        FILE* f = std::fopen(argv[i], "rb");
        if (!f) { std::printf("%s: cannot open\n", argv[i]); return 1; }
        std::fseek(f, 0, SEEK_END);
        long regs = (std::ftell(f) - 0x80000 - 0x40000 - 0x80000 - 0x1000 - 0x200) / 2;
        std::rewind(f);
        size_t n = std::fread(vram1, 1, sizeof vram1, f) + std::fread(fb, 2, 512 * 256, f) * 2 + std::fread(r1, 2, regs, f) * 2;
        n += std::fread(g_vdp2_vram, 1, sizeof g_vdp2_vram, f) + std::fread(g_vdp2_cram, 1, sizeof g_vdp2_cram, f)
           + std::fread(g_vdp2_regs, 1, sizeof g_vdp2_regs, f);
        std::fclose(f);
        for (auto& v : fb) v = (uint16_t)(v << 8 | v >> 8);
        for (auto& v : r1) v = (uint16_t)(v << 8 | v >> 8);
        Frame fr;
        double best = 1e9;
        for (int k = 0; k < 8; ++k) {
            auto t = std::chrono::steady_clock::now();
            vdp2_compose(fr);
            best = std::min(best, std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t).count());
        }
        uint64_t h = 1469598103934665603ull;
        for (uint32_t p : fr.px) h = (h ^ p) * 1099511628211ull;
        std::printf("%s %dx%d %016llx %.2f\n", argv[i], fr.w, fr.h, (unsigned long long)h, best);
    }
}
