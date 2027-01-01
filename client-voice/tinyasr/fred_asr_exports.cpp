// Public C entry points of the voice library: the Rust static library keeps
// the work, these exports make it reachable from ctypes (Windows dictation and
// conversation) and from the Android library, with the documented ABI.
// The export attribute comes from fred_asr.h so declaration and definition
// agree.
#include "fred_asr.h"

namespace {
// The authoritative pass always decodes with the model's full context.
constexpr int BEAM = 4;
}

extern "C" {
void* fred_asr_load(const char* path,int threads) {
    return fred_asr_model_load(path,threads);
}
int fred_asr_decode(void* engine,const float* pcm,int count,char* out,int capacity) {
    return fred_asr_model_decode(engine,pcm,count,BEAM,out,capacity);
}
void fred_asr_free(void* engine) {fred_asr_model_free(engine);}
}
