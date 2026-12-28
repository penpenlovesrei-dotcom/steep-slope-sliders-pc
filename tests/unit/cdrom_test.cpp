// The disc reader against the image's own table: cdrom_test CUE < lines "track lba mode sha-lite" (cdrom_test.py).
#include <cstdio>
#include "saturn.h"
int main(int argc, char** argv) {
    if (argc < 2 || !cdrom_open(argv[1])) return 2;
    CdTrack t[99];
    int n = cdrom_tracks(t, 99);
    for (int i = 0; i < n; ++i) {
        uint8_t raw[2352];
        bool ok = cdrom_read(t[i].fad + 1000, raw);
        uint32_t h = 2166136261u;
        for (uint8_t b : raw) h = (h ^ b) * 16777619u;
        std::printf("%d %u %d %d %08x\n", i + 1, t[i].fad, cdrom_is_audio(t[i].fad), ok, h);
    }
    uint8_t raw[2352];
    bool gap = cdrom_read(t[1].fad - 1, raw);
    int nz = 0;
    for (uint8_t b : raw) nz += b != 0;
    std::printf("gap %d %d\nleadout %u\n", gap, nz, cdrom_leadout());
}
