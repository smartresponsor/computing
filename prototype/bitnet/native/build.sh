#!/usr/bin/env bash
# Build only the previously qualified BitNet CPU library and the local bridge.
set -euo pipefail
src=$(cd -- "${1:?BitNet checkout required}" && pwd -P)
mkdir -p -- "${2:?new build directory required}"
build=$(cd -- "$2" && pwd -P)
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
test "$(git -C "$src" rev-parse HEAD)" = 0b341e582afbf9e1011f24744b554c96a3477eb5
test "$(git -C "$src/3rdparty/llama.cpp" rev-parse HEAD)" = 390c307752ab78fd8189f359d6954c9ba1be74af
test -z "$(git -C "$src" status --porcelain)"
test -z "$(git -C "$src/3rdparty/llama.cpp" status --porcelain)"
test ! -e "$build/CMakeCache.txt"
cmake -S "$src/3rdparty/llama.cpp" -B "$build" \
  -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DGGML_AVX2=ON \
  -DGGML_AVX512=OFF -DGGML_AVXVNNI=OFF -DGGML_AVX512_VBMI=OFF \
  -DGGML_AVX512_VNNI=OFF -DLLAMA_BUILD_TESTS=OFF \
  -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_SERVER=OFF \
  -DLLAMA_BUILD_TOOLS=OFF -DGGML_OPENMP=OFF
cmake --build "$build" --target ggml -j4
gcc -std=c11 -O2 -Wall -Wextra -Werror "$here/runner.c" \
  -o "$build/bitnet-runner" -L"$build/bin" -lggml-cpu -lggml-base -lm \
  -Wl,-rpath,"$build/bin"
sha256sum "$build/bitnet-runner" "$build/bin/libggml-cpu.so" "$build/bin/libggml-base.so"
