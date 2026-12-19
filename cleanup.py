"""Tidies a transcript locally: filler words, stutters, and your own corrections."""
import re

ENGLISH = set("the and is are to of that this it you we can with for have be my on i what so".split())
PORTUGUESE = set("que não é os para com uma isto isso está de da na eu mais mas se por ao já".split())

# "um" means "a/one" in Portuguese, so it only counts as a filler in English.
ALWAYS = r"uh+|uhm+|umm+|erm+|hmm+|mhm+|ahm+"
ENGLISH_ONLY = r"um|er|ah"
STUTTER = "i|the|a|an|to|and|of|in|it|is|we|you|my|so|but|for|with|o|os|as|de|que|e|eu|para|um|uma"


def is_english(text):
    words = re.findall(r"\w+", text.lower())
    en = sum(w in ENGLISH for w in words)
    pt = sum(w in PORTUGUESE for w in words)
    return en > pt


def remove_fillers(text):
    if re.fullmatch(rf"\W*(?:{ALWAYS}|{ENGLISH_ONLY})\W*", text, flags=re.I):
        return ""
    pattern = ALWAYS + ("|" + ENGLISH_ONLY if is_english(text) else "")
    # A filler between commas leaves one comma behind: "and, um, add" -> "and add"
    text = re.sub(rf",\s*(?:{pattern})\b\s*,", "", text, flags=re.I)
    text = re.sub(rf"(?<![\w'-])(?:{pattern})(?![\w'-])\s*[,.…]*\s*", " ", text, flags=re.I)
    text = re.sub(rf"\b({STUTTER})(?:,?\s+\1\b)+", r"\1", text, flags=re.I)
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    text = re.sub(r"^[\s,.;:]+", "", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def apply_corrections(text, corrections):
    for heard in sorted(corrections, key=len, reverse=True):
        wanted = corrections[heard]
        text = re.sub(rf"(?<!\w){re.escape(heard)}(?!\w)", lambda _: wanted, text, flags=re.I)
    return text


def clean(text, corrections=None, fillers=True):
    text = text.strip()
    if fillers:
        tidy = remove_fillers(text)
        if tidy and text[:1].isupper():
            tidy = tidy[0].upper() + tidy[1:]
        text = tidy
    return apply_corrections(text, corrections or {})
