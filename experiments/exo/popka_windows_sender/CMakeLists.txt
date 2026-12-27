cmake_minimum_required(VERSION 3.21)
project(popka_windows_sender LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_library(sender_core
    src/synthetic_source.cpp
    src/nv12.cpp
)
target_include_directories(sender_core PUBLIC include)

if(WIN32)
  add_library(sender_windows
      src/mf_avc_encoder.cpp
      src/dxgi_display_capture.cpp
  )
  target_include_directories(sender_windows PUBLIC include)
  target_link_libraries(sender_windows PUBLIC sender_core mfplat mf mfuuid ole32 d3d11 dxgi)

  add_executable(popka_synthetic_sender src/main.cpp)
  target_link_libraries(popka_synthetic_sender PRIVATE sender_windows)
endif()

include(CTest)
if(BUILD_TESTING)
  add_executable(sender_synthetic_test tests/synthetic_test.cpp)
  target_link_libraries(sender_synthetic_test PRIVATE sender_core)
  if(MSVC)
    target_compile_options(sender_synthetic_test PRIVATE /UNDEBUG)
  else()
    target_compile_options(sender_synthetic_test PRIVATE -UNDEBUG)
  endif()
  add_test(NAME sender_synthetic_test COMMAND sender_synthetic_test)
endif()
