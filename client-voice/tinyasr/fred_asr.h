#pragma once
/* TinyASR recognition behind the Kiara voice engine (client-voice/tinyasr).
 * Linked into fredvoice.dll / libfredvoice.so, which exports the three
 * functions below: the Windows dictation (local_voice.py, recognition.py),
 * the conversation worker and fred_voice.cpp all use this one engine.
 *
 * A handle keeps the loaded model for as long as it lives; every call runs on
 * the calling thread. Decoded text is UTF-8, written NUL-terminated.
 */
#include <stdint.h>
#if defined(_WIN32)
#define FRED_ASR_EXPORT __declspec(dllexport)
#else
#define FRED_ASR_EXPORT __attribute__((visibility("default")))
#endif
#ifdef __cplusplus
extern "C" {
#endif

/* Loads a gzip TinyASR model (fr-de.tzf.gz) and returns its handle; null when
 * the file is missing, corrupt or without French. threads: 1..16 decoders. */
FRED_ASR_EXPORT void* fred_asr_load(const char* path_utf8, int threads);

/* Recognizes one utterance of 16 kHz mono float samples (count) in French,
 * with the full model context and beam 4. Returns the UTF-8 length written to
 * out (without the terminator), or -1 on error or when capacity is too small. */
FRED_ASR_EXPORT int fred_asr_decode(void* engine, const float* pcm, int count, char* out, int capacity);

/* Releases the model; call it once, with no decode running. */
FRED_ASR_EXPORT void fred_asr_free(void* engine);

/* Internal entry points of the Rust static library (fred_voice.cpp picks the
 * beam width: 4 for the authoritative pass, 1 for the live previews). */
void* fred_asr_model_load(const char* path_utf8, int threads);
int fred_asr_model_decode(void* engine, const float* pcm, int count, int beam, char* out, int capacity);
void fred_asr_model_free(void* engine);

#ifdef __cplusplus
}
#endif
