//! Kiara voice engine: the TinyASR French decoder behind the C ABI declared in
//! `fred_asr.h`, shared by the Windows DLL and the Android library.
//!
//! The recognizer travels as a gzip file (`fr-de.tzf.gz`) and is decompressed
//! when loaded; Silero VAD is compiled in, so a client only ships the language
//! model. Recognition always runs on the caller's thread, with the threads the
//! caller gives, in French with the full model context (beam 4; previews use
//! greedy decoding, which is what the live dictation shows while you speak).

use std::ffi::{CStr, c_char, c_void};
use std::io::Read;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::ptr;
use std::slice;

/// Silero VAD, gzip, verified by `build.rs` before it is embedded.
const VAD_GZIP: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/silero_vad.onnx.gz"));
/// One language per recognition; the shipped model is `fr-de`.
const LANGUAGE: &str = "fr";
/// Beam width of the authoritative full-context pass.
const BEAM: usize = 4;
/// Recognition never splits the work over more threads than this.
const MAX_THREADS: i32 = 16;

struct Engine {
    models: tinyasr::Models,
}

fn gunzip(data: &[u8]) -> Result<Vec<u8>, String> {
    let mut decoder = flate2::read::GzDecoder::new(data);
    let mut plain = Vec::with_capacity(data.len() + data.len() / 2);
    decoder.read_to_end(&mut plain).map_err(|error| format!("flux compressé illisible: {error}"))?;
    Ok(plain)
}

fn open(path: &str, threads: i32) -> Result<Engine, String> {
    let compressed = std::fs::read(path).map_err(|error| format!("modèle illisible: {error}"))?;
    let recognizer = gunzip(&compressed)?;
    let vad = gunzip(VAD_GZIP)?;
    let mut models = tinyasr::Models::load(tinyasr::Files { asr: &recognizer, vad: &vad })
        .map_err(|error| format!("modèle refusé: {error}"))?;
    if !models.langs().iter().any(|code| code.eq_ignore_ascii_case(LANGUAGE)) {
        return Err(format!("le modèle ne contient pas le français: {}", models.langs().join(", ")));
    }
    models.set_threads(threads.clamp(1, MAX_THREADS) as usize);
    Ok(Engine { models })
}

fn decode(engine: &Engine, pcm: &[f32], beam: usize) -> Result<String, String> {
    let mut file = tinyasr::Transcription::new(&engine.models, LANGUAGE, beam)?;
    file.push(pcm);
    file.finish();
    let mut text = String::with_capacity(256);
    for words in file.by_ref() {
        for word in words {
            let piece = word.text.trim();
            if piece.is_empty() {
                continue;
            }
            if !text.is_empty() && !word.join {
                text.push(' ');
            }
            text.push_str(piece);
        }
    }
    Ok(text)
}

/// Copies `text` into a caller buffer, UTF-8, NUL-terminated; the byte length
/// without the terminator, or -1 when the buffer is too small or absent.
unsafe fn write_text(text: &str, out: *mut c_char, capacity: i32) -> i32 {
    if out.is_null() || capacity < 1 {
        return -1;
    }
    let capacity = capacity as usize;
    if text.len() + 1 > capacity {
        return -1;
    }
    unsafe {
        ptr::copy_nonoverlapping(text.as_ptr(), out as *mut u8, text.len());
        *out.add(text.len()) = 0;
    }
    text.len() as i32
}

/// Loads a gzip TinyASR model (fr-de.tzf.gz); null when it cannot be used.
/// `fred_asr_load` (fred_asr_exports.cpp) is the exported entry point.
///
/// # Safety: `path` is null or a NUL-terminated UTF-8 path.
#[no_mangle]
pub unsafe extern "C" fn fred_asr_model_load(path: *const c_char, threads: i32) -> *mut c_void {
    if path.is_null() {
        return ptr::null_mut();
    }
    let path = unsafe { CStr::from_ptr(path) }.to_str().unwrap_or("");
    if path.is_empty() {
        return ptr::null_mut();
    }
    match catch_unwind(AssertUnwindSafe(|| open(path, threads))) {
        Ok(Ok(engine)) => Box::into_raw(Box::new(engine)) as *mut c_void,
        Ok(Err(error)) => {
            eprintln!("fred_asr_model_load: {error}");
            ptr::null_mut()
        }
        Err(_) => {
            eprintln!("fred_asr_model_load: le moteur s'est arrêté sur une erreur interne");
            ptr::null_mut()
        }
    }
}

/// Recognizes a whole utterance (16 kHz mono float) with an explicit beam width
/// (4: the model's full context, the authoritative pass; 1: greedy previews).
/// Returns the UTF-8 length, or -1 on error or when the buffer is too small.
/// `fred_asr_decode` (fred_asr_exports.cpp) forwards here with beam 4.
///
/// # Safety: `engine` comes from `fred_asr_load`, `pcm` holds `count` samples,
/// `out` has `capacity` writable bytes.
#[no_mangle]
pub unsafe extern "C" fn fred_asr_model_decode(
    engine: *mut c_void,
    pcm: *const f32,
    count: i32,
    beam: i32,
    out: *mut c_char,
    capacity: i32,
) -> i32 {
    if engine.is_null() || out.is_null() || capacity < 1 || count < 0 {
        return -1;
    }
    if pcm.is_null() {
        return -1;
    }
    if count == 0 {
        return unsafe { write_text("", out, capacity) };
    }
    let engine = unsafe { &*(engine as *const Engine) };
    let samples = unsafe { slice::from_raw_parts(pcm, count as usize) };
    let beam = beam.clamp(1, BEAM as i32) as usize;
    match catch_unwind(AssertUnwindSafe(|| decode(engine, samples, beam))) {
        Ok(Ok(text)) => unsafe { write_text(&text, out, capacity) },
        Ok(Err(error)) => {
            eprintln!("fred_asr_model_decode: {error}");
            -1
        }
        Err(_) => {
            eprintln!("fred_asr_model_decode: le moteur s'est arrêté sur une erreur interne");
            -1
        }
    }
}

/// Releases a handle from `fred_asr_load`.
///
/// # Safety: `engine` is null or a handle from `fred_asr_load`, used once.
#[no_mangle]
pub unsafe extern "C" fn fred_asr_model_free(engine: *mut c_void) {
    if engine.is_null() {
        return;
    }
    drop(unsafe { Box::from_raw(engine as *mut Engine) });
}
