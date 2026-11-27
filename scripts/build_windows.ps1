param([switch]$Portable)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
if ($Portable) {
    $zig = Join-Path $PWD '.tools\python\ziglang\zig.exe'
    if (!(Test-Path -LiteralPath $zig)) { throw 'Portable Zig not found. See README for setup.' }
    $env:ZIG_GLOBAL_CACHE_DIR = Join-Path $PWD '.tools\zig-cache'
    $env:ZIG_LOCAL_CACHE_DIR = Join-Path $PWD '.tools\zig-local'
    New-Item -ItemType Directory -Force -Path build | Out-Null
    $common = @('-std=c++17', '-O2', '-Wall', '-Wextra', '-Iinclude', '-I.deps', '-I.deps/Crow-1.3.4/include', '-I.deps/asio-asio-1-30-2/asio/include', '-DASIO_STANDALONE', '-DCROW_ENFORCE_WS_SPEC', '-DPS_PORTABLE_ZIG')
    foreach ($target in @(@('src/server.cpp', 'search_server'), @('src/cli.cpp', 'search'), @('tests/core_tests.cpp', 'core_tests'))) {
        & $zig c++ @common $target[0] -lws2_32 -lmswsock -o "build/$($target[1]).exe"
        if ($LASTEXITCODE -ne 0) { throw "Build failed: $($target[1])" }
    }
    & './build/core_tests.exe'
    if ($LASTEXITCODE -ne 0) { throw 'Core tests failed' }
} else {
    cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
    if ($LASTEXITCODE -ne 0) { throw 'CMake configure failed' }
    cmake --build build --config Release -j 2
    if ($LASTEXITCODE -ne 0) { throw 'C++ build failed' }
    ctest --test-dir build -C Release --output-on-failure
    if ($LASTEXITCODE -ne 0) { throw 'Core tests failed' }
}
