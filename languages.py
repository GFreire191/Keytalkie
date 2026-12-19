"""The languages Whisper can write, by the codes it uses."""
import ctypes

NAMES = dict(
    af="Afrikaans", sq="Albanian", am="Amharic", ar="Arabic", hy="Armenian", az="Azerbaijani",
    ba="Bashkir", eu="Basque", be="Belarusian", bn="Bengali", bs="Bosnian", br="Breton", bg="Bulgarian",
    my="Burmese", yue="Cantonese", ca="Catalan", zh="Chinese", hr="Croatian", cs="Czech", da="Danish",
    nl="Dutch", en="English", et="Estonian", fo="Faroese", fi="Finnish", fr="French", gl="Galician",
    ka="Georgian", de="German", el="Greek", gu="Gujarati", ht="Haitian Creole", ha="Hausa", haw="Hawaiian",
    he="Hebrew", hi="Hindi", hu="Hungarian", id="Indonesian", it="Italian", ja="Japanese", jw="Javanese",
    kn="Kannada", kk="Kazakh", km="Khmer", ko="Korean", lo="Lao", la="Latin", lv="Latvian", ln="Lingala",
    lt="Lithuanian", lb="Luxembourgish", mk="Macedonian", mg="Malagasy", ms="Malay", ml="Malayalam",
    mt="Maltese", mi="Maori", mr="Marathi", mn="Mongolian", ne="Nepali", no="Norwegian", nn="Nynorsk",
    oc="Occitan", ps="Pashto", fa="Persian", pl="Polish", pt="Portuguese", pa="Punjabi", ro="Romanian",
    ru="Russian", sa="Sanskrit", sr="Serbian", sn="Shona", sd="Sindhi", si="Sinhala", sk="Slovak",
    sl="Slovenian", so="Somali", es="Spanish", su="Sundanese", sw="Swahili", sv="Swedish", tl="Tagalog",
    tg="Tajik", ta="Tamil", tt="Tatar", te="Telugu", th="Thai", bo="Tibetan", tr="Turkish", tk="Turkmen",
    uk="Ukrainian", ur="Urdu", uz="Uzbek", vi="Vietnamese", cy="Welsh", yi="Yiddish", yo="Yoruba")
# "is" and "as" can't be written as keywords above.
NAMES.update({"is": "Icelandic", "as": "Assamese"})

# Written without spaces between words, so nothing is added after a dictation.
UNSPACED = {"zh", "yue", "ja", "th", "lo", "my", "km", "bo"}


def describe(codes):
    return ", ".join(sorted(NAMES[c] for c in codes))


def from_windows():
    """A sensible start: English, the language Windows is shown in, and those of your keyboards."""
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    layouts = (ctypes.c_void_p * 32)()
    count = user32.GetKeyboardLayoutList(32, layouts)
    found = ["en"]
    for lcid in (kernel32.GetUserDefaultUILanguage(), *((k or 0) & 0xFFFF for k in layouts[:count])):
        name = ctypes.create_unicode_buffer(85)
        kernel32.LCIDToLocaleName(lcid, name, len(name), 0)
        code = name.value.split("-")[0].lower()
        code = {"nb": "no", "fil": "tl", "jv": "jw"}.get(code, code)
        if code in NAMES and code not in found:
            found.append(code)
    return found
