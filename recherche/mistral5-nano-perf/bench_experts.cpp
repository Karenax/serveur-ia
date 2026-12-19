// Kiara research - NemoChonk perf
//
// Real-weight microbenchmark of the Maya CPU routed-expert kernels:
//   Maya-L (MXFP4)   -> nc::mxfp4_moe_cpu_batch
//   Maya-M (IQ3_S)   -> nc::iq_moe_cpu_batch
//
// One GGUF first shard is opened read-only; the real layer expert tensors
// (layers.N.experts.w1/w2, ne[2] == 512) are used in place, with no copy.
// Expert byte stride is nbytes / 512.
//
// 16 threads, T=1, 10 experts per batch, 20 hot repetitions on the same 10
// experts and 20 cold-RAM repetitions rotating over 64 experts (both pre-touched).
// Wall-clock only. Also reports the scalar nc::dequantize_row reference and the
// mxfp4_cpu_probe_gbps pool streaming probe. No TPS figure is derived here.
//
// Build:
//   cl /nologo /O2 /MD /EHsc bench_experts.cpp
//      /I "E:\Maya\src\nemochonk" /I "D:\Serveur IA\toolchain\cuda-12.4\include"
//      /Fe:...\bench_experts.exe /link nc_core.lib

#include "nc_cpu_iq_moe.h"
#include "nc_cpu_moe.h"
#include "nc_gguf.h"
#include "nc_quant.h"
#include "nc_threads.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

namespace {

constexpr int kThreads     = 16;
constexpr int kBatch       = 10;   // experts per batch
constexpr int kT           = 1;    // tokens per batch
constexpr int kL           = 768;  // latent width (w1 ne0 / w2 ne1)
constexpr int kFx          = 4096; // expert hidden width (w1 ne1 / w2 ne0)
constexpr int kReps        = 20;
constexpr int kTouchExperts = 64;

using clock_type = std::chrono::steady_clock;

double ms_since(clock_type::time_point t0) {
    return (double) std::chrono::duration_cast<std::chrono::nanoseconds>(clock_type::now() - t0).count() * 1e-6;
}

double median_ms(std::vector<double> v) {
    if (v.empty()) { return 0.0; }
    std::sort(v.begin(), v.end());
    const size_t n = v.size();
    return (n & 1) ? v[n / 2] : 0.5 * (v[n / 2 - 1] + v[n / 2]);
}

uint64_t fnv1a(const void * data, size_t n) {
    const uint8_t * p = (const uint8_t *) data;
    uint64_t h = 1469598103934665603ull;
    for (size_t i = 0; i < n; ++i) { h = (h ^ p[i]) * 1099511628211ull; }
    return h;
}

struct ExpertLayer {
    const nc::gguf_tensor * w1 = nullptr;
    const nc::gguf_tensor * w2 = nullptr;
    uint32_t type = 0;
    std::string prefix;
    size_t expert_bytes = 0;
};

const char * profile_name(const std::string & path) {
    if (path.find("Maya-L") != std::string::npos) { return "Maya-L"; }
    if (path.find("Maya-M") != std::string::npos) { return "Maya-M"; }
    return "unknown";
}

bool ends_with(const std::string & s, const char * suffix) {
    const size_t n = std::strlen(suffix);
    return s.size() >= n && s.compare(s.size() - n, n, suffix) == 0;
}

// Selects the first routed-expert layer whose w1/w2 have ne[2] == 512 and are MXFP4 or IQ3_S.
bool pick_layer(const nc::gguf_model_file & model, ExpertLayer & out) {
    for (const auto & t : model.tensors()) {
        if (!ends_with(t.name, ".experts.w1.weight") || t.n_dims != 3 || t.ne[2] != 512) { continue; }
        if (t.type != nc::T_MXFP4 && t.type != nc::T_IQ3_S) { continue; }

        const std::string prefix = t.name.substr(0, t.name.size() - std::strlen("w1.weight"));
        const nc::gguf_tensor * w2 = model.tensor(prefix + "w2.weight");
        if (!w2 || w2->n_dims != 3 || w2->ne[2] != 512 || w2->type != t.type) { continue; }

        out.w1 = &t;
        out.w2 = w2;
        out.type = t.type;
        out.prefix = prefix;
        return true;
    }
    return false;
}

// Faults in every page of the chosen experts, once, outside any measurement.
uint64_t pre_touch(const ExpertLayer & layer, const std::vector<int> & experts, size_t expert_bytes) {
    volatile uint64_t acc = 0;
    for (int e : experts) {
        const uint8_t * up = layer.w1->data + (size_t) e * expert_bytes;
        const uint8_t * dn = layer.w2->data + (size_t) e * expert_bytes;
        for (size_t off = 0; off < expert_bytes; off += 64) { acc += up[off] + dn[off]; }
    }
    return acc;
}

struct BatchShape {
    std::vector<int32_t> exp_off;
    std::vector<int32_t> pair_toks;
    std::vector<float>   pair_wts;
    std::vector<float>   latent;
    std::vector<float>   out;
};

BatchShape make_shape() {
    BatchShape s;
    s.exp_off.resize(kBatch + 1);
    s.pair_toks.assign(kBatch, 0);  // T=1: every pair routes to token 0
    s.pair_wts.resize(kBatch);
    s.latent.resize(kL);
    s.out.assign((size_t) kT * kL, 0.0f);

    float wsum = 0.0f;
    for (int k = 0; k < kBatch; ++k) {
        s.exp_off[k] = k;
        s.pair_wts[k] = 0.02f + 0.16f * (float) k / (float) (kBatch - 1);
        wsum += s.pair_wts[k];
    }
    s.exp_off[kBatch] = kBatch;
    for (int k = 0; k < kBatch; ++k) { s.pair_wts[k] /= wsum; }

    for (int i = 0; i < kL; ++i) {
        s.latent[i] = 0.5f * std::sin(0.017f * (float) i) + 0.25f * std::cos(0.031f * (float) i)
                    + 0.05f * (float) ((i % 7) - 3);
    }
    return s;
}

// Runs the real kernel for `experts` and returns the measured wall time in ms.
double time_batch(const ExpertLayer & layer, nc::thread_pool & pool, nc::CpuMoeScratch & mx,
                  nc::CpuIqMoeScratch & iq, BatchShape & s, const std::vector<int> & experts,
                  size_t expert_bytes) {
    const uint8_t * up_list[kBatch];
    const uint8_t * dn_list[kBatch];
    for (int k = 0; k < kBatch; ++k) {
        up_list[k] = layer.w1->data + (size_t) experts[k] * expert_bytes;
        dn_list[k] = layer.w2->data + (size_t) experts[k] * expert_bytes;
    }
    const uint8_t * const * up_ptrs[1] = { up_list };
    const uint8_t * const * dn_ptrs[1] = { dn_list };
    nc::thread_pool * pools[1] = { &pool };

    const clock_type::time_point t0 = clock_type::now();
    if (layer.type == nc::T_MXFP4) {
        nc::mxfp4_moe_cpu_batch(pools, 1, mx, kBatch, up_ptrs, dn_ptrs,
                                s.exp_off.data(), s.pair_toks.data(), s.pair_wts.data(),
                                s.latent.data(), s.out.data(), kT, kL, kFx);
    } else {
        nc::iq_moe_cpu_batch(pools, 1, iq, layer.type, layer.type, kBatch, up_ptrs, dn_ptrs,
                             s.exp_off.data(), s.pair_toks.data(), s.pair_wts.data(),
                             s.latent.data(), s.out.data(), kT, kL, kFx);
    }
    return ms_since(t0);
}

struct RefResult {
    double ns_per_row = 0.0;
    double mib_per_s   = 0.0;
    uint64_t checksum  = 0;
    int rows = 0;
};

// Scalar reference: nc::dequantize_row, plain loop, no SIMD lane and no dot product.
// Kept separate from the accelerated kernel figures above.
RefResult dequant_reference(const nc::gguf_tensor * t, const std::vector<int> & rows,
                            size_t expert_bytes, int expert_index) {
    RefResult r;
    const int64_t n = t->ne[0];
    if (n <= 0 || !nc::quant_can_dequantize(t->type)) { return r; }

    const uint64_t row_bytes = nc::row_bytes(t->type, n);
    std::vector<float> dst((size_t) n);
    const uint8_t * base = t->data + (size_t) expert_index * expert_bytes;

    double checksum = 0.0;
    int measured = 0;
    double total_ms = 0.0;
    for (int row : rows) {
        if (row < 0 || (int64_t) row >= t->ne[1]) { continue; }
        const uint8_t * src = base + (size_t) row * (size_t) row_bytes;
        nc::dequantize_row(t->type, src, dst.data(), n);
        if (measured == 0) { r.checksum = fnv1a(dst.data(), (size_t) n * sizeof(float)); }
        for (int64_t i = 0; i < n; ++i) { checksum += dst[i]; }
        const clock_type::time_point t0 = clock_type::now();
        for (int rep = 0; rep < 10; ++rep) { nc::dequantize_row(t->type, src, dst.data(), n); }
        total_ms += ms_since(t0) / 10.0;
        ++measured;
    }
    if (measured > 0) {
        r.rows      = measured;
        r.ns_per_row = total_ms * 1e6 / (double) measured;
        r.mib_per_s  = (double) measured * (double) row_bytes / (total_ms * 1e-3) / (1024.0 * 1024.0);
    }
    (void) checksum;
    return r;
}

}  // namespace

int main(int argc, char ** argv) {
    if (argc < 2) {
        std::fprintf(stderr, "usage: bench_experts <GGUF first shard>\n");
        return 2;
    }
    const std::string path = argv[1];

    std::unique_ptr<nc::gguf_model_file> model;
    try {
        model = nc::gguf_model_file::open(path);
    } catch (const std::exception & e) {
        std::fprintf(stderr, "open failed: %s\n", e.what());
        return 2;
    }

    ExpertLayer layer;
    if (!pick_layer(*model, layer)) {
        std::fprintf(stderr, "no routed-expert layer with w1/w2 ne[2]=512 (MXFP4 or IQ3_S) found in %s\n",
                     path.c_str());
        return 3;
    }

    const size_t expert_bytes = (size_t) (layer.w1->nbytes / 512);
    const uint64_t up_row = nc::row_bytes(layer.type, kL);
    const uint64_t dn_row = nc::row_bytes(layer.type, kFx);
    const size_t up_expert = (size_t) up_row * (size_t) kFx;
    const size_t dn_expert = (size_t) dn_row * (size_t) kL;

    if (layer.w1->nbytes % 512 != 0 || layer.w2->nbytes % 512 != 0 || up_expert != expert_bytes ||
        dn_expert != expert_bytes) {
        std::fprintf(stderr, "expert stride mismatch: w1 nbytes=%llu w2 nbytes=%llu up=%llu dn=%llu\n",
                     (unsigned long long) layer.w1->nbytes, (unsigned long long) layer.w2->nbytes,
                     (unsigned long long) up_expert, (unsigned long long) dn_expert);
        return 4;
    }

    const double logical_bytes_expert = 2.0 * (double) expert_bytes;

    // Deterministic expert sets: 64 distinct indices, stride 7 is coprime with 512.
    std::vector<int> touched(kTouchExperts);
    for (int k = 0; k < kTouchExperts; ++k) { touched[k] = (k * 7) % 512; }
    std::vector<int> hot(touched.begin(), touched.begin() + kBatch);

    std::string layer_label = layer.prefix;
    if (!layer_label.empty() && layer_label.back() == '.') { layer_label.pop_back(); }

    std::printf("profile=%s type=%s layer=%s\n", profile_name(path), nc::type_name(layer.type),
                layer_label.c_str());
    std::printf("up_tensor=%s dn_tensor=%s expert_bytes=%zu threads=%d T=%d batch_experts=%d\n",
                layer.w1->name.c_str(), layer.w2->name.c_str(), expert_bytes, kThreads, kT, kBatch);
    std::printf("logical_bytes_per_expert=%.0f hot_experts=%d touched_experts=%d reps=%d\n",
                logical_bytes_expert, kBatch, kTouchExperts, kReps);

    const uint64_t touch_acc = pre_touch(layer, touched, expert_bytes);
    std::printf("pre_touch_checksum=%llu\n", (unsigned long long) touch_acc);

    nc::thread_pool pool(kThreads);
    nc::CpuMoeScratch mx;
    nc::CpuIqMoeScratch iq;
    BatchShape shape = make_shape();

    // Warm-up, then hot-cache measurement on the same 10 experts.
    (void) time_batch(layer, pool, mx, iq, shape, hot, expert_bytes);
    std::vector<double> hot_ms;
    hot_ms.reserve(kReps);
    for (int r = 0; r < kReps; ++r) {
        hot_ms.push_back(time_batch(layer, pool, mx, iq, shape, hot, expert_bytes));
    }
    const double hot_med = median_ms(hot_ms);

    // Cold-RAM measurement: 10-expert windows rotating over the 64 pre-touched experts.
    std::vector<double> cold_ms;
    cold_ms.reserve(kReps);
    std::vector<int> window(kBatch);
    for (int r = 0; r < kReps; ++r) {
        const int base = (r * kBatch) % kTouchExperts;
        for (int k = 0; k < kBatch; ++k) { window[k] = touched[(base + k) % kTouchExperts]; }
        cold_ms.push_back(time_batch(layer, pool, mx, iq, shape, window, expert_bytes));
    }
    const double cold_med = median_ms(cold_ms);

    double out_sum = 0.0;
    for (float v : shape.out) { out_sum += (double) v; }
    const uint64_t out_hash = fnv1a(shape.out.data(), shape.out.size() * sizeof(float));

    const char * tier = (layer.type == nc::T_MXFP4) ? nc::mxfp4_cpu_tier_name() : nc::iq_cpu_tier_name();

    std::printf("hot median_ms=%.4f ms_per_expert=%.4f gib_s=%.3f\n", hot_med, hot_med / kBatch,
                (logical_bytes_expert * kBatch / (hot_med * 1e-3)) / (1024.0 * 1024.0 * 1024.0));
    std::printf("cold median_ms=%.4f ms_per_expert=%.4f gib_s=%.3f\n", cold_med, cold_med / kBatch,
                (logical_bytes_expert * kBatch / (cold_med * 1e-3)) / (1024.0 * 1024.0 * 1024.0));
    std::printf("checksum out_sum=%.6f out_fnv1a=0x%016llx tier=%s\n", out_sum,
                (unsigned long long) out_hash, tier);

    // Scalar dequantize_row reference, on the same weights and real rows, expert 0.
    const std::vector<int> up_rows  = { 0, 1, 100, 511, 2047, 4095 };
    const std::vector<int> dn_rows  = { 0, 1, 100, 511, 767 };
    const RefResult ref_up = dequant_reference(layer.w1, up_rows, expert_bytes, 0);
    const RefResult ref_dn = dequant_reference(layer.w2, dn_rows, expert_bytes, 0);
    std::printf("reference=dequantize_row_scalar_not_kernel rows_up=%d ns_per_row=%.1f mib_s=%.1f "
                "fnv1a=0x%016llx\n",
                ref_up.rows, ref_up.ns_per_row, ref_up.mib_per_s, (unsigned long long) ref_up.checksum);
    std::printf("reference=dequantize_row_scalar_not_kernel rows_dn=%d ns_per_row=%.1f mib_s=%.1f "
                "fnv1a=0x%016llx\n",
                ref_dn.rows, ref_dn.ns_per_row, ref_dn.mib_per_s, (unsigned long long) ref_dn.checksum);

    nc::thread_pool * pools[1] = { &pool };
    const double probe = nc::mxfp4_cpu_probe_gbps(pools, 1, kL, kFx);
    std::printf("mxfp4_cpu_probe_gbps=%.2f (pool streaming probe, cold RAM)\n", probe);

    return 0;
}
