// Steep Slope Sliders' cooperative task kernel on native stacks.
//
// The game schedules up to 16 tasks, each on its own SH-2 stack:
//   0x06057E6C  task table, 4 bytes a task: flags (0x80 used, 0x40 suspended, 0x20 waiting), owner, wait count
//   0x06057EAC  saved r15, a long a task
//   GBR+2       running task's index (word); GBR+4 its table entry
//   0x06004108  creates a task: builds a frame r0-r14, PC, SR on its stack
//   0x06004198  trapa #33's handler, and 0x06004194 the same as a call: save r0-r14, schedule
//   0x060042A8  trapa #34's handler, and 0x060042A4 the same as a call: end the task, schedule
//   0x060042AE  the scheduler: next ready task, or the frame's end (main stack), then r0-r14 and rte
// All of that code stays the game's own, recompiled. Recompiled code keeps its call chain on the host's
// stack, so the only thing done here is to give each task a host stack (a minicoro coroutine): a yield parks
// the task's and runs the kernel on the thread's stack; the scheduler's rte comes back here with the chosen
// task's registers loaded, and that task's stack resumes, or starts over when the frame is a new task's.
#include "saturn.h"
#include "../versions/version.h"
#include <exception>
#include <utility>
#include <memory>
#include "minicoro.h"

namespace {

const uint32_t kYieldHandler = at(0x06004198), kExitHandler = at(0x060042A8);
const int kTasks = 16;
const size_t kStack = 4u << 20;

struct Task {
    mco_coro* co = nullptr;
    uint32_t start = 0;                 // where the coroutine begins
    uint32_t pc = 0, r15 = 0;           // where it goes on when resumed as it parked; pc 0: nowhere
    int int_depth = 0;
};
Task g_task[kTasks];
Task* g_cur;                            // null on the thread's stack
std::exception_ptr g_exc;               // raised in a task, for saturn_main
void (*g_call)(void*);                  // to run on the thread's stack for the parked task
void* g_call_arg;
std::exception_ptr g_call_exc;

void drop(Task& t) {
    if (t.co) mco_destroy(t.co);        // only recompiled frames are on it: nothing to unwind
    t = Task{};
}

void task_main(mco_coro*) {
    uint32_t pc = g_cur->start;
    sat_set_interrupt_depth(0);
    try {
        for (;;) {
            SH2Func f = sh2_lookup(pc);
            if (!f) sat_fatal("task %d: no function at %08X", (int)(g_cur - g_task), pc);
            f(g_master);
            pc = g_master.pc;
        }
    } catch (...) {
        g_exc = std::current_exception();
    }
}

void resume(Task& t) {
    g_cur = &t;
    for (;;) {
        if (mco_result r = mco_resume(t.co); r != MCO_SUCCESS)
            sat_fatal("task %d cannot resume: %s", (int)(&t - g_task), mco_result_description(r));
        if (!g_call) break;
        g_cur = nullptr;
        try { g_call(g_call_arg); } catch (...) { g_call_exc = std::current_exception(); }
        g_call = nullptr;
        g_cur = &t;
    }
    g_cur = nullptr;
    if (g_exc) std::rethrow_exception(std::exchange(g_exc, nullptr));
}

// The program's entry, then the scheduler, on the thread's stack.
bool kernel_returned(SH2Context& c) {
    for (;;) {
        const uint32_t id = ld16(c.gbr + 2);
        if (id >= kTasks) sat_fatal("scheduler chose task %u", id);
        Task& t = g_task[id];
        if (!t.co || t.pc != c.pc || t.r15 != c.r[15]) {
            drop(t);
            t.start = c.pc;
            mco_desc d = mco_desc_init(task_main, kStack);
            if (mco_result r = mco_create(&t.co, &d); r != MCO_SUCCESS)
                sat_fatal("task %u: no stack: %s", id, mco_result_description(r));
            sat_trace("task %u starts at %08X (r15 %08X)", id, c.pc, c.r[15]);
        }
        resume(t);
        SH2Func f = sh2_lookup(c.pc);           // the handler the task yielded to
        if (!f) sat_fatal("kernel: no function at %08X", c.pc);
        f(c);
    }
}

// The running task enters `handler` with SR and PC pushed, as an exception does. Returns when it is
// scheduled again, its registers reloaded by the game's kernel.
void enter(SH2Context& c, uint32_t handler, uint32_t resume_pc) {
    if (c.cpu != 0 || !g_cur) sat_fatal("task switch at %08X outside a task (cpu %d)", resume_pc, c.cpu);
    Task* t = g_cur;
    t->pc = resume_pc;
    t->r15 = c.r[15];
    t->int_depth = sat_interrupt_depth();
    c.r[15] -= 4; st32(c.r[15], sh2_get_sr(c));
    c.r[15] -= 4; st32(c.r[15], resume_pc);
    c.pc = handler;
    mco_yield(t->co);
    sat_set_interrupt_depth(t->int_depth);
}

bool kernel_trapa(SH2Context& c, uint32_t imm, uint32_t next_pc) {
    const uint32_t handler = ld32(c.vbr + imm * 4);
    if (handler != kYieldHandler && handler != kExitHandler) return false;
    enter(c, handler, next_pc);
    return true;
}

void kernel_on_thread_stack(void (*fn)(void*), void* arg) {
    if (!g_cur) return fn(arg);
    g_call = fn;
    g_call_arg = arg;
    mco_yield(g_cur->co);
    if (g_call_exc) std::rethrow_exception(std::exchange(g_call_exc, nullptr));
}

void kernel_reset() {
    if (g_cur) sat_fatal("tasks reset from a task");
    for (Task& t : g_task) drop(t);
}

struct Install {
    Install() { g_game_kernel = {kernel_returned, kernel_trapa, kernel_on_thread_stack, kernel_reset}; }
} g_install;

}  // namespace

// The kernel's two services called as functions (game.toml's [[replace]]). The generated wrapper returns
// to pr, which the scheduler does not restore: it is set to where the task resumed.
void sss_task_yield(SH2Context& c) { enter(c, kYieldHandler, c.pr); c.pr = c.pc; }
void sss_task_exit(SH2Context& c) { enter(c, kExitHandler, c.pr); c.pr = c.pc; }
