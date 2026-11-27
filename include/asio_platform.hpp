#pragma once
// Zig 0.13 does not define the legacy _MT flag used by Asio's thread detection.
// Explicitly enable Asio's native Win32 backend for this optional toolchain.
// Normal MSVC/GCC/Linux builds use upstream feature detection unchanged.
#if defined(_WIN32) && defined(PS_PORTABLE_ZIG)
#define ASIO_HAS_THREADS 1
#endif
#include <asio/detail/config.hpp>
#if defined(_WIN32) && defined(PS_PORTABLE_ZIG)
#undef ASIO_HAS_PTHREADS
#endif
#include <asio.hpp>
