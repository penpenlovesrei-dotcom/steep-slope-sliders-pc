// saturn-recomp runtime — SSS_PERF=1 in the environment: where the processor's time goes (video.cpp prints it).
// Cycles of the process or of a thread, not the clock's time: other programs' work does not count.
#pragma once
#include <cstdint>

extern bool g_perf_on;
extern uint64_t g_perf_vdp1, g_perf_sound;      // thread cycles since the last report
uint64_t perf_thread_cycles();

struct PerfScope {
    uint64_t& to;
    const uint64_t from;
    explicit PerfScope(uint64_t& t) : to(t), from(g_perf_on ? perf_thread_cycles() : 0) {}
    ~PerfScope() { if (g_perf_on) to += perf_thread_cycles() - from; }
};
