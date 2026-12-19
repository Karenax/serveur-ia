// llama.cpp b13382. Use its public split-file API to avoid moving GGUF shards.
#include <windows.h>
#include "llama.h"
#include <chrono>
#include <cstdio>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

template<class T> T symbol(HMODULE lib, const char* name) {
    auto entry = GetProcAddress(lib, name);
    if (!entry) throw std::runtime_error(name);
    return reinterpret_cast<T>(entry);
}
#define API(lib, name) auto name = symbol<decltype(&::name)>(lib, #name)
int main(int argc, char** argv) try {
    if (argc != 9) throw std::runtime_error("inspect or path to prompt IDs, then 7 ordered GGUF paths");
    auto ggml = LoadLibraryA("ggml.dll");
    auto base = LoadLibraryA("ggml-base.dll");
    auto llama = LoadLibraryA("llama.dll");
    if (!ggml || !base || !llama) throw std::runtime_error("DLL unavailable");
    API(ggml, ggml_backend_load_all_from_path);
    API(ggml, ggml_backend_dev_by_name);
    API(base, ggml_backend_dev_buffer_type);
    API(llama, llama_model_default_params);
    API(llama, llama_model_load_from_splits);
    API(llama, llama_context_default_params);
    API(llama, llama_init_from_model);
    API(llama, llama_batch_get_one);
    API(llama, llama_decode);
    API(llama, llama_synchronize);
    API(llama, llama_sampler_init_greedy);
    API(llama, llama_sampler_sample);
    API(llama, llama_model_get_vocab);
    API(llama, llama_vocab_is_eog);
    API(llama, llama_free);
    API(llama, llama_model_free);
    API(llama, llama_sampler_free);
    ggml_backend_load_all_from_path(".");
    auto cpu=ggml_backend_dev_by_name("CPU");
    if (!cpu) throw std::runtime_error("CPU backend unavailable");
    const bool inspect=std::string(argv[1])=="inspect";
    auto params=llama_model_default_params();
    params.load_mode=LLAMA_LOAD_MODE_MMAP;
    params.lazy_mode=LLAMA_LAZY_MODE_ON;
    params.use_extra_bufts=false;
    params.no_alloc=inspect;
    auto buffer=ggml_backend_dev_buffer_type(cpu);
    llama_model_tensor_buft_override overrides[]={{".*(_exps|engram).*",buffer},{nullptr,nullptr}};
    params.tensor_buft_overrides=overrides;
    params.n_gpu_layers=inspect ? 0 : 99;
    params.split_mode=LLAMA_SPLIT_MODE_NONE;
    const char* parts[7];
    for (int i=0;i<7;++i) parts[i]=argv[i+2];
    auto model=llama_model_load_from_splits(parts,7,params);
    if (!model) throw std::runtime_error("Model loading failed");
    if (!inspect) {
        auto setup=llama_context_default_params();
        setup.n_ctx=32768;
        setup.n_threads=8;
        setup.n_threads_batch=8;
        auto ctx=llama_init_from_model(model,setup);
        if (!ctx) throw std::runtime_error("Context creation failed");
        std::ifstream input(argv[1]);
        std::vector<llama_token> ids;
        for (llama_token id;input>>id;) ids.push_back(id);
        if (ids.empty() || ids.size()>setup.n_batch) throw std::runtime_error("Invalid prompt");
        const auto start=std::chrono::steady_clock::now();
        if (llama_decode(ctx,llama_batch_get_one(ids.data(),static_cast<int>(ids.size())))) throw std::runtime_error("Prefill");
        llama_synchronize(ctx);
        const auto ready=std::chrono::steady_clock::now();
        auto greedy=llama_sampler_init_greedy();
        const auto vocab=llama_model_get_vocab(model);
        std::vector<llama_token> generated;
        int n=0;
        for (;n<192;++n) {
            auto id=llama_sampler_sample(greedy,ctx,-1);
            if (llama_vocab_is_eog(vocab,id)) break;
            generated.push_back(id);
            if (llama_decode(ctx,llama_batch_get_one(&id,1))) throw std::runtime_error("Decode");
        }
        llama_synchronize(ctx);
        const auto end=std::chrono::steady_clock::now();
        std::printf("{\"prompt_n\":%zu,\"decode_n\":%d,\"prefill_s\":%.6f,\"decode_s\":%.6f,\"token_ids\":[",ids.size(),n,
                    std::chrono::duration<double>(ready-start).count(),std::chrono::duration<double>(end-ready).count());
        for (size_t i=0;i<generated.size();++i) std::printf("%s%d",i ? "," : "",generated[i]);
        std::puts("]}");
        llama_sampler_free(greedy);
        llama_free(ctx);
    }
    llama_model_free(model);
    return 0;
} catch(const std::exception& e) {std::fprintf(stderr,"%s\n",e.what());return 2;}
