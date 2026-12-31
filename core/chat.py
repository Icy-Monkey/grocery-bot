"""Reading everyday messages to the bot ("@bot can u add milk") with word patterns.

There's no AI here: the bot knows many common ways of saying each thing it can
do. Anything else gets "I don't understand", plus a guess when there is one
("Are you asking me to add paper towels?"). See docs/decisions/0011.

Plain Python only. The bot layer removes Discord's @mention of the bot before
the text gets here; @mentions of other people are left in, for splits.

Who shares an item is returned as split text ("me, Sam" or "everyone") in the
same format the /add command's split option takes, so one parser turns both
into a SplitRequest.
"""

import difflib
import re
from dataclasses import dataclass

from core.errors import GroceryError
from core.money import parse_cents

# --- What a message can mean ("intents") ---


@dataclass(frozen=True)
class AddItems:
    names: tuple[str, ...]
    price_cents: int | None = None
    split_text: str | None = None  # None: they didn't say


@dataclass(frozen=True)
class RemoveItems:
    names: tuple[str, ...]


@dataclass(frozen=True)
class SetPrice:
    name: str
    price_cents: int | None  # None: "same as last time"


@dataclass(frozen=True)
class ChangeSplit:
    name: str
    split_text: str


@dataclass(frozen=True)
class ShowList:
    pass


@dataclass(frozen=True)
class ShowBalances:
    pass


@dataclass(frozen=True)
class RecordPayment:
    pass


@dataclass(frozen=True)
class Join:
    pass


@dataclass(frozen=True)
class Help:
    pass


@dataclass(frozen=True)
class Greeting:
    pass


@dataclass(frozen=True)
class Thanks:
    pass


Intent = (
    AddItems | RemoveItems | SetPrice | ChangeSplit | ShowList | ShowBalances | RecordPayment | Join | Help
    | Greeting | Thanks
)


@dataclass(frozen=True)
class NotUnderstood:
    guess: Intent | None = None  # what they probably meant, to ask about


# A new request, as opposed to an answer to one of the bot's questions.
NEW_REQUESTS = (AddItems, RemoveItems, ShowList, ShowBalances, RecordPayment, Join, Help)

# --- Shared word patterns ---

I = re.IGNORECASE
_NUMBER = r"\d[\d,]*(?:\.\d{1,2})?|\.\d{1,2}"
_LIST_WORDS = r"(?:the\s+|our\s+|my\s+|this\s+)?(?:grocery\s+|shopping\s+)?(?:list|cart|basket|order)"
_UNITS = r"%|percent|oz|ounces?|lbs?|pounds?|g|grams?|kg|gal|gallons?|l|liters?|ml|packs?|ct|count|pk|dozen|x\b"
_EVERYONE = r"(?:everyone|everybody|all\s+of\s+us|us\s+all|the\s+(?:whole\s+)?(?:house|group|apartment|apt)|all|us)"
# Grocery names that contain "and" but are one item.
_COMPOUNDS = (
    "mac and cheese", "macaroni and cheese", "salt and pepper", "half and half", "peanut butter and jelly",
    "pb and j", "chips and salsa", "fish and chips", "rice and beans", "bread and butter", "sour cream and onion",
    "salt and vinegar", "pork and beans", "ham and cheese", "cookies and cream", "spaghetti and meatballs",
    "chicken and rice", "shampoo and conditioner", "lox and bagels",
)

_FILLER_START = re.compile(
    r"^(?:hey|hi|hello|yo|ok|okay|so|um+|uh+|oh|please|pls|plz|@?(?:grocery\s*)?bot|hey\s+@?bot)\b[\s,!.:]*"
    r"|^(?:can|could|would|will)\s+(?:you|u|ya|you\s+please|u\s+pls)\s+(?:please\s+|pls\s+|plz\s+)?"
    r"|^(?:i\s+want\s+(?:you\s+)?to|i\s+need\s+you\s+to|i'?d\s+like\s+(?:you\s+)?to|go\s+ahead\s+and|let'?s|lets)\s+"
    r"|^(?:pls|plz|please)\s+",
    I,
)
_FILLER_END = re.compile(
    r"[\s,]+(?:please|pls|plz|thanks|thank\s+you|thx|ty|real\s+quick|rq|asap|rn|lol|thx\s+bot|bro|man)$"
    # "can you add milk for me" is just polite; "just for me" / "only for me" is a split, so keep those.
    r"|(?<!\bjust)(?<!\bonly)(?<!\bis)(?<!\bare)(?<!\bit's)(?<!\bits)[\s,]+for\s+me$",
    I,
)


def clean_message(text: str) -> str:
    """Strip politeness and filler: 'hey can u pls add milk thanks!' -> 'add milk'."""
    text = " ".join(text.split()).strip(" ?!.,;:~")
    while True:
        shorter = _FILLER_END.sub("", _FILLER_START.sub("", text)).strip(" ?!.,;:~")
        if shorter == text:
            return text
        text = shorter


# --- Reading a message ---

_THANKS = re.compile(
    r"^(?:thanks|thank\s+(?:you|u)|ty|thx|tysm|cheers|appreciate\s+it|perfect|great|cool|nice|awesome|"
    r"ok|okay|k|kk|got\s+it|sounds\s+good|good\s+bot)$",
    I,
)
_GREETING = re.compile(
    r"^(?:hi|hello|hey|yo|sup|hiya|howdy|good\s+(?:morning|afternoon|evening)|what'?s\s+up|whats\s+up|wassup)$", I
)
_HELP = re.compile(
    r"^(?:help|commands|\?|what\s+can\s+(?:you|u)\s+do|what\s+do\s+(?:you|u)\s+do|how\s+do\s+(?:you|u)\s+work|"
    r"how\s+does\s+this\s+work|how\s+do\s+i\s+use\s+(?:you|u|this)|what\s+are\s+your\s+commands)$",
    I,
)
_JOIN = re.compile(
    r"^(?:join|join\s+me|add\s+me|add\s+me\s+to\s+the\s+group|i'?m\s+in|im\s+in|count\s+me\s+in|sign\s+me\s+up|"
    r"let\s+me\s+join|i\s+want\s+to\s+join)$",
    I,
)
_BALANCES = re.compile(
    r"\b(?:balances?|owes?|owed|owing|debts?|tab|tabs)\b|^who\s+pays|^how\s+much\s+do\s+(?:i|we)\s+(?:owe|have\s+to\s+pay)",
    I,
)
_LIST = re.compile(
    rf"^{_LIST_WORDS}$|^(?:show|see|view|display|check|read|give|send|pull\s+up|open)\b.*\b(?:list|cart|basket)\b"
    r"|^(?:what'?s|whats|what\s+is|what\s+are|what\s+all\s+is)\b.*\b(?:list|cart|basket|need(?:ed)?)\b"
    r"|^what\s+(?:do|should|else\s+do)\s+(?:we|i)\s+(?:need|have\s+to\s+(?:get|buy)|buy|get)\b"
    r"|^what\s+we\s+need$|^(?:list|cart)\s+please$",
    I,
)
_PAID = re.compile(
    r"^(?:i|we)\s+(?:just\s+)?(?:paid|bought|got|picked\s+up|grabbed|did|covered)\s+(?:for\s+)?"
    r"(?:it\s+all|everything|all\s+of\s+it|it|the\s+(?:groceries|shopping|whole\s+list|whole\s+thing|list|order|cart|trip|bill))"
    r"(?:\s+today|\s+just\s+now|\s+already)?$"
    r"|^(?:i|we)\s+(?:just\s+)?(?:paid|did\s+the\s+shopping|went\s+shopping|checked\s+out)$",
    I,
)
_REMOVE = re.compile(
    r"^(?:remove|delete|drop|scratch|cross\s+off|cross\s+out|cross|take|nix|ditch|get\s+rid\s+of|"
    r"forget\s+about|forget|un-?add)\s+(?P<items>.+?)"
    rf"(?:\s+(?:off|out|from|off\s+of|out\s+of)(?:\s+{_LIST_WORDS})?)?$"
    r"|^(?:we|i)\s+(?:don'?t|do\s+not|dont|no\s+longer)\s+need\s+(?P<items2>.+?)(?:\s+(?:anymore|any\s+more))?$"
    r"|^(?:never\s*mind|nvm)\s+(?:on\s+|about\s+)?(?P<items3>.+)$",
    I,
)
_ADD = re.compile(
    r"^(?:add|put|throw|toss|stick|grab|get|buy|pick\s+up|include|also\s+add|add\s+on|list)\s+(?P<rest>.+)$"
    r"|^(?:we|i)\s*(?:'re|\s+are|\s+am|'m)?\s*(?:need|want|gotta\s+get|need\s+to\s+get|should\s+get|"
    r"are\s+out\s+of|ran\s+out\s+of|run\s+out\s+of|out\s+of|are\s+low\s+on|low\s+on|running\s+low\s+on)\s+(?P<rest2>.+)$"
    r"|^(?:out\s+of|need|low\s+on|running\s+low\s+on)\s+(?P<rest3>.+)$",
    I,
)
_SPLIT_ITEM = re.compile(
    r"^(?:split|share|divide)\s+(?:the\s+)?(?P<item>.+?)\s+(?P<how>(?:with|between|among|amongst|by)\s+.+|evenly|equally)$"
    r"|^(?:make\s+)?(?:the\s+)?(?P<item2>.+?)\s+(?:is\s+|are\s+|should\s+be\s+)?(?:just\s+|only\s+)?(?:for\s+me|mine)"
    r"(?:\s+only|\s+alone)?$",
    I,
)
_PRICE = re.compile(
    r"^(?:set|make|change|update|put)\s+(?:the\s+)?(?:price\s+(?:of|for|on)\s+)?(?P<item>.+?)(?:'s\s+price|\s+price)?"
    r"\s+(?:to|=|at|as)\s+(?P<price>.+)$"
    r"|^(?:the\s+)?(?:price\s+(?:of|for|on)\s+)?(?P<item2>.+?)(?:'s\s+price|\s+price)?\s+"
    r"(?:is|was|costs?|cost|came\s+to|comes\s+to|=|were|are|for|at|@)\s+(?P<price2>.+)$",
    I,
)
_SAME_PRICE = re.compile(
    r"^(?:the\s+)?(?:same(?:\s+(?:as|price\s+as)\s+(?:last\s+time|before|usual))?|same\s+price|last\s+(?:time'?s\s+)?price|"
    r"what\s+it\s+(?:was|cost)\s+(?:last\s+time|before)|the\s+usual(?:\s+price)?|usual\s+price)$",
    I,
)
_PRICE_TEXT = re.compile(rf"^\$?\s?(?:{_NUMBER})(?:\s*(?:dollars?|bucks|usd))?$", I)

QUESTION_WORDS = re.compile(r"^(?:who|what|when|where|why|how|is|are|do|does|did|can|should|will|would|could)\b", I)
_VERBS = {
    "add": "add", "put": "add", "remove": "remove", "delete": "remove", "show": "list", "list": "list",
    "balance": "balance", "balances": "balance", "owe": "balance",
}


def understand(text: str) -> Intent | NotUnderstood:
    """Work out what a message to the bot means."""
    message = clean_message(text)
    if not message or _GREETING.match(message):
        return Greeting()
    for pattern, intent in ((_THANKS, Thanks()), (_HELP, Help()), (_JOIN, Join()), (_PAID, RecordPayment())):
        if pattern.match(message):
            return intent
    if _BALANCES.search(message):
        return ShowBalances()
    if _LIST.match(message):
        return ShowList()
    if match := _REMOVE.match(message):
        names = split_item_names(match.group("items") or match.group("items2") or match.group("items3"))
        if names:
            return RemoveItems(tuple(names))
    if match := _ADD.match(message):
        add = read_add(match.group("rest") or match.group("rest2") or match.group("rest3"))
        if add is not None:
            return add
    if match := _SPLIT_ITEM.match(message):
        if match.group("item"):
            how = match.group("how")
            split = "everyone" if how.lower() in ("evenly", "equally") else people_text(how, with_me=how.lower().startswith("with"))
            return ChangeSplit(_tidy_name(match.group("item")), split)
        return ChangeSplit(_tidy_name(match.group("item2")), "me")
    if match := _PRICE.match(message):
        price_text = (match.group("price") or match.group("price2")).strip()
        item = _tidy_name(match.group("item") or match.group("item2"))
        if item and _SAME_PRICE.match(price_text):
            return SetPrice(item, None)
        if item and _PRICE_TEXT.match(price_text):
            return SetPrice(item, _price(price_text))
    return NotUnderstood(_guess(message))


def _guess(message: str) -> Intent | None:
    """A best guess at what an unclear message meant, to ask about."""
    if yes_or_no(message) is not None or _SKIP.match(message):
        return None  # a stray "yes" or "skip" isn't something to buy
    first, _, rest = message.partition(" ")
    close = difflib.get_close_matches(first.lower(), _VERBS, n=1, cutoff=0.75)  # typos: "ad milk", "remvoe eggs"
    if close and rest:
        meaning = _VERBS[close[0]]
        if meaning == "add" and (add := read_add(rest)) is not None:
            return add
        if meaning == "remove" and (names := split_item_names(rest)):
            return RemoveItems(tuple(names))
    if close and _VERBS[close[0]] == "list":
        return ShowList()
    if close and _VERBS[close[0]] == "balance":
        return ShowBalances()
    # A few words that aren't a question ("paper towels") is probably something to buy.
    words = message.split()
    if 1 <= len(words) <= 5 and not QUESTION_WORDS.match(message) and not re.search(r"\d", message):
        names = split_item_names(message)
        if names:
            return AddItems(tuple(names))
    return None


# --- Pieces: items, prices, splits ---


def read_add(rest: str) -> AddItems | None:
    """'2 gallons of milk for $4.99 split with Sam' -> AddItems(...)."""
    rest = re.sub(rf"\s+(?:to|in|into|on|onto|for)\s+{_LIST_WORDS}\b", " ", rest, flags=I)
    rest, split_text = extract_split(rest)
    rest, price_cents = extract_price(rest)
    names = split_item_names(rest)
    if not names:
        return None
    return AddItems(tuple(names), price_cents, split_text)


def extract_split(text: str) -> tuple[str, str | None]:
    """Find who shares an item: returns the text without that part, and split text (or None)."""
    patterns = (
        (rf"[\s,]+(?:and\s+)?(?:split|divide|divided|share|shared|splitting)\s+(?:it\s+|them\s+|that\s+)?"
         r"(?:evenly|equally|between\s+everyone|among\s+everyone|with\s+everyone)$", lambda m: "everyone"),
        (r"[\s,]+(?:and\s+)?(?:split|divide|divided|share|shared|splitting)\s+(?:it\s+|them\s+|that\s+)?"
         r"(?P<how>with|between|among|amongst|by)\s+(?P<who>.+)$",
         lambda m: people_text(m.group("who"), with_me=m.group("how").lower() == "with")),
        (r"[\s,]+(?:it'?s\s+|its\s+)?(?:just|only)\s+(?:for\s+)?(?:me|myself|mine)$"
         r"|[\s,]+for\s+(?:me|myself)\s+(?:only|alone)$|[\s,]+(?:it'?s|its)\s+mine$|[\s,]+for\s+myself$"
         r"|[\s,]+(?:just\s+|only\s+)?for\s+me$", lambda m: "me"),
        (rf"[\s,]+for\s+{_EVERYONE}$", lambda m: "everyone"),
        (r"[\s,]+for\s+me\s*(?:and|&|,)\s*(?P<who>.+)$", lambda m: people_text(m.group("who"), with_me=True)),
    )
    for pattern, make in patterns:
        match = re.search(pattern, text, I)
        if match:
            return text[: match.start()], make(match)
    return text, None


def people_text(text: str, with_me: bool = False) -> str:
    """'me and Sam' -> 'me, Sam'; 'all of us' -> 'everyone'. Same format as /add's split option."""
    text = re.sub(r"^(?:with|between|among|amongst|by)\s+", "", text.strip(), flags=I)
    text = re.sub(r"\s+(?:evenly|equally)$", "", text, flags=I)
    if re.fullmatch(_EVERYONE, text, I):
        return "everyone"
    parts = [part.strip() for part in re.split(r"\s*(?:,|&|\band\b|\+)\s*", text, flags=I) if part.strip()]
    parts = ["me" if part.lower() in ("me", "myself", "i") else part for part in parts]
    if with_me and "me" not in parts:
        parts.insert(0, "me")
    return ", ".join(parts)


def extract_price(text: str) -> tuple[str, int | None]:
    """Find a price: returns the text without it, and cents (or None). '4.99' alone needs 2 decimals."""
    not_a_size = rf"(?!\s*(?:{_UNITS}))"
    patterns = (
        rf"(?:[\s,]+(?:for|at|@|costs?|costing|priced\s+at|which\s+is|it'?s|is|=))?[\s,]*\$\s?(?P<p>{_NUMBER}){not_a_size}",
        rf"[\s,]+(?:for|at|@|costs?|costing|priced\s+at)\s+(?P<p>{_NUMBER})(?:\s*(?:dollars?|bucks|usd))?\b{not_a_size}",
        rf"[\s,]+(?P<p>{_NUMBER})\s*(?:dollars?|bucks|usd)\b",
        r"[\s,]+(?P<p>\d+\.\d{2})(?=$|[\s,])" + not_a_size,
    )
    for pattern in patterns:
        match = re.search(pattern, text, I)
        if match:
            return (text[: match.start()] + " " + text[match.end():]).strip(), _price(match.group("p"))
    return text, None


def _price(text: str) -> int:
    """Cents from price text, with a friendly error for nonsense like $0."""
    text = re.sub(r"\s*(?:dollars?|bucks|usd)$", "", text.strip(), flags=I)
    return parse_cents(text)


def split_item_names(text: str) -> list[str]:
    """'milk, eggs and mac and cheese' -> ['milk', 'eggs', 'mac and cheese']."""
    protected = text
    for compound in _COMPOUNDS:
        protected = re.sub(re.escape(compound), compound.replace(" and ", " \x00 "), protected, flags=I)
    parts = re.split(r"\s*(?:,|&|\+|\bplus\b|\band\s+also\b|\band\b|\balso\b)\s*", protected, flags=I)
    names = []
    for part in parts:
        name = _tidy_name(part.replace(" \x00 ", " and "))
        if name and not re.fullmatch(r"(?:it|that|this|them|those|stuff|something|things?|some)", name, I):
            names.append(name)
    return names


def _tidy_name(text: str) -> str:
    """Drop words around a name: 'some more of the milk' -> 'milk'."""
    name = " ".join(text.split()).strip(" .,;:!?\"'")
    previous = None
    while previous != name:
        previous = name
        name = re.sub(r"^(?:some|a|an|the|more|another|also|our|my|that|those|these|a\s+few|a\s+couple(?:\s+of)?|"
                      r"some\s+more|more\s+of\s+the|any)\s+", "", name, flags=I)
        name = re.sub(r"\s+(?:too|as\s+well|also|again)$", "", name, flags=I)
    return name


# --- Answers to the bot's questions ---


@dataclass(frozen=True)
class Details:
    """An answer to 'which brand? what price? who shares it?' (any or all of them)."""

    kind: str | None = None  # brand or size words, like "Lactaid 2%"
    price_cents: int | None = None
    same_price: bool = False  # "same as last time"
    split_text: str | None = None
    skip: bool = False  # "any", "just add it": keep it as it is

    @property
    def empty(self) -> bool:
        return not (self.kind or self.price_cents or self.same_price or self.split_text)


_YES = re.compile(r"^(?:y|yes|yeah|yep|yup|ya|yea|sure|ok|okay|k|correct|right|do\s+it|go\s+ahead|please\s+do|"
                  r"yes\s+please|confirm|confirmed|that'?s\s+right|exactly|mhm|affirmative|bet)$", I)
_NO = re.compile(r"^(?:n|no|nope|nah|no\s+thanks|cancel|stop|don'?t|dont|never\s*mind|nvm|wrong|not\s+that|"
                 r"forget\s+it|no\s+way)$", I)
_SKIP = re.compile(r"^(?:any|anything|whatever|doesn'?t\s+matter|does\s+not\s+matter|no\s+preference|skip|"
                   r"just\s+add\s+it|add\s+it|leave\s+it|leave\s+it\s+like\s+that|it'?s\s+fine|fine|idc|i\s+don'?t\s+care|"
                   r"dont\s+care|don'?t\s+know|idk|not\s+sure|any\s+is\s+fine|no\s+idea|that'?s\s+it)$", I)
_ANY_BRAND = re.compile(r"\b(?:any|no|whatever|whichever|generic|store)\s+(?:brand|kind|type)(?:\s+is\s+fine)?\b"
                        r"|\b(?:brand|kind)\s+(?:doesn'?t|does\s+not)\s+matter\b", I)


def refers_back(name: str) -> bool:
    """'it', 'that', 'those': the item being talked about, not a new one."""
    return name.casefold() in {"it", "that", "this", "them", "those", "these", "that one", "this one"}


def yes_or_no(text: str) -> bool | None:
    """True for yes, False for no, None if it's neither."""
    message = clean_message(text)
    if _YES.match(message):
        return True
    if _NO.match(message):
        return False
    return None


def read_details(text: str) -> Details:
    """Read an answer like 'Lactaid 2%, 4.99, split evenly' (in any order, any parts left out)."""
    message = clean_message(text)
    if _SKIP.match(message) or yes_or_no(message) is not None:
        return Details(skip=True)  # "yes"/"no"/"nah" to "which brand?": keep it as it is
    rest = _ANY_BRAND.sub(" ", message)

    same_price = False
    same = re.search(r"(?:^|[\s,]+)(?:the\s+)?(?:same\s+(?:price\s+)?as\s+(?:last\s+time|before|usual)|same\s+price|"
                     r"last\s+(?:time'?s\s+)?price|the\s+usual\s+price|usual\s+price)(?=$|[\s,])", rest, I)
    if same:
        same_price, rest = True, rest[: same.start()] + " " + rest[same.end():]

    rest, split_text = extract_split(" " + rest)
    if split_text is None:  # bare answers: "everyone", "just me", "me and Sam", "evenly"
        bare = re.search(rf"(?:^|[\s,]+)(?:split\s+)?(?P<who>evenly|equally|{_EVERYONE}|just\s+me|only\s+me|me|mine"
                         r"|me\s+(?:and|&)\s+.+|with\s+.+|between\s+.+)$", rest, I)
        if bare:
            who = bare.group("who")
            if re.fullmatch(r"evenly|equally", who, I):
                split_text = "everyone"
            elif re.fullmatch(r"just\s+me|only\s+me|me|mine", who, I):
                split_text = "me"
            else:
                split_text = people_text(who, with_me=who.lower().startswith("with"))
            rest = rest[: bare.start()]

    price_cents = None
    rest, price_cents = extract_price(" " + rest)
    if price_cents is None:  # a bare number in an answer to "what does it cost?": "5" or "4.5"
        bare_price = re.search(rf"(?:^|[\s,]+)(?:price\s+)?(?P<p>{_NUMBER})(?=$|[\s,])(?!\s*(?:{_UNITS}))", rest, I)
        if bare_price and not re.search(rf"{re.escape(bare_price.group('p'))}\s*(?:{_UNITS})", rest, I):
            price_cents = _price(bare_price.group("p"))
            rest = rest[: bare_price.start()] + " " + rest[bare_price.end():]

    kind = re.sub(r"\b(?:brand|kind|type|please|the|one|price|split|it'?s|its|i\s+want|get|make\s+it)\b", " ", rest, flags=I)
    kind = " ".join(kind.replace(",", " ").split()).strip(" .;:-&") or None
    if kind and not _looks_like_a_kind(kind, asked=text.strip().endswith("?")):
        kind = None
    return Details(kind=kind, price_cents=price_cents, same_price=same_price, split_text=split_text)


_NOT_A_KIND = re.compile(
    r"\b(?:i|you|u|we|they|he|she|it|is|are|was|were|do|does|did|what|why|how|who|when|where|which|hmm+|huh|uh+|"
    r"um+|lol|lmao|idk|wait|ok|okay|yes|no|maybe|and|or|with|for|can|could|should|would|"
    r"like|about|around|roughly|approximately|probably|bucks?|dollars?)\b",
    I,
)


def _looks_like_a_kind(kind: str, asked: bool) -> bool:
    """'Lactaid 2%' or 'organic' is a brand or kind; 'hmm what' or 'is it good?' is not."""
    return not asked and len(kind.split()) <= 6 and not _NOT_A_KIND.search(kind)


def name_with_kind(name: str, kind: str) -> str:
    """'milk' + 'Lactaid 2%' -> 'Lactaid 2% milk'; 'milk' + 'Lactaid milk' -> 'Lactaid milk'."""
    if re.search(rf"\b{re.escape(name)}\b", kind, I):
        return kind
    return f"{kind} {name}"



# --- Reading with an AI model (optional; see docs/decisions/0012) ---
#
# The model only fills in AI_SHAPE. intent_from_ai() then checks its answer
# against the message itself, so a made-up item, price or split is thrown away
# and the word patterns above are used instead.

AI_INSTRUCTIONS = """You read messages sent to a grocery-list bot shared by roommates and say what the sender wants.
action: add (put items on the list), remove (take items off), set_price (an item's price),
change_split (who shares an item's cost), show_list, show_balances (who owes whom),
paid (the sender paid for the groceries), join (join the group), help, unclear (anything else, or not about groceries).
items: the grocery item names, lowercase, without amounts like "a gallon of". price: dollars as a number, or null.
split: who shares the cost: "everyone", "me", or names like "me, Sam"; null if not said.
Never guess a price or split that was not said."""

AI_SHAPE = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["add", "remove", "set_price", "change_split", "show_list", "show_balances",
                     "paid", "join", "help", "unclear"],
        },
        "items": {"type": "array", "items": {"type": "string"}},
        "price": {"type": ["number", "null"]},
        "split": {"type": ["string", "null"]},
    },
    "required": ["action", "items", "price", "split"],
}

_SPLIT_FOR_ME = re.compile(r"\b(?:me|i|i'?m|my|myself|mine)\b", I)
_SPLIT_FOR_ALL = re.compile(r"\b(?:everyone|everybody|all|evenly|equally|split|share|us)\b", I)
_ASKS_FOR_HELP = re.compile(r"\b(?:help|what\s+can\s+you|how\s+do\s+i|commands?)\b", I)


def intent_from_ai(answer: object, message: str) -> Intent | None:
    """Turn a model's answer (AI_SHAPE) into an intent, or None if it can't be trusted.

    Every part must be backed by the message: items must be words in it, a price
    needs a number in it, a split needs words like "me", "Sam" or "split"."""
    if not isinstance(answer, dict):
        return None
    action = answer.get("action")
    items = _ai_items(answer.get("items"), message)
    price = _ai_price(answer.get("price"), message)
    split = _ai_split(answer.get("split"), message)
    if action == "add" and items:
        return AddItems(tuple(items), price if len(items) == 1 else None, split)
    if action == "remove" and items:
        return RemoveItems(tuple(items))
    if action == "set_price" and len(items) == 1 and price is not None:
        return SetPrice(items[0], price)
    if action == "change_split" and len(items) == 1 and split is not None:
        return ChangeSplit(items[0], split)
    if action == "show_list":
        return ShowList()
    if action == "show_balances":
        return ShowBalances()
    if action == "paid" and "?" not in message and not QUESTION_WORDS.match(message.strip()):
        return RecordPayment()  # the bot still asks "yes or no?" before recording it
    if action == "join":
        return Join()
    if action == "help" and _ASKS_FOR_HELP.search(message):
        return Help()
    return None


def _ai_items(items: object, message: str) -> list[str]:
    """The item names that really are in the message ('avocados' for 'a couple avocados')."""
    if not isinstance(items, list) or len(items) > 20:
        return []
    found = []
    for item in items:
        if not isinstance(item, str):
            return []
        name = _tidy_name(item)
        if not name or not _said(name, message):
            return []  # one made-up item: don't trust any of it
        found.append(name)
    return found


def _said(name: str, message: str) -> bool:
    """True if every word of the name is in the message (a plural 's' may differ)."""
    said = message.casefold()
    return all(word.casefold().rstrip("s") in said for word in re.findall(r"[\w'-]+", name))


def _ai_price(price: object, message: str) -> int | None:
    if isinstance(price, bool) or not isinstance(price, (int, float)) or not re.search(r"\d", message):
        return None
    try:
        return parse_cents(f"{price:.2f}")
    except GroceryError:
        return None  # $0, or too big


def _ai_split(split: object, message: str) -> str | None:
    """Only a split the message talks about: 'sam and i will pay' -> 'me, Sam'."""
    if not isinstance(split, str) or not split.strip():
        return None
    people = [part.strip() for part in re.split(r",|\band\b", split) if part.strip()]
    people = ["me" if p.casefold() in {"i", "myself", "me"} else p for p in people]
    for person in people:
        lowered = person.casefold()
        if lowered == "me":
            if not _SPLIT_FOR_ME.search(message):
                return None
        elif lowered in {"everyone", "everybody", "all"}:
            if not _SPLIT_FOR_ALL.search(message):
                return None
        elif person.casefold() not in message.casefold():
            return None
    return ", ".join("everyone" if p.casefold() in {"everybody", "all"} else p for p in people)
