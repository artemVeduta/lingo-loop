"""The keys of items, the compare form and the sentences of texts, and the names of languages."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from lingo_loop.memory import numbers

_NOT_IN_KEY = re.compile(r"[\W_]+")
# The full stop of a title, such as "Mr.", ends no sentence.
_SENTENCE_END = re.compile(
    r"(?<=[.!?…])(?<!\bMr\.)(?<!\bMrs\.)(?<!\bMs\.)(?<!\bDr\.)\s+", re.IGNORECASE
)
_APOSTROPHES = str.maketrans(dict.fromkeys("’‘ʼ′`´", "'"))
_LOOSE_APOSTROPHE = re.compile(r"(?<![^\W_])'|'(?![^\W_])")
_ARTICLES = ("to", "a", "an", "the")
# The two-letter codes of ISO 639-1 with their English names.
_CODES = (
    "aa:Afar|ab:Abkhazian|ae:Avestan|af:Afrikaans|ak:Akan|am:Amharic|an:Aragonese|ar:Arabic|"
    "as:Assamese|av:Avaric|ay:Aymara|az:Azerbaijani|ba:Bashkir|be:Belarusian|bg:Bulgarian|"
    "bh:Bihari|bi:Bislama|bm:Bambara|bn:Bengali|bo:Tibetan|br:Breton|bs:Bosnian|ca:Catalan|"
    "ce:Chechen|ch:Chamorro|co:Corsican|cr:Cree|cs:Czech|cu:Church Slavic|cv:Chuvash|cy:Welsh|"
    "da:Danish|de:German|dv:Divehi|dz:Dzongkha|ee:Ewe|el:Greek|en:English|eo:Esperanto|"
    "es:Spanish|et:Estonian|eu:Basque|fa:Persian|ff:Fulah|fi:Finnish|fj:Fijian|fo:Faroese|"
    "fr:French|fy:Western Frisian|ga:Irish|gd:Scottish Gaelic|gl:Galician|gn:Guarani|gu:Gujarati|"
    "gv:Manx|ha:Hausa|he:Hebrew|hi:Hindi|ho:Hiri Motu|hr:Croatian|ht:Haitian Creole|hu:Hungarian|"
    "hy:Armenian|hz:Herero|ia:Interlingua|id:Indonesian|ie:Interlingue|ig:Igbo|ii:Sichuan Yi|"
    "ik:Inupiaq|io:Ido|is:Icelandic|it:Italian|iu:Inuktitut|ja:Japanese|jv:Javanese|ka:Georgian|"
    "kg:Kongo|ki:Kikuyu|kj:Kuanyama|kk:Kazakh|kl:Kalaallisut|km:Khmer|kn:Kannada|ko:Korean|"
    "kr:Kanuri|ks:Kashmiri|ku:Kurdish|kv:Komi|kw:Cornish|ky:Kyrgyz|la:Latin|lb:Luxembourgish|"
    "lg:Ganda|li:Limburgan|ln:Lingala|lo:Lao|lt:Lithuanian|lu:Luba-Katanga|lv:Latvian|"
    "mg:Malagasy|mh:Marshallese|mi:Maori|mk:Macedonian|ml:Malayalam|mn:Mongolian|mr:Marathi|"
    "ms:Malay|mt:Maltese|my:Burmese|na:Nauru|nb:Norwegian Bokmal|nd:North Ndebele|ne:Nepali|"
    "ng:Ndonga|nl:Dutch|nn:Norwegian Nynorsk|no:Norwegian|nr:South Ndebele|nv:Navajo|ny:Chichewa|"
    "oc:Occitan|oj:Ojibwa|om:Oromo|or:Odia|os:Ossetian|pa:Punjabi|pi:Pali|pl:Polish|ps:Pashto|"
    "pt:Portuguese|qu:Quechua|rm:Romansh|rn:Rundi|ro:Romanian|ru:Russian|rw:Kinyarwanda|"
    "sa:Sanskrit|sc:Sardinian|sd:Sindhi|se:Northern Sami|sg:Sango|si:Sinhala|sk:Slovak|"
    "sl:Slovenian|sm:Samoan|sn:Shona|so:Somali|sq:Albanian|sr:Serbian|ss:Swati|st:Southern Sotho|"
    "su:Sundanese|sv:Swedish|sw:Swahili|ta:Tamil|te:Telugu|tg:Tajik|th:Thai|ti:Tigrinya|"
    "tk:Turkmen|tl:Tagalog|tn:Tswana|to:Tongan|tr:Turkish|ts:Tsonga|tt:Tatar|tw:Twi|ty:Tahitian|"
    "ug:Uyghur|uk:Ukrainian|ur:Urdu|uz:Uzbek|ve:Venda|vi:Vietnamese|vo:Volapük|wa:Walloon|"
    "wo:Wolof|xh:Xhosa|yi:Yiddish|yo:Yoruba|za:Zhuang|zh:Chinese|zu:Zulu"
)
_LANGUAGES: dict[str, str] = {
    code: name for code, _, name in (pair.partition(":") for pair in _CODES.split("|"))
}


HOST_LABELS = {
    "claude_code": "Claude Code",
    "codex": "Codex",
    "hermes": "Hermes",
    "openclaw": "OpenClaw",
    "orca": "Orca",
    "opencode": "OpenCode",
}


def pattern_key(text: str) -> str:
    """Give the key of a pattern: lower case with hyphens."""
    return _NOT_IN_KEY.sub("-", text.lower()).strip("-")


def word_key(text: str) -> str:
    """Give the key of a word: lower case, single spaces and no first "to" or article."""
    words = text.lower().split()
    if len(words) > 1 and words[0] in _ARTICLES:
        words = words[1:]
    return " ".join(words)


def same_text(text: str) -> str:
    """Give the form of a quote, first words or a fact that a compare uses."""
    folded = unicodedata.normalize("NFC", text.casefold()).translate(_APOSTROPHES)
    kept = "".join(c if c == "'" or unicodedata.category(c)[0] in "LMN" else " " for c in folded)
    return " ".join(_LOOSE_APOSTROPHE.sub(" ", kept).split())


def holds(form: str, part: str) -> bool:
    """Tell if `part` is in `form` as complete words, both in the form of `same_text`."""
    return bool(part) and f" {part} " in f" {form} "


def sentence_with(text: str, quote: str) -> str:
    """Give the only sentence of the text that has the quote, else the quote, on one line."""
    form = same_text(quote)
    found = [
        " ".join(sentence.split())
        for line in text.splitlines()
        for sentence in _SENTENCE_END.split(line)
        if holds(same_text(sentence), form)
    ]
    if len(found) == 1 and len(found[0]) <= numbers.SENTENCE_CHARACTERS:
        return found[0]
    return " ".join(quote.split())[: numbers.SENTENCE_CHARACTERS]


def by_first_words[T](words: str, found: Iterable[tuple[T, str]]) -> list[T]:
    """Give the things that the words can name: a start of their form, else a part of it."""
    pairs = list(found)
    starts = [(thing, form) for thing, form in pairs if f"{form} ".startswith(f"{words} ")]
    if len(words.split()) < numbers.NAME_WORDS:
        # A short name is the complete message, so a longer one does not fit.
        starts = [(thing, form) for thing, form in starts if form == words] or starts
    # A removed paste can come before the first words.
    return [thing for thing, _ in starts] or [thing for thing, form in pairs if holds(form, words)]


def by_text[T](name: str, found: Iterable[tuple[T, str]]) -> tuple[list[T], list[T]]:
    """Give the things with a text equal to the name, and the ones that only contain it."""
    form = same_text(name)
    equal: list[T] = []
    containing: list[T] = []
    for thing, text in found:
        other = same_text(text)
        if other == form:
            equal.append(thing)
        elif holds(other, form):
            containing.append(thing)
    return equal, containing


def language_name(value: str) -> str:
    """Give the English name of a two-letter code, and give another value back as it is."""
    return _LANGUAGES.get(value.lower(), value)


def one_line(text: str) -> str:
    """Keep an entry on one line, so that a line break of the learner cannot start an entry."""
    return " ".join(text.split())
