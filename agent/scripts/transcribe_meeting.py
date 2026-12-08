"""Isolated audio worker: CPU by default, optional verified CUDA Whisper."""
import argparse
from contextlib import nullcontext
import os
import time
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def emit(**event):
    print(json.dumps(event, ensure_ascii=False), flush=True)


def maximum_duration_seconds():
    from app.operational_limits import CAPTURE_DURATION_MS
    return CAPTURE_DURATION_MS / 1000


def assign_words(words, turns):
    """Assign each timed word to its largest speaker overlap, preserving turns."""
    rows = []
    for word in words:
        start, end = float(word.start), float(word.end)
        overlaps = [(max(0, min(end, t.end) - max(start, t.start)), t.speaker) for t in turns]
        best = max(overlaps, default=(0, -1))
        speaker = f"SPEAKER_{best[1] + 1:02d}" if best[0] > 0 else "UNKNOWN"
        text = word.word
        if rows and rows[-1]["speaker"] == speaker and start - rows[-1]["end"] < 1.5:
            rows[-1]["text"] += text
            rows[-1]["end"] = end
        else:
            rows.append({"start": start, "end": end, "speaker": speaker, "text": text})
    return rows


def load_diarizer(models, sherpa_onnx, audio, speakers, *, windowed=False):
    from scripts.meeting_nemotron import selected_backend, nemotron_turns

    backend = selected_backend(models, speakers)
    if backend == 'nemotron':
        directory = Path(os.environ.get('PB_MEETING_DIARIZATION_WORK_DIR', str(audio.parent)))
        return backend, lambda samples, callback=None: nemotron_turns(samples, models, directory)
    config = sherpa_onnx.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(model=models["segmentation"]),
            num_threads=4, provider="cpu"),
        embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=models["embedding"], num_threads=4, provider="cpu"),
        clustering=sherpa_onnx.FastClusteringConfig(num_clusters=-1 if windowed else speakers or -1, threshold=0.5),
        min_duration_on=0.3, min_duration_off=0.5)
    if not config.validate():
        raise ValueError("Modèles de séparation des voix invalides ; relancer l’installation audio.")
    diarizer = sherpa_onnx.OfflineSpeakerDiarization(config)
    def process(samples, callback=None):
        result = diarizer.process(samples) if callback is None else diarizer.process(samples, callback=callback)
        return result.sort_by_start_time()
    return backend, process


def main():
    import av
    import sherpa_onnx
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--speakers", type=int, default=0)
    parser.add_argument("--profile-key")
    args = parser.parse_args()
    models = json.loads((args.models / "models.json").read_text(encoding="utf-8"))
    from scripts.speech_runtime import device, configured_cuda_profile, profile_key, cuda_libraries
    profile = configured_cuda_profile(args.models, task="meeting") if device() == "cuda" else None
    if profile and args.profile_key != profile_key(profile):
        raise ValueError("La configuration CUDA audio a changé avant son chargement")
    if not profile and args.profile_key:
        raise ValueError("Une clé CUDA ne peut pas charger un worker CPU")
    with cuda_libraries(profile) if profile else nullcontext():
        from faster_whisper import WhisperModel
        from faster_whisper.audio import decode_audio
        transcribe_meeting(args, models, av, sherpa_onnx, WhisperModel, decode_audio, profile)


def transcribe_meeting(args, models, av, sherpa_onnx, WhisperModel, decode_audio, profile):
    maximum = maximum_duration_seconds()
    with av.open(str(args.audio)) as container:
        duration_hint = container.duration / av.time_base if container.duration else None
        if duration_hint and duration_hint > maximum:
            raise ValueError("Enregistrement supérieur à la capacité de capture de 12 heures.")
    emit(stage="decoding", progress=1,
         **({"duration_seconds": duration_hint} if duration_hint else {}))
    if duration_hint is None or duration_hint > 900:
        return transcribe_windowed(args, models, av, sherpa_onnx, WhisperModel,
                                   profile, duration_hint=duration_hint)
    samples = decode_audio(str(args.audio), sampling_rate=16000)
    duration = len(samples) / 16000
    if duration <= 0 or duration > maximum:
        raise ValueError("Audio vide ou durée supérieure à la capacité de capture.")
    if duration > 900:
        return transcribe_windowed(args, models, av, sherpa_onnx, WhisperModel,
                                   profile, duration_hint=duration)
    emit(stage="speakers", progress=5, duration_seconds=duration)
    backend, diarize = load_diarizer(models, sherpa_onnx, args.audio, args.speakers)
    def report(done, total):
        emit(stage="speakers", progress=5 + 30 * done / max(1, total))
        return 0
    turns = diarize(samples, report)
    del diarize
    emit(stage="transcribing", progress=35)
    model = load_whisper(models, WhisperModel, profile)
    segments, info = model.transcribe(samples, beam_size=5, language="fr", word_timestamps=True,
                                      vad_filter=True, condition_on_previous_text=False)
    rows = []
    for segment in segments:
        rows.extend(assign_words(segment.words or [], turns))
        emit(stage="transcribing", progress=min(98, 35 + 63 * segment.end / duration),
             processed_seconds=min(duration, segment.end))
    finish_transcription(rows, info.language, duration, diarization_backend=backend)


def load_whisper(models, WhisperModel, profile):
    if profile:
        import faster_whisper
        import ctranslate2
        from scripts.speech_runtime import construct_cuda_model, cuda_ready
        loaded_at = time.perf_counter()
        model, observed = construct_cuda_model(WhisperModel, profile,
            faster_whisper.__version__, ctranslate2.__version__)
        emit(**cuda_ready(profile, observed, time.perf_counter()-loaded_at,
                         {"enabled": False, "local_files_only": True, "network_isolation_verified": False}))
    else:
        model = WhisperModel(models["whisper"], device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True)
    return model


def finish_transcription(rows, language, duration, **details):
    grouped = []
    for row in rows:
        if not row['text'].strip():
            continue
        previous = grouped[-1] if grouped else None
        if (previous and previous['speaker'] == row['speaker']
                and row['start'] - previous['end'] < 1.5
                and len(previous['text']) + len(row['text']) <= 10_000):
            previous['text'] += row['text']
            previous['end'] = max(previous['end'], row['end'])
        else:
            grouped.append(dict(row))
    rows = [dict(row, id=f"seg-{i + 1}", text=row["text"].strip()) for i, row in enumerate(grouped)]
    if not rows:
        raise ValueError("Aucune parole exploitable détectée dans cet enregistrement.")
    emit(stage="transcribed", progress=100, processed_seconds=duration, duration_seconds=duration,
         result={"segments": rows, "language": language, **details})


def transcribe_windowed(args, models, av, sherpa_onnx, WhisperModel, profile, *,
                       duration_hint=None, window_seconds=900, overlap_seconds=60):
    # Sixty seconds overlap supplies thirty seconds of context around each ownership boundary.
    from types import SimpleNamespace
    from scripts.meeting_audio_windows import (
        cluster_speakers, decode_windows, owned_words, shared_speaker_time, speaker_prototypes,
    )

    embedding_config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
        model=models['embedding'], num_threads=4, provider='cpu')
    backend, diarize = load_diarizer(models, sherpa_onnx, args.audio, args.speakers, windowed=True)
    extractor = sherpa_onnx.SpeakerEmbeddingExtractor(embedding_config)
    model = load_whisper(models, WhisperModel, profile)
    features, feature_windows, rows = [], [], []
    shared_speech, previous_turns, previous_end = {}, [], 0.
    duration, count, language = 0., 0, 'fr'

    def progress(stage, seconds):
        denominator = duration_hint if duration_hint and duration_hint > 0 else seconds + window_seconds
        emit(stage=stage, progress=min(98, 5 + 90 * seconds / denominator),
             processed_seconds=seconds,
             **({'duration_seconds': duration_hint} if duration_hint else {}))

    windows = decode_windows(args.audio, av, window_seconds=window_seconds,
        overlap_seconds=overlap_seconds, maximum_seconds=maximum_duration_seconds())
    try:
        for window in windows:
            count += 1
            progress('speakers', window.bounds[0])
            turns = diarize(window.samples)
            prototypes = speaker_prototypes(window.samples, turns, extractor)
            local = {}
            for speaker, vector in prototypes.items():
                local[speaker] = len(features)
                features.append(vector)
                feature_windows.append(count)
            mapped_turns = [SimpleNamespace(start=t.start, end=t.end, speaker=local[t.speaker])
                            for t in turns if t.speaker in local]
            absolute_turns = [SimpleNamespace(start=t.start + window.offset,
                                              end=t.end + window.offset, speaker=t.speaker)
                              for t in mapped_turns]
            shared_speech.update(shared_speaker_time(previous_turns,
                [t for t in absolute_turns if t.start < previous_end]))
            previous_end = window.offset + window.duration
            previous_turns = [t for t in absolute_turns if t.end > previous_end - overlap_seconds]
            parts, info = model.transcribe(window.samples, beam_size=5, language='fr',
                word_timestamps=True, vad_filter=True, condition_on_previous_text=False)
            language = info.language
            for part in parts:
                kept = owned_words(part.words or [], window)
                for row in assign_words(kept, mapped_turns):
                    rows.append({**row, 'start': row['start'] + window.offset,
                                 'end': row['end'] + window.offset})
                progress('transcribing', min(window.bounds[1], window.offset + part.end))
            duration = window.offset + window.duration
    finally:
        windows.close()
    labels = cluster_speakers(features, sherpa_onnx, num_speakers=args.speakers,
                              windows=feature_windows, shared_speech=shared_speech)
    for row in rows:
        if row['speaker'] != 'UNKNOWN':
            index = int(row['speaker'].removeprefix('SPEAKER_')) - 1
            row['speaker'] = labels[index]
    finish_transcription(rows, language, duration, decode_windows=count,
                         diarization_scope='global_window_prototypes', diarization_backend=backend)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except Exception as exc:
        emit(error=f"{type(exc).__name__}: {exc}")
        sys.exit(1)
