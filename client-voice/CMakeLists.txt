cmake_minimum_required(VERSION 3.22)
project(fred_voice LANGUAGES C CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
if(MSVC)
  set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded" CACHE STRING "" FORCE)
endif()

# The dictation engine is TinyASR, built once as a Rust static library and
# shared by the Windows DLL and the two Android ABIs. Its pinned sources and
# models are fetched by client-voice/Prepare-TinyASR.ps1 into toolchain/tinyasr.
set(KA_TINYASR_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../toolchain/tinyasr" CACHE PATH "Cache TinyASR (sources et modèles)")
set(KA_TINYASR_SOURCE_DIR "${KA_TINYASR_DIR}/c2e03f2" CACHE PATH "Sources TinyASR du commit c2e03f2")
set(KA_TINYASR_VAD "${KA_TINYASR_DIR}/models/silero_vad.onnx.gz" CACHE FILEPATH "Silero VAD compressé, intégré au binaire")
set(KA_TINYASR_WRAPPER "${CMAKE_CURRENT_SOURCE_DIR}/tinyasr" CACHE PATH "Wrapper Rust fredasr")
if(NOT EXISTS "${KA_TINYASR_SOURCE_DIR}/Cargo.toml")
  message(FATAL_ERROR "Sources TinyASR absentes de ${KA_TINYASR_SOURCE_DIR}. Lancez client-voice/Prepare-TinyASR.ps1.")
endif()
if(NOT EXISTS "${KA_TINYASR_VAD}")
  message(FATAL_ERROR "Silero VAD absent de ${KA_TINYASR_VAD}. Lancez client-voice/Prepare-TinyASR.ps1.")
endif()
find_program(KA_CARGO_EXECUTABLE NAMES cargo cargo.exe REQUIRED)

if(ANDROID)
  # Keep source locations in diagnostics independent of the checkout path.
  get_filename_component(tinyasr_source_path "${KA_TINYASR_SOURCE_DIR}" ABSOLUTE)
  add_compile_options(
    "-ffile-prefix-map=${CMAKE_CURRENT_SOURCE_DIR}=client-voice"
    "-ffile-prefix-map=${tinyasr_source_path}=tinyasr"
  )
endif()

# Rust target and output of the static library for this build.
if(ANDROID)
  if(ANDROID_ABI STREQUAL "arm64-v8a")
    set(KA_RUST_TARGET aarch64-linux-android)
  elseif(ANDROID_ABI STREQUAL "x86_64")
    set(KA_RUST_TARGET x86_64-linux-android)
  else()
    message(FATAL_ERROR "ABI Android sans moteur vocal TinyASR : ${ANDROID_ABI}")
  endif()
  set(KA_RUST_LIBRARY_NAME libfredasr.a)
  set(KA_RUST_FLAGS "")
elseif(WIN32)
  set(KA_RUST_TARGET x86_64-pc-windows-msvc)
  set(KA_RUST_LIBRARY_NAME fredasr.lib)
  # Match the static C++ runtime of the voice DLLs.
  set(KA_RUST_FLAGS "-C target-feature=+crt-static")
else()
  message(FATAL_ERROR "Le moteur vocal TinyASR n'est pris en charge que sur Windows et Android.")
endif()
set(KA_CARGO_DIR "${CMAKE_CURRENT_BINARY_DIR}/tinyasr-cargo")
set(KA_RUST_LIBRARY "${KA_CARGO_DIR}/${KA_RUST_TARGET}/release/${KA_RUST_LIBRARY_NAME}")

file(GLOB_RECURSE KA_RUST_SOURCES CONFIGURE_DEPENDS
  "${KA_TINYASR_WRAPPER}/*.rs"
  "${KA_TINYASR_WRAPPER}/Cargo.toml"
  "${KA_TINYASR_WRAPPER}/Cargo.lock"
  "${KA_TINYASR_SOURCE_DIR}/src/*.rs"
  "${KA_TINYASR_SOURCE_DIR}/Cargo.toml"
)
set(KA_CARGO_ENVIRONMENT
  "CARGO_TARGET_DIR=${KA_CARGO_DIR}"
  "KA_TINYASR_VAD_GZ=${KA_TINYASR_VAD}"
)
if(KA_RUST_FLAGS)
  list(APPEND KA_CARGO_ENVIRONMENT "RUSTFLAGS=${KA_RUST_FLAGS}")
endif()

add_custom_command(
  OUTPUT "${KA_RUST_LIBRARY}"
  COMMAND "${CMAKE_COMMAND}" -E env ${KA_CARGO_ENVIRONMENT}
          "${KA_CARGO_EXECUTABLE}" build
          --manifest-path "${KA_TINYASR_WRAPPER}/Cargo.toml"
          --release --locked --target "${KA_RUST_TARGET}"
  DEPENDS ${KA_RUST_SOURCES} "${KA_TINYASR_VAD}"
  COMMENT "Compilation du moteur TinyASR (${KA_RUST_TARGET})"
  VERBATIM
)
add_custom_target(fredasr_build DEPENDS "${KA_RUST_LIBRARY}")
add_library(fredasr STATIC IMPORTED GLOBAL)
set_target_properties(fredasr PROPERTIES IMPORTED_LOCATION "${KA_RUST_LIBRARY}")
add_dependencies(fredasr fredasr_build)

add_library(fredvoice SHARED fred_voice.cpp "${KA_TINYASR_WRAPPER}/fred_asr_exports.cpp")
target_include_directories(fredvoice PRIVATE "${KA_TINYASR_WRAPPER}")
target_link_libraries(fredvoice PRIVATE fredasr)
if(WIN32)
  # Native libraries the Rust standard library relies on (rustc --print native-static-libs).
  target_link_libraries(fredvoice PRIVATE userenv ws2_32 ntdll dbghelp)
  # Exception handling for MSVC (C4530 in the shared DLL).
  target_compile_options(fredvoice PRIVATE /EHsc)
  add_library(fredaec SHARED fred_aec.cpp)
  target_link_libraries(fredaec PRIVATE ole32 uuid msdmo dmoguids strmiids wmcodecdspuuid propsys)
elseif(ANDROID)
  target_sources(fredvoice PRIVATE fred_voice_jni.cpp)
  # Native libraries the Rust standard library relies on (rustc --print native-static-libs).
  target_link_libraries(fredvoice PRIVATE dl log unwind m)
  # Keep the Rust symbols out of the exported JNI surface; drop Release
  # debugging sections before LLD computes the build ID.
  target_link_options(fredvoice PRIVATE
    "-Wl,-z,max-page-size=16384"
    "-Wl,--exclude-libs,ALL"
    "$<$<CONFIG:Release>:-Wl,--strip-debug>"
  )
endif()
