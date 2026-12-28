// The self-test runs isolated functions without the game's tasks: a switch there is an error.
#include <cstdio>
#include <cstdlib>
#include "saturn/sh2.h"
void sss_task_yield(SH2Context&) { std::fprintf(stderr, "sss_task_yield in a self-test\n"); std::abort(); }
void sss_task_exit(SH2Context&) { std::fprintf(stderr, "sss_task_exit in a self-test\n"); std::abort(); }
void sss_time_text(SH2Context&) { std::fprintf(stderr, "sss_time_text in a self-test\n"); std::abort(); }
