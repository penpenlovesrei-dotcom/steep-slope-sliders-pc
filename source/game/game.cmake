# The Steep Slope Sliders layer, added to the generated build through SATURN_EXTRA.
target_sources(saturn PRIVATE ${CMAKE_CURRENT_LIST_DIR}/sss_kernel.cpp ${CMAKE_CURRENT_LIST_DIR}/eu_clock.cpp
    ${CMAKE_CURRENT_LIST_DIR}/../renderer/gl45.cpp ${CMAKE_CURRENT_LIST_DIR}/../renderer/present_gl45.cpp
    ${CMAKE_CURRENT_LIST_DIR}/../renderer/vdp2_gl45.cpp ${CMAKE_CURRENT_LIST_DIR}/../renderer/scene_capture.cpp
    ${CMAKE_CURRENT_LIST_DIR}/../renderer/scene_gl45.cpp)
target_include_directories(saturn PRIVATE ${SATURN_RUNTIME}/third_party/minicoro ${SATURN_RUNTIME}/src/host)
set(SSS_VERSION 0 CACHE STRING "the game's release: 0 American, 1 European, 2 Japanese (source/versions)")
target_compile_definitions(saturn PRIVATE SSS_VERSION=${SSS_VERSION})
target_link_libraries(saturn opengl32 gdi32)
target_sources(selftest PRIVATE ${CMAKE_CURRENT_LIST_DIR}/sss_kernel_stub.cpp)
