"""Render English speech and collect phoneme/word marks from the same synthesis pass."""
import bisect
import ctypes as C
import ctypes.util
import os
from pathlib import Path
import re
import wave


class EventId(C.Union):
    _fields_ = [("number", C.c_int), ("name", C.c_char_p), ("phoneme", C.c_char * 8)]


class Event(C.Structure):
    _fields_ = [("type", C.c_int), ("unique_identifier", C.c_uint),
                ("text_position", C.c_int), ("length", C.c_int), ("audio_position", C.c_int),
                ("sample", C.c_int), ("user_data", C.c_void_p), ("id", EventId)]


def speech_library():
    library = os.getenv("GNM_ESPEAK_LIBRARY")
    if not library and os.name=="nt":
        local = Path(os.environ["ProgramFiles"])/"eSpeak NG"/"libespeak-ng.dll"
        library = str(local) if local.is_file() else ctypes.util.find_library("libespeak-ng")
    elif not library:
        library = ctypes.util.find_library("espeak-ng")
    return library


def synthesize(sentence, filename):
    """Call from the generation worker. eSpeak's callback and voice are process-global."""
    library = speech_library()
    if not library:
        raise RuntimeError("English speech requires libespeak-ng.")
    lib = C.CDLL(library)
    data_root = os.getenv("GNM_ESPEAK_DATA")
    if not data_root and os.name=="nt" and (Path(library).parent/"espeak-ng-data").is_dir():
        data_root = str(Path(library).parent)
    lib.espeak_Initialize.argtypes = [C.c_int,C.c_int,C.c_char_p,C.c_int]
    callback_type = C.CFUNCTYPE(C.c_int, C.POINTER(C.c_short), C.c_int, C.POINTER(Event))
    lib.espeak_SetSynthCallback.argtypes = [callback_type]
    lib.espeak_Synth.argtypes = [C.c_char_p, C.c_size_t, C.c_uint, C.c_int, C.c_uint,
                                C.c_uint, C.POINTER(C.c_uint), C.c_void_p]
    # AUDIO_OUTPUT_SYNCHRONOUS, phoneme events in eSpeak's native alphabet.
    rate = lib.espeak_Initialize(2, 0, os.fsencode(data_root) if data_root else None, 1)
    if rate <= 0:
        raise RuntimeError("Could not initialize the English speech synthesizer.")
    chunks, phones, words = [], [], []
    starts = [match.start() for match in re.finditer(r"\S+", sentence)]

    @callback_type
    def collect(samples, count, events):
        if samples and count:
            chunks.append(C.string_at(samples, count*2))
        i = 0
        while events[i].type:
            event = events[i]
            seconds = event.audio_position / 1000.
            if event.type == 7:
                phones.append((seconds, event.id.phoneme.decode("ascii", errors="replace")))
            elif event.type == 1:
                word = max(0, bisect.bisect_right(starts, event.text_position-1)-1)
                words.append((word, seconds))
            i += 1
        return 0

    try:
        lib.espeak_SetSynthCallback(collect)
        if lib.espeak_SetVoiceByName(b"en-us") != 0:
            raise RuntimeError("Could not load the en-us voice.")
        data = sentence.encode("utf-8") + b"\0"
        if lib.espeak_Synth(data,len(data),0,1,0,1|0x1000,None,None) != 0:
            raise RuntimeError("Speech synthesis failed.")
    finally:
        lib.espeak_Terminate()
    pcm = b"".join(chunks)
    duration = len(pcm)/(2*rate)
    if not words or not phones or not duration:
        raise ValueError("Enter a sentence containing spoken words.")
    with wave.open(str(filename),"wb") as file:
        file.setparams((1,2,rate,0,"NONE","not compressed"))
        file.writeframes(pcm)
    # Punctuation-only tokens have no word mark. Group them with the neighboring
    # spoken word; number expansions can emit several marks for one input token.
    boundaries = {0: 0.}
    previous = 0
    for word,seconds in words:
        if word > previous and boundaries[previous] < seconds < duration:
            boundaries[word] = seconds
            previous = word
    indices = list(boundaries) + [len(starts)]
    ends = list(boundaries.values())[1:] + [duration]
    groups = [(indices[i], indices[i+1], end) for i,end in enumerate(ends)]
    return dict(phones=phones, duration=duration), groups
