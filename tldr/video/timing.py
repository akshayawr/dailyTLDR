"""
Works out when each word of the podcast is said, so the video's captions and
scenes match the voice.

A speech-to-text model (Whisper, which runs on our own machine, for free) listens
to the recording and says when it heard each word. It sometimes mishears names, so
we only use its times: the captions show the words from our own script.
"""

import re
import subprocess
from difflib import SequenceMatcher

WHISPER_MODEL = "base.en"
WORDS_PER_CAPTION = 4
CAPTION_LENGTH = 24   # characters
CAPTION_LINGERS = 0.5  # seconds a caption stays if nothing follows it straight away


def listen(sound_file):
    """Every word heard in a recording (the bytes of a .wav or .mp3), as (word, start, end), in seconds."""
    import imageio_ffmpeg  # these are big, and only needed here
    import numpy
    from faster_whisper import WhisperModel

    # Whisper wants plain sound, 16,000 measurements a second, each from -1 to 1.
    sound = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-i", "pipe:0",
                            "-f", "s16le", "-ar", "16000", "-ac", "1", "pipe:1"],
                           input=sound_file, capture_output=True, check=True).stdout
    samples = numpy.frombuffer(sound, numpy.int16).astype(numpy.float32) / 32768

    model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
    segments, _ = model.transcribe(samples, word_timestamps=True, language="en")
    return [(word.word, float(word.start), float(word.end)) for segment in segments for word in segment.words]


def simple(word):
    """A word without capitals or punctuation, for comparing: "Finally," -> "finally"."""
    return re.sub(r"[^a-z0-9]", "", word.lower())


def line_up(words, heard):
    """The stretches where the script and the recording agree: (place in script, place in recording, length)."""
    matcher = SequenceMatcher(None, [simple(w) for w in words], [simple(h[0]) for h in heard], autojunk=False)
    return [block for block in matcher.get_matching_blocks() if block.size]


def compare(words, heard):
    """
    How well a recording matches the script: (the share of the script that was
    heard, extra words before it starts, extra words after it ends).
    """
    blocks = line_up(words, heard)
    if not blocks:
        return 0.0, len(heard), 0
    first, last = blocks[0], blocks[-1]
    # A misheard first word isn't an extra one, so compare how far in each one is.
    before = max(0, first.b - first.a)
    after = max(0, (len(heard) - last.b - last.size) - (len(words) - last.a - last.size))
    return sum(block.size for block in blocks) / len(words), before, after


def match_words(words, heard, seconds):
    """
    Give each word of the script its (start, end) time, by lining it up with what
    was heard. Words that were misheard share the gap between their neighbours.
    """
    times = [None] * len(words)
    for ours, theirs, size in line_up(words, heard):
        for n in range(size):
            times[ours + n] = (heard[theirs + n][1], heard[theirs + n][2])

    index = 0
    while index < len(words):
        if times[index]:
            index += 1
            continue
        end = index
        while end < len(words) and not times[end]:
            end += 1
        gap_start = times[index - 1][1] if index else 0.0
        gap_end = times[end][0] if end < len(words) else seconds
        # Longer words take longer to say.
        lengths = [len(w) + 1 for w in words[index:end]]
        place = gap_start
        for n, length in enumerate(lengths):
            share = max(0.0, gap_end - gap_start) * length / sum(lengths)
            times[index + n] = (place, place + share)
            place += share
        index = end
    return times


def make_captions(words, times):
    """Group the words into short captions: [{"start", "end", "words": [[word, start], ...]}]."""
    captions, group = [], []
    for index, (word, (start, end)) in enumerate(zip(words, times)):
        group.append([word, round(start, 3)])
        length = sum(len(w) + 1 for w, _ in group)
        next_word = words[index + 1] if index + 1 < len(words) else ""
        if (len(group) >= WORDS_PER_CAPTION or length + len(next_word) > CAPTION_LENGTH
                or re.search(r"[.!?,:;]$", word) or not next_word):
            captions.append({"start": group[0][1], "end": round(end + CAPTION_LINGERS, 3), "words": group})
            group = []
    for caption, following in zip(captions, captions[1:]):
        caption["end"] = min(caption["end"], following["start"])
    return captions
