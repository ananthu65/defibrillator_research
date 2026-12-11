"""Configurable phrase matches produce observations, never rubric scores."""
import re
from schemas.event import Event


def detect_commands(segments, phrases):
    events = []
    for segment in segments:
        text = re.sub(r"[^a-z0-9]+", " ", segment.text.lower()).strip()
        for event_name, alternatives in phrases.items():
            normalized = [re.sub(r"[^a-z0-9]+", " ", p.lower()).strip() for p in alternatives]
            if any(p and f" {p} " in f" {text} " for p in normalized):
                if segment.confidence is None:
                    raise ValueError("ASR confidence is required before emitting a command event")
                events.append(Event(event_name, segment.start, segment.end, "audio", segment.confidence,
                                    metadata={"text": segment.text, "confidence_kind": "asr_proxy"}))
    return events


def detect_timed_commands(words, phrases, *, model="whisper_turbo_prompt2_vadd"):
    """Match the configured phrases within one contiguous, word-timed piece of speech."""
    aliases = []
    for event_name, alternatives in phrases.items():
        for phrase in alternatives:
            tokens = re.findall(r"[a-z0-9]+", phrase.lower())
            if tokens:
                aliases.append((tokens, event_name))
    aliases.sort(key=lambda alias: len(alias[0]), reverse=True)

    token_words = [(token, word) for word in words for token in re.findall(r"[a-z0-9]+", word["text"].lower())]
    tokens = [token for token, _ in token_words]
    events = []
    index = 0
    while index < len(tokens):
        for alias, event_name in aliases:
            end = index + len(alias)
            if tokens[index:end] != alias:
                continue
            matched = [word for _, word in token_words[index:end]]
            events.append(Event(
                event_name, matched[0]["start"], matched[-1]["end"], "audio",
                min(word["probability"] for word in matched), metadata={
                    "text": " ".join(tokens[index:end]), "confidence_kind": "whisper_min_word_probability",
                    "time_basis": "word", "model": model,
                },
            ))
            index = end
            break
        else:
            index += 1
    return events


REFERENCE_PHRASES = {
    "oxygen_away_command": "free flowing oxygen away",
    "stand_clear_command": "all stand clear",
    "continue_compressions_command": "continue chest compressions",
    "charging_command": "charging",
    "gel_announcement_command": "applying gel",
    "stop_compressions_command": "stop",
    "start_compressions_command": "start",
}


def detect_reference_commands(words, *, model):
    """Match the reference wording separately, requiring isolated one-word commands."""
    text = " ".join(word["text"] for word in words).lower()
    tokens = re.findall(r"[a-z0-9]+", text)
    phrases = {name: [phrase] for name, phrase in REFERENCE_PHRASES.items()
               if " " in phrase or tokens == [phrase]}
    return detect_timed_commands(words, phrases, model=model)
