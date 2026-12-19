// Kiara research - NemoChonk perf
//
// CUPTI activity trace injected into a CUDA process through CUDA_INJECTION64_PATH.
// CUDA loads this DLL and calls InitializeInjection() once the driver is up.
//
// Trace: CONCURRENT_KERNEL (CUpti_ActivityKernel9) and MEMCPY (CUpti_ActivityMemcpy5).
// Output: tab-separated values in MAYA_CUPTI_TRACE_FILE (default maya_cupti.tsv in cwd):
//   kind  start_ns  end_ns  name  bytes  copy_kind
// start_ns/end_ns are Unix epoch nanoseconds: the CUPTI clock is anchored once with
// cuptiGetTimestamp() against GetSystemTimePreciseAsFileTime().
//
// Buffers are flushed by a periodic thread every 250 ms (cuptiActivityFlushAll(0)),
// which also covers process exit: no detours, no atexit handler.
//
// Build (CUDA 12.4 + CUPTI 12.4.127):
//   cl /nologo /O2 /MD /EHsc /LD trace_cupti.cpp
//      /I "D:\temp\maya-nemochonk-instrumentation\include"
//      /I "D:\Serveur IA\toolchain\cuda-12.4\include"
//      "/Fe:...\maya_cupti_trace.dll"
//      /link /LIBPATH:"D:\temp\maya-nemochonk-instrumentation\lib" cupti.lib

#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#include <chrono>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <string>
#include <thread>

#include <cuda.h>
#include <cupti.h>

namespace {

constexpr size_t kBufferSize = 1024 * 1024;      // 1 MiB per activity buffer
constexpr DWORD  kFlushPeriodMs = 250;
constexpr uint64_t kFiletimeUnixEpoch = 116444736000000000ull;  // 1601-01-01 -> 1970-01-01, in 100 ns

struct TraceState {
    std::mutex   init_mutex;
    std::mutex   write_mutex;
    FILE *       out          = nullptr;
    uint64_t     epoch_offset = 0;      // unix_ns = cupti_ts + epoch_offset
    bool         clock_ok     = false;
    uint64_t     total_dropped = 0;
    bool         started      = false;
};

// Deliberately leaked: CUPTI callbacks and the flush thread may still run at process exit.
TraceState & state() {
    static TraceState * s = new TraceState();
    return *s;
}

void write_line(const char * fmt, ...) {
    TraceState & st = state();
    if (!st.out) { return; }
    std::lock_guard<std::mutex> lock(st.write_mutex);
    va_list args;
    va_start(args, fmt);
    std::vfprintf(st.out, fmt, args);
    va_end(args);
}

void write_note(const char * text, CUptiResult res) {
    write_line("# %s (cupti result %d)\n", text, (int) res);
    std::lock_guard<std::mutex> lock(state().write_mutex);
    if (state().out) { std::fflush(state().out); }
}

void CUPTIAPI on_buffer_requested(uint8_t ** buffer, size_t * size, size_t * max_num_records) {
    uint8_t * mem = (uint8_t *) _aligned_malloc(kBufferSize, 64);
    if (!mem) {
        *buffer = nullptr;
        *size   = 0;
        *max_num_records = 0;
        return;
    }
    *buffer = mem;
    *size   = kBufferSize;
    *max_num_records = 0;
}

void flush_dropped() {
    TraceState & st = state();
    size_t dropped = 0;
    if (cuptiActivityGetNumDroppedRecords(0, 0, &dropped) != CUPTI_SUCCESS) { return; }
    // The count is relative to the previous call and reset by it.
    if (dropped > 0) {
        st.total_dropped += dropped;
        write_line("# dropped_records=%llu total=%llu\n", (unsigned long long) dropped,
                   (unsigned long long) st.total_dropped);
    }
}

void CUPTIAPI on_buffer_completed(CUcontext context, uint32_t streamId, uint8_t * buffer, size_t size,
                                  size_t valid_size) {
    (void) context;
    (void) streamId;
    if (buffer && valid_size > 0) {
        CUpti_Activity * record = nullptr;
        while (cuptiActivityGetNextRecord(buffer, valid_size, &record) == CUPTI_SUCCESS) {
            if (!record) { break; }
            switch (record->kind) {
                case CUPTI_ACTIVITY_KIND_CONCURRENT_KERNEL: {
                    const CUpti_ActivityKernel9 * k = (const CUpti_ActivityKernel9 *) record;
                    const uint64_t start = (uint64_t) k->start + state().epoch_offset;
                    const uint64_t end   = (uint64_t) k->end + state().epoch_offset;
                    write_line("kernel\t%llu\t%llu\t%s\t0\t0\n",
                               (unsigned long long) start, (unsigned long long) end,
                               k->name ? k->name : "");
                    break;
                }
                case CUPTI_ACTIVITY_KIND_MEMCPY: {
                    const CUpti_ActivityMemcpy5 * m = (const CUpti_ActivityMemcpy5 *) record;
                    const uint64_t start = (uint64_t) m->start + state().epoch_offset;
                    const uint64_t end   = (uint64_t) m->end + state().epoch_offset;
                    // copyKind is a CUpti_ActivityMemcpyKind value; bytes is the transfer size.
                    write_line("memcpy\t%llu\t%llu\tmemcpy\t%llu\t%u\n",
                               (unsigned long long) start, (unsigned long long) end,
                               (unsigned long long) m->bytes, (unsigned) m->copyKind);
                    break;
                }
                default:
                    break;
            }
        }
    }

    if (size > 0) { _aligned_free(buffer); }

    flush_dropped();
    if (state().out) {
        std::lock_guard<std::mutex> lock(state().write_mutex);
        std::fflush(state().out);
    }
}

void anchor_clock() {
    TraceState & st = state();

    uint64_t cupti_ns = 0;
    CUptiResult res = cuptiGetTimestamp(&cupti_ns);
    if (res != CUPTI_SUCCESS) {
        write_note("cuptiGetTimestamp failed, timestamps left in CUPTI timebase", res);
        return;
    }

    FILETIME ft;
    GetSystemTimePreciseAsFileTime(&ft);
    const uint64_t ft100 = ((uint64_t) ft.dwHighDateTime << 32) | ft.dwLowDateTime;
    const uint64_t unix_ns = (ft100 - kFiletimeUnixEpoch) * 100ull;

    // Anchor at the moment the CUPTI reading was taken; the two calls are a few hundred ns apart.
    st.epoch_offset = unix_ns - cupti_ns;
    st.clock_ok     = true;
}

void flush_thread_main() {
    for (;;) {
        std::this_thread::sleep_for(std::chrono::milliseconds(kFlushPeriodMs));
        if (!state().started) { continue; }
        cuptiActivityFlushAll(0);
    }
}

}  // namespace

extern "C" __declspec(dllexport) int InitializeInjection(void) {
    TraceState & st = state();
    std::lock_guard<std::mutex> lock(st.init_mutex);
    if (st.started) { return 1; }

    const char * path = std::getenv("MAYA_CUPTI_TRACE_FILE");
    if (!path || !*path) { path = "maya_cupti.tsv"; }
    st.out = std::fopen(path, "wb");
    if (!st.out) { return 0; }
    std::fprintf(st.out, "kind\tstart_ns\tend_ns\tname\tbytes\tcopy_kind\n");
    std::fflush(st.out);

    anchor_clock();

    CUptiResult res = cuptiActivityRegisterCallbacks(on_buffer_requested, on_buffer_completed);
    if (res != CUPTI_SUCCESS) {
        write_note("cuptiActivityRegisterCallbacks failed", res);
        return 0;
    }

    res = cuptiActivityEnable(CUPTI_ACTIVITY_KIND_CONCURRENT_KERNEL);
    if (res != CUPTI_SUCCESS) {
        write_note("cuptiActivityEnable(CONCURRENT_KERNEL) failed", res);
        return 0;
    }
    res = cuptiActivityEnable(CUPTI_ACTIVITY_KIND_MEMCPY);
    if (res != CUPTI_SUCCESS) {
        write_note("cuptiActivityEnable(MEMCPY) failed", res);
        return 0;
    }

    st.started = true;

    // One detached flush thread: guarantees pending records reach the file without
    // depending on a Windows exit detour, and without any instrumented timing path.
    std::thread(flush_thread_main).detach();
    return 1;
}
