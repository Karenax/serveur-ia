// AVX2 STREAM-like triad. Output counts two reads and one non-temporal write.
#include <windows.h>
#include <immintrin.h>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <thread>
#include <vector>
#include <atomic>

int main(int argc,char** argv) {
    const bool spread=argc>1 && std::strcmp(argv[1],"spread")==0;
    constexpr size_t n=64ull*1024*1024;
    float *a=(float*)_aligned_malloc(n*sizeof(float),64), *b=(float*)_aligned_malloc(n*sizeof(float),64),
          *c=(float*)_aligned_malloc(n*sizeof(float),64);
    if (!a || !b || !c) return 2;
    for (size_t i=0;i<n;++i) {a[i]=1; b[i]=2; c[i]=0;}
    std::puts("threads,rep,seconds,useful_GB_s");
    for (int threads : {1,4,8,16,32}) {
        for (int rep=0;rep<4;++rep) {
            std::atomic<int> ready{0};
            std::atomic<bool> go{false};
            std::vector<std::thread> pool;
            for (int t=0;t<threads;++t) {
                pool.emplace_back([&,t] {
                    const int core=spread ? ((t%4)*4+(t%16)/4) : t%16;
                    SetThreadAffinityMask(GetCurrentThread(), (DWORD_PTR)1 << (core*2+t/16));
                    ready.fetch_add(1);
                    while (!go.load(std::memory_order_acquire)) _mm_pause();
                    const auto mul=_mm256_set1_ps(3);
                    for (size_t off=n*t/threads;off<n*(t+1)/threads;off+=8) {
                        auto sum=_mm256_add_ps(_mm256_load_ps(a+off),_mm256_mul_ps(mul,_mm256_load_ps(b+off)));
                        _mm256_stream_ps(c+off,sum);
                    }
                    _mm_sfence();
                });
            }
            while (ready.load()!=threads) std::this_thread::yield();
            auto start=std::chrono::steady_clock::now();
            go.store(true,std::memory_order_release);
            for (auto& worker:pool) worker.join();
            double elapsed=std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
            if (c[rep]!=7) return 3;
            std::printf("%d,%d,%.8f,%.2f\n",threads,rep,elapsed,12.0*n/elapsed/1e9);
        }
    }
    _aligned_free(a);_aligned_free(b);_aligned_free(c);
}
