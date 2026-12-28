// The three releases of the game: the port is written with the American one's addresses, and at() gives the same place in the
// release being built (SSS_VERSION: 0 American, 1 European, 2 Japanese).
//
// moves_*.inc: ranges of the American program and its variables that moved as one, made by tools/analysis/align_versions.py.
// An address in none of them has no proven counterpart: a constant made from it does not compile.
#pragma once
#include <cstdint>

#ifndef SSS_VERSION
#define SSS_VERSION 0
#endif

struct Move { uint32_t first, last; int32_t by; };          // `last` included

#if SSS_VERSION == 1
inline constexpr Move kMoves[] = {
#include "moves_eu.inc"
};
#elif SSS_VERSION == 2
inline constexpr Move kMoves[] = {
#include "moves_jp.inc"
};
#else
inline constexpr Move kMoves[] = {{0x06004000, 0x060FFFFF, 0}};
#endif

consteval uint32_t at(uint32_t american) {
    for (const Move& m : kMoves)
        if (american >= m.first && american <= m.last) return american + (uint32_t)m.by;
    throw "this address has no counterpart in this release";
}
