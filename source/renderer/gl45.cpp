// Steep Slope Sliders PC: gl45.h.
#include "gl45.h"
#include "saturn.h"
#include <SDL3/SDL.h>
#include <utility>

#define X(type, name) type sss_##name;
SSS_GL_FUNCTIONS(X)
#undef X

const char* gl45_load() {
#define X(type, name) \
    if (!(sss_##name = (type)SDL_GL_GetProcAddress(#name))) return #name;
    SSS_GL_FUNCTIONS(X)
#undef X
    return nullptr;
}

unsigned gl45_program(const char* vertex, const char* fragment) {
    const GLuint program = sss_glCreateProgram();
    char log[1024];
    GLint ok = 0;
    for (auto [kind, text] : {std::pair<GLenum, const char*>{GL_VERTEX_SHADER, vertex}, {GL_FRAGMENT_SHADER, fragment}}) {
        const GLuint shader = sss_glCreateShader(kind);
        sss_glShaderSource(shader, 1, &text, nullptr);
        sss_glCompileShader(shader);
        sss_glGetShaderiv(shader, GL_COMPILE_STATUS, &ok);
        if (!ok) {
            sss_glGetShaderInfoLog(shader, sizeof log, nullptr, log);
            sat_note("OpenGL: a shader does not compile: %s", log);
            return 0;
        }
        sss_glAttachShader(program, shader);
        sss_glDeleteShader(shader);
    }
    sss_glLinkProgram(program);
    sss_glGetProgramiv(program, GL_LINK_STATUS, &ok);
    if (ok) return program;
    sss_glGetProgramInfoLog(program, sizeof log, nullptr, log);
    sat_note("OpenGL: a program does not link: %s", log);
    return 0;
}
