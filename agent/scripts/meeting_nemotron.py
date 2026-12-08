"""Local CPU diarization through the explicit NeMo-Speech.cpp executable.

Only absolute local GGUF/EXE paths are accepted. Audio is written as a temporary
16 kHz mono PCM WAV inside the caller directory and removed on every outcome.
No stdout, stderr or filesystem path is exposed; turns stay anonymous.
"""
from dataclasses import dataclass
import math
import os
import re
import subprocess
import tempfile
import wave

SAMPLE_RATE = 16000
MAX_AUDIO_SECONDS = 900
TIMEOUT_SECONDS = 300  # A 900 s window measures about 40 s on the reference CPU.
MAX_SPEAKERS = 8
RECORDING_ID = "kiara"
_LABEL = re.compile(r"speaker_([1-8])")


@dataclass(frozen=True, slots=True)
class NemotronTurn:
    start: float
    end: float
    speaker: int


def selected_backend(models, expected_speakers=0):
    if models.get("diarization") == "nemotron" and expected_speakers <= MAX_SPEAKERS:
        return "nemotron"
    return "sherpa"


def _local_file(value):
    if not isinstance(value, (str, os.PathLike)):
        return None
    path = os.fspath(value)
    return path if os.path.isabs(path) and os.path.isfile(path) else None


def _paths(models):
    if not hasattr(models, "get"):
        return None, None
    executable = _local_file(models.get("nemotron_executable"))
    model = _local_file(models.get("nemotron_model"))
    return executable, model


def nemotron_ready(models):
    """Report whether both configured absolute files exist; never raises."""
    try:
        executable, model = _paths(models)
        return bool(executable and model)
    except (OSError, ValueError):
        return False


def _write_wav(target, samples):
    import numpy as np

    audio = np.asarray(samples)
    if audio.ndim != 1 or not audio.size or not np.isfinite(audio).all():
        raise ValueError("Audio mono invalide")
    if audio.size / SAMPLE_RATE > MAX_AUDIO_SECONDS:
        raise ValueError("Fenêtre audio supérieure à la limite de diarisation")
    pcm = np.rint(np.clip(audio.astype(np.float32), -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(target), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(SAMPLE_RATE)
        stream.writeframes(pcm.tobytes())


def _speaker(label):
    match = _LABEL.fullmatch(label)
    if not match:
        raise ValueError("Étiquette de voix invalide")
    return int(match.group(1)) - 1


def _read_rttm(path, duration):
    turns = []
    with open(path, "r", encoding="utf-8-sig", newline="") as source:
        for raw in source:
            fields = raw.split()
            if not fields:
                continue
            if len(fields) != 10 or fields[0] != "SPEAKER" or fields[1] != RECORDING_ID:
                raise ValueError("Ligne RTTM invalide")
            try:
                channel = int(fields[2])
                start = float(fields[3])
                length = float(fields[4])
            except ValueError:
                raise ValueError("Ligne RTTM invalide") from None
            end = start + length
            if (channel < 1 or length <= 0 or not math.isfinite(start + end)
                    or start < 0 or end > duration + 0.02):
                raise ValueError("Horodatage de voix invalide")
            speaker = _speaker(fields[7])
            if start < duration:
                turns.append(NemotronTurn(start, min(end, duration), speaker))
    return sorted(turns, key=lambda turn: (turn.start, turn.end, turn.speaker))


def nemotron_turns(samples, models, directory):
    """Return sorted anonymous turns, or raise a path-free French error."""
    executable, model = _paths(models)
    if not executable or not model:
        raise ValueError("Diarisation locale non configurée")
    if not isinstance(directory, (str, os.PathLike)) or not os.path.isdir(directory):
        raise ValueError("Dossier temporaire invalide")
    import numpy as np

    duration = np.asarray(samples).size / SAMPLE_RATE
    with tempfile.TemporaryDirectory(dir=os.fspath(directory)) as work:
        audio = os.path.join(work, "window.wav")
        result = os.path.join(work, "turns.rttm")
        _write_wav(audio, samples)
        command = [executable, "diarize", audio, "--model", model,
                   "--device", "cpu", "--preset", "v3-offline",
                   "--format", "rttm", "--recording-id", RECORDING_ID,
                   "-o", result]
        try:
            completed = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, timeout=TIMEOUT_SECONDS,
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        except subprocess.TimeoutExpired:
            raise ValueError("Diarisation locale expirée") from None
        except OSError:
            raise ValueError("Démarrage de la diarisation locale impossible") from None
        if completed.returncode != 0 or not os.path.isfile(result):
            raise ValueError("Diarisation locale échouée")
        return _read_rttm(result, duration)
