// OpenGL 4.5 probe: checks what the native renderer needs of the driver (DSA, persistent mapping,
// SSBO, integer textures, FBO, compute) and reads the pixels back. Hidden window, no game data.
// g++ -std=c++20 -O1 gl45_probe.cpp -o <scratchpad>/gl45_probe.exe -lSDL3 -lopengl32
#define GL_GLEXT_PROTOTYPES
#include <SDL3/SDL.h>
#include <SDL3/SDL_opengl.h>
#include <cstdio>
#include <vector>
#include <cstring>
#define F(T,N) T N##_ = (T)SDL_GL_GetProcAddress(#N); if(!N##_){printf("MISSING %s\n",#N);return 2;}
static int errs=0;
static void APIENTRY dbg(GLenum,GLenum t,GLuint,GLenum s,GLsizei,const GLchar*m,const void*){ if(t==GL_DEBUG_TYPE_ERROR){errs++;printf("GLERR %s\n",m);} }
int main(int,char**){
 if(!SDL_Init(SDL_INIT_VIDEO)){printf("init %s\n",SDL_GetError());return 1;}
 SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION,4);SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION,5);
 SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK,SDL_GL_CONTEXT_PROFILE_CORE);SDL_GL_SetAttribute(SDL_GL_CONTEXT_FLAGS,SDL_GL_CONTEXT_DEBUG_FLAG);
 auto*w=SDL_CreateWindow("p",640,480,SDL_WINDOW_OPENGL|SDL_WINDOW_HIDDEN);auto c=SDL_GL_CreateContext(w);
 if(!c){printf("context 4.5: %s\n",SDL_GetError());return 1;}
 printf("vendor   %s\nrenderer %s\nversion  %s\nglsl     %s\n",glGetString(GL_VENDOR),glGetString(GL_RENDERER),glGetString(GL_VERSION),glGetString(GL_SHADING_LANGUAGE_VERSION));
 GLint v;for(auto p:{std::pair{GL_MAX_TEXTURE_SIZE,"max texture"},{GL_MAX_ARRAY_TEXTURE_LAYERS,"max layers"},{GL_MAX_SAMPLES,"max msaa"},{GL_MAX_SHADER_STORAGE_BLOCK_SIZE,"max ssbo"}}){glGetIntegerv(p.first,&v);printf("%s %d\n",p.second,v);}
 F(PFNGLDEBUGMESSAGECALLBACKPROC,glDebugMessageCallback)F(PFNGLCREATESHADERPROC,glCreateShader)F(PFNGLSHADERSOURCEPROC,glShaderSource)F(PFNGLCOMPILESHADERPROC,glCompileShader)F(PFNGLGETSHADERIVPROC,glGetShaderiv)F(PFNGLGETSHADERINFOLOGPROC,glGetShaderInfoLog)F(PFNGLCREATEPROGRAMPROC,glCreateProgram)F(PFNGLATTACHSHADERPROC,glAttachShader)F(PFNGLLINKPROGRAMPROC,glLinkProgram)F(PFNGLGETPROGRAMIVPROC,glGetProgramiv)F(PFNGLUSEPROGRAMPROC,glUseProgram)
 F(PFNGLCREATEBUFFERSPROC,glCreateBuffers)F(PFNGLNAMEDBUFFERSTORAGEPROC,glNamedBufferStorage)F(PFNGLMAPNAMEDBUFFERRANGEPROC,glMapNamedBufferRange)F(PFNGLBINDBUFFERBASEPROC,glBindBufferBase)F(PFNGLCREATETEXTURESPROC,glCreateTextures)F(PFNGLTEXTURESTORAGE2DPROC,glTextureStorage2D)F(PFNGLTEXTURESUBIMAGE2DPROC,glTextureSubImage2D)F(PFNGLBINDTEXTUREUNITPROC,glBindTextureUnit)F(PFNGLCREATEFRAMEBUFFERSPROC,glCreateFramebuffers)F(PFNGLNAMEDFRAMEBUFFERTEXTUREPROC,glNamedFramebufferTexture)F(PFNGLCHECKNAMEDFRAMEBUFFERSTATUSPROC,glCheckNamedFramebufferStatus)F(PFNGLBINDFRAMEBUFFERPROC,glBindFramebuffer)F(PFNGLCREATEVERTEXARRAYSPROC,glCreateVertexArrays)F(PFNGLBINDVERTEXARRAYPROC,glBindVertexArray)F(PFNGLDISPATCHCOMPUTEPROC,glDispatchCompute)F(PFNGLBINDIMAGETEXTUREPROC,glBindImageTexture)F(PFNGLMEMORYBARRIERPROC,glMemoryBarrier)F(PFNGLGETTEXTUREIMAGEPROC,glGetTextureImage)
 glDebugMessageCallback_(dbg,nullptr);glEnable(GL_DEBUG_OUTPUT);glEnable(GL_DEBUG_OUTPUT_SYNCHRONOUS);
 bool ok=true;
 auto prog=[&](std::vector<std::pair<GLenum,const char*>> s){GLuint p=glCreateProgram_();for(auto&[t,x]:s){GLuint h=glCreateShader_(t);glShaderSource_(h,1,&x,nullptr);glCompileShader_(h);GLint k;glGetShaderiv_(h,GL_COMPILE_STATUS,&k);if(!k){char l[2000];glGetShaderInfoLog_(h,2000,nullptr,l);printf("shader: %s\n",l);ok=false;}glAttachShader_(p,h);}glLinkProgram_(p);GLint k;glGetProgramiv_(p,GL_LINK_STATUS,&k);if(!k){printf("link failed\n");ok=false;}return p;};
 // quads: one record per quad in an SSBO, 8-bit paletted texels, like the VDP1
 GLuint dr=prog({{GL_VERTEX_SHADER,R"(#version 450 core
struct Q{vec4 r;}; layout(std430,binding=0) readonly buffer B{Q q[];}; out vec2 uv;
void main(){int i=gl_VertexID/6;vec2 k[6]=vec2[](vec2(0,0),vec2(1,0),vec2(0,1),vec2(0,1),vec2(1,0),vec2(1,1));vec2 c=k[gl_VertexID%6];uv=c*64;vec4 r=q[i].r;gl_Position=vec4(r.xy+c*r.zw,float(i%1000)/1000.0,1);})"},
 {GL_FRAGMENT_SHADER,R"(#version 450 core
layout(binding=0) uniform usampler2D t;layout(binding=1) uniform sampler2D pal;in vec2 uv;out vec4 o;
void main(){uint i=texelFetch(t,ivec2(uv)&63,0).r;if(i==0u)discard;o=texelFetch(pal,ivec2(int(i),0),0);})"}});
 GLuint cs=prog({{GL_COMPUTE_SHADER,R"(#version 450 core
layout(local_size_x=8,local_size_y=8) in;layout(rgba8,binding=0) writeonly uniform image2D o;
void main(){ivec2 p=ivec2(gl_GlobalInvocationID.xy);imageStore(o,p,vec4(p.x&1,p.y&1,1,1));})"}});
 const int N=3000,W=1920,H=1080;GLuint b;glCreateBuffers_(1,&b);GLbitfield f=GL_MAP_WRITE_BIT|GL_MAP_PERSISTENT_BIT|GL_MAP_COHERENT_BIT;
 glNamedBufferStorage_(b,N*16*3,nullptr,f);auto*m=(float*)glMapNamedBufferRange_(b,0,N*16*3,f);if(!m){printf("persistent map failed\n");return 3;}
 for(int i=0;i<N;i++){m[i*4]=-1+(i%60)/30.f;m[i*4+1]=-1+(i/60)/25.f;m[i*4+2]=.12f;m[i*4+3]=.15f;}
 glBindBufferBase_(GL_SHADER_STORAGE_BUFFER,0,b);
 GLuint t[4];glCreateTextures_(GL_TEXTURE_2D,4,t);glTextureStorage2D_(t[0],1,GL_R8UI,64,64);glTextureStorage2D_(t[1],1,GL_RGBA8,256,1);glTextureStorage2D_(t[2],1,GL_RGBA8,W,H);glTextureStorage2D_(t[3],1,GL_DEPTH_COMPONENT32F,W,H);
 std::vector<unsigned char> x(4096);for(int i=0;i<4096;i++)x[i]=1+i%255;std::vector<unsigned char> pl(1024);for(int i=0;i<256;i++){pl[i*4]=i;pl[i*4+1]=255-i;pl[i*4+2]=77;pl[i*4+3]=255;}
 glPixelStorei(GL_UNPACK_ALIGNMENT,1);glTextureSubImage2D_(t[0],0,0,0,64,64,GL_RED_INTEGER,GL_UNSIGNED_BYTE,x.data());glTextureSubImage2D_(t[1],0,0,0,256,1,GL_RGBA,GL_UNSIGNED_BYTE,pl.data());
 GLuint fb;glCreateFramebuffers_(1,&fb);glNamedFramebufferTexture_(fb,GL_COLOR_ATTACHMENT0,t[2],0);glNamedFramebufferTexture_(fb,GL_DEPTH_ATTACHMENT,t[3],0);printf("fbo %s\n",glCheckNamedFramebufferStatus_(fb,GL_FRAMEBUFFER)==GL_FRAMEBUFFER_COMPLETE?"ok":"INCOMPLETE");
 GLuint va;glCreateVertexArrays_(1,&va);glBindVertexArray_(va);glBindFramebuffer_(GL_FRAMEBUFFER,fb);glViewport(0,0,W,H);glEnable(GL_DEPTH_TEST);glBindTextureUnit_(0,t[0]);glBindTextureUnit_(1,t[1]);
 std::vector<unsigned char> px(W*H*4);
 auto frame=[&]{glClearColor(0,0,0,1);glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT);glUseProgram_(dr);glDrawArrays(GL_TRIANGLES,0,N*6);};
 frame();glFinish();glGetTextureImage_(t[2],0,GL_RGBA,GL_UNSIGNED_BYTE,(GLsizei)px.size(),px.data());
 long good=0,bad=0;for(int i=0;i<W*H;i++){auto*p=&px[i*4];if(p[2]==77&&p[0]+p[1]==255)good++;else if(p[0]|p[1]|p[2])bad++;}printf("paletted quads: %ld pixels right, %ld wrong\n",good,bad);
 for(int r=0;r<3;r++){auto a=SDL_GetPerformanceCounter();for(int i=0;i<100;i++)frame();glFinish();printf("%d quads 1080p: %.2f ms/frame\n",N,1000.0*(SDL_GetPerformanceCounter()-a)/SDL_GetPerformanceFrequency()/100);}
 glUseProgram_(cs);glBindImageTexture_(0,t[2],0,GL_FALSE,0,GL_WRITE_ONLY,GL_RGBA8);glDispatchCompute_(W/8,H/8,1);glMemoryBarrier_(GL_ALL_BARRIER_BITS);glGetTextureImage_(t[2],0,GL_RGBA,GL_UNSIGNED_BYTE,(GLsizei)px.size(),px.data());
 bad=0;for(int y=0;y<H;y++)for(int i=0;i<W;i++){auto*p=&px[(y*W+i)*4];if(p[0]!=(i&1)*255||p[1]!=(y&1)*255||p[2]!=255)bad++;}printf("compute: %ld wrong pixels\n",bad);
 printf("glGetError %x, debug errors %d, shaders %s\n",glGetError(),errs,ok?"ok":"FAILED");SDL_Quit();}
