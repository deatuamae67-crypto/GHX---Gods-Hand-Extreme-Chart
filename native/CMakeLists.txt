cmake_minimum_required(VERSION 3.20)
project(ghx_native VERSION 0.14.0 LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(Threads REQUIRED)
find_package(ZLIB REQUIRED)
find_package(BZip2 REQUIRED)
find_package(LibLZMA REQUIRED)
find_package(OpenSSL REQUIRED COMPONENTS Crypto)
find_path(RAPIDJSON_INCLUDE_DIR rapidjson/reader.h REQUIRED)
find_path(ZSTD_INCLUDE_DIR zstd.h REQUIRED)
find_library(ZSTD_LIBRARY NAMES zstd zstd_static libzstd libzstd_static REQUIRED)

add_library(ghx_native src/codec.cpp src/reader.cpp src/temporal.cpp src/encoder.cpp src/writer.cpp src/import.cpp)
target_include_directories(ghx_native PUBLIC include PRIVATE
    "${RAPIDJSON_INCLUDE_DIR}" "${ZSTD_INCLUDE_DIR}")
target_link_libraries(ghx_native PRIVATE Threads::Threads ZLIB::ZLIB BZip2::BZip2 LibLZMA::LibLZMA
    OpenSSL::Crypto "${ZSTD_LIBRARY}")
if(MSVC)
    target_compile_options(ghx_native PRIVATE /W4)
else()
    target_compile_options(ghx_native PRIVATE -Wall -Wextra -Wpedantic)
endif()
add_executable(ghx-native src/main.cpp)
target_link_libraries(ghx-native PRIVATE ghx_native)

add_executable(ghx-temporal-test tests/temporal_test.cpp)
target_link_libraries(ghx-temporal-test PRIVATE ghx_native)

add_executable(ghx-encoder-test tests/encoder_test.cpp)
target_link_libraries(ghx-encoder-test PRIVATE ghx_native)
