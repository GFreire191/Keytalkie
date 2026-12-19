"""Tidies a transcript locally: filler words, stutters, and your own corrections."""
import re

# Sounds that aren't a word in any language we know of, and ones that are only
# fillers in English: "um" means "a" in Portuguese, and "er" means "he" in German.
ALWAYS = r"uh+|uhm+|umm+|erm+|hmm+|mhm+|ahm+"
ENGLISH_ONLY = r"um|er|ah"
# Repeating these is a stutter. Other repeats can be right, like "had had" or French "nous nous".
STUTTERS = {
    "en": "i|the|a|an|to|and|of|in|it|is|we|you|my|so|but|for|with",
    "pt": "o|os|as|de|que|e|eu|para|um|uma",
}


def remove_fillers(text, language):
    fillers = ALWAYS + ("|" + ENGLISH_ONLY if language == "en" else "")
    if re.fullmatch(rf"\W*(?:{fillers})\W*", text, flags=re.I):
        return ""
    # A filler between commas leaves one comma behind: "and, um, add" -> "and add"
    text = re.sub(rf",\s*(?:{fillers})\b\s*,", "", text, flags=re.I)
    text = re.sub(rf"(?<![\w'-])(?:{fillers})(?![\w'-])\s*[,.…]*\s*", " ", text, flags=re.I)
    if language in STUTTERS:
        text = re.sub(rf"\b({STUTTERS[language]})(?:,?\s+\1\b)+", r"\1", text, flags=re.I)
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    text = re.sub(r"^[\s,.;:]+", "", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def apply_corrections(text, corrections):
    for heard in sorted(corrections, key=len, reverse=True):
        wanted = corrections[heard]
        text = re.sub(rf"(?<!\w){re.escape(heard)}(?!\w)", lambda _: wanted, text, flags=re.I)
    return text


def clean(text, language, fillers=True):
    """Tidy one stretch of speech, knowing which language it is in."""
    text = text.strip()
    if not fillers:
        return text
    tidy = remove_fillers(text, language)
    return tidy[0].upper() + tidy[1:] if tidy and text[:1].isupper() else tidy
