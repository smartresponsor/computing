# E03 BitNet baseline harness

Standalone artifact for the E03 receipt in
`docs/e03-bitnet-baseline.md`. It is not part of the
`computing-oracle` library crate and adds no dependency to it.
No BitNet code is copied here; `main.c` declares the two exported
kernel symbols and links a locally built `libggml-cpu` from a
checkout of `microsoft/BitNet` at pin
`0b341e582afbf9e1011f24744b554c96a3477eb5` (submodule
`3rdparty/llama.cpp` at `390c307752ab78fd8189f359d6954c9ba1be74af`).

To reproduce:

```bash
git clone https://github.com/microsoft/BitNet.git
cd BitNet && git checkout 0b341e582afbf9e1011f24744b554c96a3477eb5
git submodule update --init 3rdparty/llama.cpp
# AVX2-only build (lab-ISA proxy)
cmake -S 3rdparty/llama.cpp -B /tmp/bitnet-build-avx2 \
  -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DGGML_AVX2=ON \
  -DGGML_AVX512=OFF -DGGML_AVXVNNI=OFF -DGGML_AVX512_VBMI=OFF \
  -DGGML_AVX512_VNNI=OFF -DLLAMA_BUILD_TESTS=OFF \
  -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_SERVER=OFF \
  -DLLAMA_BUILD_TOOLS=OFF -DGGML_OPENMP=OFF
cmake --build /tmp/bitnet-build-avx2 --target ggml -j4
gcc -O2 -o /tmp/e03_avx2 main.c -L/tmp/bitnet-build-avx2/bin \
  -lggml-cpu -lggml-base -lm -Wl,-rpath,/tmp/bitnet-build-avx2/bin
/tmp/e03_avx2   # exactness vs i64 oracle, then raw metrics
```

For the native build replace the cmake flags with
`-DGGML_NATIVE=ON` and a different build directory.
