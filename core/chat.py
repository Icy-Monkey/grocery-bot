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
    prices: tuple[int | None, ...] | None = None  # one price per name: "eggs for 3.99 and milk for 4.50"


@dataclass(frozen=True)
class SmallTalk:
    """'who are you', 'how are you', 'tell me a joke', 'lol', 'bye'."""

    kind: str


@dataclass(frozen=True)
class WhoseTurn:
    """'who's paying this time?'"""


@dataclass(frozen=True)
class PaidBack:
    """'i paid sam back' (amount None: everything owed) or 'i venmoed sam $5'."""

    person: str
    amount_cents: int | None = None


@dataclass(frozen=True)
class Rename:
    """'rename milk to oat milk'; old=None: 'I meant almond milk' (the item they were just talking about)."""

    old: str | None
    new: str


@dataclass(frozen=True)
class VagueAdd:
    """'we need stuff for tacos': the bot asks which items."""

    topic: str | None = None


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


@dataclass(frozen=True)
class AskedQuestion:
    """'how much is milk usually?' (topic 'price') or 'does kroger have oat milk?' (topic 'store')."""

    topic: str
    item: str | None = None


Intent = (
    AddItems | RemoveItems | SetPrice | ChangeSplit | ShowList | ShowBalances | RecordPayment | Join | Help
    | Greeting | Thanks | AskedQuestion | VagueAdd | Rename | PaidBack | SmallTalk | WhoseTurn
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
    r"|^(?:pls|plz|please)\s+"
    r"|^(?:(?:wait|actually|oops|whoops|sorry|my\s+bad)\b|(?:no|nah|nope),)[\s,]*(?=\S)",
    I,
)
_POLITE_END = r"[\s,]+(?:please|pls|plz|thanks|thank\s+you|thx|ty|real\s+quick|rq|asap|rn|lol|thx\s+bot|bro|man)$"
_FILLER_END_KEEP_FOR_ME = re.compile(_POLITE_END, I)
_FILLER_END = re.compile(
    _POLITE_END
    # "can you add milk for me" is just polite; "just for me" / "only for me" is a split, so keep those.
    + r"|(?<!\bjust)(?<!\bonly)(?<!\bis)(?<!\bare)(?<!\bit's)(?<!\bits)[\s,]+for\s+me$",
    I,
)


_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_NUMBER_WORD = rf"(?:(?:{'|'.join(_TENS)})(?:[\s-](?:{'|'.join(_ONES[1:10])}))?|{'|'.join(_ONES)}|a|an)"


def number_from_words(words: str) -> int | None:
    """'twenty five' -> 25, 'a' -> 1, 'nine' -> 9. None if it isn't a number under 100."""
    words = words.lower().replace("-", " ").split()
    if words in (["a"], ["an"]):
        return 1
    total = 0
    for word in words:
        if word in _TENS and total == 0:
            total = 20 + 10 * _TENS.index(word)
        elif word in _ONES and (total == 0 or (total >= 20 and total % 10 == 0 and _ONES.index(word) < 10)):
            total += _ONES.index(word)
        else:
            return None
    return total


def _numbers_as_digits(text: str) -> str:
    """'one percent' -> '1%', 'five dollars' -> '$5.00', 'a dollar fifty' -> '$1.50'."""
    def money(match: re.Match) -> str:
        dollars = match.group("d")
        dollars = int(dollars) if dollars.isdigit() else number_from_words(dollars)
        cents = match.group("c") or "0"
        cents = int(cents) if cents.isdigit() else number_from_words(cents)
        if dollars is None or cents is None or cents > 99:
            return match.group(0)
        return f"${dollars}.{cents:02d}"

    text = re.sub(
        rf"\b(?P<d>{_NUMBER_WORD}|\d+)\s+(?:dollars?|bucks?)(?:\s+(?:and\s+)?(?P<c>{_NUMBER_WORD}|\d{{1,2}})(?:\s+cents?)?)?\b",
        money, text, flags=re.IGNORECASE,
    )
    return re.sub(
        rf"\b(?P<n>{_NUMBER_WORD}|\d+(?:\.\d+)?)\s*(?:percent|pct)\b",
        lambda m: f"{m.group('n') if m.group('n')[0].isdigit() else number_from_words(m.group('n'))}%",
        text, flags=re.IGNORECASE,
    )


def clean_message(text: str, for_me_is_polite: bool = True) -> str:
    """Strip politeness and filler: 'hey can u pls add milk thanks!' -> 'add milk'.
    In answers, a trailing 'for me' means who it's for, so for_me_is_polite=False keeps it."""
    text = _numbers_as_digits(" ".join(text.split())).strip(" ?!.,;:~")
    end = _FILLER_END if for_me_is_polite else _FILLER_END_KEEP_FOR_ME
    while True:
        shorter = end.sub("", _FILLER_START.sub("", text)).strip(" ?!.,;:~")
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
    r"|^what\s+we\s+need$|^(?:list|cart)\s+please$"
    r"|^(?:anything\s+else|is\s+there\s+anything|do\s+we\s+need\s+anything|need\s+anything)\b(?:.*\bneed)?"
    r"|^(?:what'?s|what\s+is)\s+the\s+total\b|^how\s+much\s+(?:is|does|do)\s+(?:everything|it\s+all|all\s+of\s+it|"
    r"the\s+(?:whole\s+)?list|the\s+total|we\s+have)\b|^total$|^(?:the\s+)?total\s+so\s+far$"
    r"|^what\s+(?:do|did)\s+(?:we|i)\s+(?:have|got)\b|^what(?:'s|\s+is)\s+on\s+(?:there|it)\b|^what\s+have\s+we\s+got\b",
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
    r"^(?:split|share|divide)\s+(?:the\s+)?(?P<item>.+?)\s+(?P<how>(?:with|between|among|amongst|by)\s+.+|evenly|equally|"
    r"(?:\w+|\d+)\s+ways|(?:in|into)\s+(?:\w+|\d+))$"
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
_STORE_PRICE = re.compile(
    r"^(?:(?:ok\s+|okay\s+|yeah\s+|yes\s+)?(?:use|go\s+with|take|put|make\s+it)\s+)?(?:the\s+)?"
    r"(?:(?:store|kroger|qfc|fred\s+meyer)(?:'?s)?\s+price|that\s+price|their\s+price|the\s+price\s+(?:you|u)\s+"
    r"(?:said|found|showed|got)|what\s+(?:the\s+store|they|you)\s+(?:says?|charges?|said|found))$",
    I,
)
def wants_store_price(text: str) -> bool:
    """'store price', 'use that price': take the price the bot just showed from the group's store."""
    return bool(_STORE_PRICE.match(clean_message(text)))


_SAME_PRICE = re.compile(
    r"^(?:the\s+)?(?:same(?:\s+(?:as|price\s+as)\s+(?:last\s+time|before|usual))?|same\s+price|last\s+(?:time'?s\s+)?price|"
    r"what\s+it\s+(?:was|cost)\s+(?:last\s+time|before)|the\s+usual(?:\s+price)?|usual\s+price)$",
    I,
)
_PRICE_TEXT = re.compile(rf"^\$?\s?(?:{_NUMBER})(?:\s*(?:dollars?|bucks|usd))?$", I)

QUESTION_WORDS = re.compile(
    r"^(?:who|what|whats|when|where|wheres|why|how|hows|which|is|are|do|does|did|can|should|will|would|could)\b"
    r"|^any\s+(?:deals|sales|coupons|specials|discounts)\b", I
)
_VERBS = {
    "add": "add", "put": "add", "remove": "remove", "delete": "remove", "show": "list", "list": "list",
    "balance": "balance", "balances": "balance", "owe": "balance",
}


def understand(text: str) -> Intent | NotUnderstood:
    """Work out what a message to the bot means."""
    message = clean_message(text)
    if not message or _GREETING.match(message):
        return Greeting()
    for kind, pattern in _SMALL_TALK.items():
        if pattern.search(message):
            return SmallTalk(kind)
    if _WHOSE_TURN.search(message):
        return WhoseTurn()
    if paid_back := _paid_back(message):
        return paid_back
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
    if re.fullmatch(r"(?:add|put|get|buy|add\s+something|add\s+stuff)", message, I):
        return VagueAdd()
    if re.fullmatch(r"(?:remove|delete|drop|take\s+off|cross\s+off)", message, I):
        return NotUnderstood()
    if correction := _correction(message):
        return correction
    if match := _SPLIT_ITEM.match(message):
        if match.group("item"):
            how = match.group("how")
            evenly = how.lower() in ("evenly", "equally") or re.fullmatch(r"(?:\w+\s+ways|(?:in|into)\s+\w+)", how, I)
            split = "everyone" if evenly else people_text(how, with_me=how.lower().startswith("with"))
            return ChangeSplit(_tidy_name(match.group("item")), split)
        return ChangeSplit(_tidy_name(match.group("item2")), "me")
    if match := _PRICE.match(message):
        price_text = (match.group("price") or match.group("price2")).strip()
        item = _tidy_name(match.group("item") or match.group("item2"))
        if item and _SAME_PRICE.match(price_text):
            return SetPrice(item, None)
        if item and _PRICE_TEXT.match(price_text):
            return SetPrice(item, _price(price_text))
    if (topic := question_topic(message)) and (text.strip().endswith("?") or QUESTION_WORDS.match(message)):
        return AskedQuestion(topic, _question_item(message))
    return NotUnderstood(_guess(message))


_STORE_NAMES = (
    r"kroger|qfc|fred\s+meyers?|ralphs|king\s+soopers|fry'?s|smith'?s|harris\s+teeter|walmart|target|costco|aldi|"
    r"trader\s+joe'?s|whole\s+foods|publix|safeway|heb|h-e-b|meijer|wegmans"
)
_SMALL_TALK = {
    "who": re.compile(r"^(?:who|what)\s+(?:are|r)\s+(?:you|u)\b|^what'?s\s+your\s+name|^are\s+(?:you|u)\s+(?:a\s+)?"
                      r"(?:bot|human|real|robot|ai|person)\b", I),
    "how": re.compile(r"^(?:how\s+(?:are|r)\s+(?:you|u)(?:\s+doing)?|how'?s\s+it\s+going|how\s+(?:you|u)\s+doing|hru|wyd)$", I),
    "joke": re.compile(r"\bjokes?\b|make\s+me\s+laugh|say\s+something\s+funny", I),
    "laugh": re.compile(r"^(?:lol|lmao|lmfao|haha+|hehe+|rofl|xd|😂|🤣)(?:\s*(?:lol|lmao|haha+|😂|🤣))*$", I),
    "bye": re.compile(r"^(?:good\s*night|gn|night|bye|goodbye|see\s+ya|cya|later|ttyl)$", I),
    "shopping": re.compile(rf"\b(?:heading|going|off|on\s+my\s+way)\s+to\s+(?:the\s+)?(?:store|{_STORE_NAMES}|"
                           r"grocery|groceries)\b|\bi'?ll\s+(?:get|grab|buy|pick\s+up)\s+(?:everything|it\s+all|"
                           r"the\s+(?:stuff|groceries|list))\b|\bi'?m\s+(?:going\s+)?(?:grocery\s+)?shopping\b", I),
    "rude": re.compile(r"^(?:bad\s+bot|(?:you'?re|ur|you\s+are)\s+(?:dumb|stupid|useless|broken|bad))$", I),
}
_WHOSE_TURN = re.compile(
    r"\bwho'?s\s+(?:paying|buying|shopping|going|turn)\b|\bwhose\s+turn\b"
    r"|\bwho\s+(?:should|has\s+to|needs\s+to|is\s+gonna|is\s+going\s+to)\s+(?:pay|buy|shop|go)\b",
    I,
)
_PERSON = r"(?:<@!?\d+>|@?[a-z][\w'.-]*)"
_PAID_BACK = re.compile(
    rf"^(?:i|we)\s+(?:just\s+)?(?:paid|sent|gave|venmo'?d|venmoed|zelled|cash\s*apped|paid\s+back)\s+(?P<who>{_PERSON})"
    rf"(?:\s+back)?(?:\s+(?P<amount>\$?\s?{_NUMBER}(?:\s*(?:dollars?|bucks))?))?(?:\s+back)?(?:\s+for\s+.+)?$"
    rf"|^(?:i|we)\s+(?:just\s+)?(?:paid|sent|gave)\s+(?P<amount2>\$?\s?{_NUMBER}(?:\s*(?:dollars?|bucks))?)\s+(?:back\s+)?to\s+"
    rf"(?P<who2>{_PERSON})(?:\s+back)?$"
    rf"|^(?:i'?m\s+|we'?re\s+)?(?:settled?(?:\s+up)?|square|even|all\s+square)\s+with\s+(?P<who3>{_PERSON})(?:\s+now)?$",
    I,
)


def _paid_back(message: str) -> PaidBack | None:
    """'i paid sam back', 'i venmoed sam $5', 'sent 10 to alex', 'settled up with sam'."""
    match = _PAID_BACK.match(message)
    if not match:
        return None
    who = (match.group("who") or match.group("who2") or match.group("who3")).lstrip("@")
    if not who.startswith("<@") and (not _looks_like_people(who) or who.lower() in
                                     {"for", "everything", "it", "all", "back", "the", "groceries", "everyone"}):
        return None
    amount = match.group("amount") or match.group("amount2")
    return PaidBack(who, _price(amount.replace("$", "").strip()) if amount else None)


_RENAME = re.compile(
    r"^(?:rename|change|switch|swap|replace|make|call)\s+(?:the\s+)?(?P<old>.+?)\s+(?:to|into|with|as)\s+(?P<new>.+)$", I
)
_MEANT = re.compile(
    r"^(?:i\s+meant|i\s+mean|meant|make\s+(?:it|that)|change\s+(?:it|that)\s+to|it\s+should\s+be|should\s+be|"
    r"(?:it'?s|its|it\s+is)\s+actually)\s+(?P<new>.+)$",
    I,
)


def _correction(message: str) -> Intent | None:
    """'rename milk to oat milk', 'change the milk to just me', 'i meant almond milk', 'make it 5'."""
    if match := _RENAME.match(message):
        old, new = _tidy_name(match.group("old")), match.group("new").strip()
    elif match := _MEANT.match(message):
        old, new = "it", match.group("new").strip()
    else:
        return None
    if _PRICE_TEXT.match(new):
        return SetPrice(old, _price(new))
    if _SAME_PRICE.match(new):
        return SetPrice(old, None)
    rest, split = _split_in(new)
    if split and not rest.strip(" ,"):
        return ChangeSplit(old, split)
    name = item_name_with_amount(new)
    if not name or not old:
        return None
    return Rename(None if refers_back(old) else old, name)


_STORE_TOPIC = re.compile(
    r"\b(?:they|you|u|it)\s+(?:have|has|got)\b|\b(?:brands?|sell|sells|carry|carries|stock|stocked|cheaper|cheapest|"
    r"expensive|aisle|where|stores?|size|sizes|big|bigger|biggest|small|smaller|box|boxes|"
    rf"{_STORE_NAMES}|"
    r"delivery|deliver|on\s+sale|sale|coupons?|deals?|options?|available)\b",
    I,
)
_PRICE_TOPIC = re.compile(r"\b(?:how\s+much|cost|costs|price|prices|pricey|usually|normally|last\s+time|go\s+for)\b", I)


def question_topic(question: str) -> str | None:
    """'store' for what a store has or charges, 'price' for what something costs, else None."""
    if _STORE_TOPIC.search(question):
        return "store"
    if _PRICE_TOPIC.search(question):
        return "price"
    return None


_AT_A_STORE = r"(?:\s+(?:at|in|from)\s+(?:the\s+)?(?:store|" + _STORE_NAMES + r"|.+?\s+(?:store|aisle)))?"
_WHATS = r"(?:what'?s|whats|what\s+is|what\s+are)"


def _question_item(question: str) -> str | None:
    """The item a question is about: 'how much is milk usually' -> 'milk'; 'how much is it' -> None.
    Keeps 'cheapest' and 'on sale' ('whats the cheapest peanut butter' -> 'cheapest peanut butter'),
    and 'X or Y' for comparing ('what's cheaper, almond milk or oat milk' -> 'almond milk or oat milk')."""
    question = question.strip().rstrip("?!. ")
    match = re.search(
        r"^how\s+much\s+(?:is|are|was|were|does|do|did|would|will)\s+(?P<a>.+?)"
        r"(?:\s+(?:usually|normally|typically|cost|costs|go\s+for|run|be|last\s+time|at\s+.+))*$"
        rf"|^(?:do|does|can|could|will|would|is|are)\s+(?:they|you|u|it|{_STORE_NAMES}|the\s+store|"
        r"there)\s+(?:have|sell|carry|stock|got|any)\s+(?:any\s+)?(?P<b>.+?)(?:\s+(?:at|in)\s+.+)?$"
        rf"|^{_WHATS}\s+(?:the\s+)?(?:price|prices|cost)\s+(?:of|for|on)\s+(?P<c>.+?){_AT_A_STORE}$"
        # where are the eggs / where's the pasta / which aisle is the pasta in
        rf"|^(?:where|wheres)(?:'s|\s+is|\s+are|\s+do\s+(?:they|i|we)\s+(?:keep|find|get))?\s+(?:the\s+)?(?P<d>.+?){_AT_A_STORE}$"
        rf"|^(?:which|what)\s+aisle\s+(?:is|are|has|for)\s+(?:the\s+)?(?P<e>.+?)(?:\s+in)?{_AT_A_STORE}$"
        # is the coffee on sale / are bananas in stock
        rf"|^(?:is|are)\s+(?:the\s+)?(?P<f>.+?)\s+(?P<f2>on\s+sale|in\s+stock|available|cheap|expensive){_AT_A_STORE}$"
        # any deals on chicken
        rf"|^any\s+(?:deals|sales|coupons|specials|discounts)\s+(?:on|for)\s+(?P<g>.+?){_AT_A_STORE}$"
        # whats the cheapest peanut butter / which oat milk is cheapest
        rf"|^(?:{_WHATS}|which\s+is|which\s+one\s+is)\s+(?:the\s+)?(?P<h>(?:cheapest|least\s+expensive)\s+.+?){_AT_A_STORE}$"
        r"|^which\s+(?P<i>.+?)\s+is\s+(?:the\s+)?cheapest$"
        # what's cheaper, almond milk or oat milk
        rf"|^(?:{_WHATS}|which\s+is|which\s+one\s+is|is\s+it)\s+cheaper,?\s+(?P<j>.+?\s+or\s+.+?){_AT_A_STORE}$"
        # is 2% or whole milk cheaper / which is cheaper: coke or pepsi
        rf"|^(?:is|are)\s+(?:the\s+)?(?P<k>.+?\s+or\s+.+?)\s+cheaper{_AT_A_STORE}$"
        rf"|^which\s+is\s+cheaper:?\s+(?P<l>.+?\s+or\s+.+?){_AT_A_STORE}$",
        question, I,
    )
    if not match:
        return None
    groups = match.groupdict()
    if groups["f"] and groups["f2"].lower() == "on sale":
        name = f"{_tidy_name(groups['f'])} on sale"
    elif groups["g"]:
        name = f"{_tidy_name(groups['g'])} on sale"
    elif groups["i"]:
        name = f"cheapest {_tidy_name(groups['i'])}"
    else:
        found = next(value for key, value in groups.items() if value and key != "f2")
        name = _tidy_name(found)
    if not name or refers_back(name) or name.lower() in _NOT_ITEMS:
        return None
    return name


# "where are you", "where is everyone": people, not groceries.
_NOT_ITEMS = {"you", "u", "everyone", "everybody", "we", "they", "i", "me", "he", "she", "them", "us", "y'all",
              "you guys", "the bot", "it", "my stuff", "our stuff", "the list", "list"}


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


_VAGUE = re.compile(
    r"^(?:some\s+)?(?:stuff|things|ingredients|supplies|groceries|food|everything|something|what\s+we\s+need)"
    r"(?:\s+(?:for|to\s+make|to\s+cook)\s+(?P<topic>.+))?$",
    I,
)


def read_add(rest: str) -> AddItems | VagueAdd | None:
    """'2 gallons of milk for $4.99 split with Sam' -> AddItems(('milk (2 gallons)',), 499, 'me, Sam')."""
    rest = re.sub(rf"\s+(?:to|in|into|on|onto|for)\s+(?:{_LIST_WORDS}|there|it)\b", " ", rest, flags=I)
    rest, split_text = extract_split(rest)
    if vague := _VAGUE.match(rest.strip(" ,.")):
        return VagueAdd(_tidy_name(vague.group("topic")) if vague.group("topic") else None)
    parts = _item_parts(rest)
    priced = [extract_price(" " + part) for part in parts]
    if len(parts) > 1 and sum(price is not None for _, price in priced) >= 2:  # a price for each
        pairs = [(name, price) for text, price in priced if (name := item_name_with_amount(text))]
        if not pairs:
            return None
        return AddItems(tuple(name for name, _ in pairs), None, split_text, tuple(price for _, price in pairs))
    rest, price_cents = extract_price(rest)
    names = [name for part in _item_parts(rest) if (name := item_name_with_amount(part))]
    if not names:
        return None
    return AddItems(tuple(names), price_cents, split_text)


_AMOUNT = r"(?:\d+(?:\.\d+)?|a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|half\s+a)"
_CONTAINER = (r"(?:gallons?|gal|lbs?|pounds?|oz|ounces?|bags?|box(?:es)?|bottles?|cans?|cartons?|jars?|loaf|loaves|packs?|"
              r"packages?|bunch(?:es)?|cases?|heads?|dozen|liters?|kg|blocks?|tubs?|containers?|rolls?|sticks?|pints?|quarts?)")


def item_name_with_amount(text: str) -> str | None:
    """Keep how much in the name: 'a dozen eggs' -> 'eggs (dozen)', '2 gallons of milk' -> 'milk (2 gallons)',
    'bananas x6' -> 'bananas (6)'. Plain names are tidied: 'some of the milk' -> 'milk'."""
    text = re.sub(r"^(?:(?:some|the|more|another|also|our|my|like|about|around|maybe|probably)\s+)+", "",
                  " ".join(text.split()).strip(" .,;:!?\"'"), flags=I)
    name = amount = None
    if match := re.match(rf"^(?P<q>{_AMOUNT}\s+)?(?P<unit>{_CONTAINER})\s+(?:of\s+)?(?P<name>.+)$", text, I):
        count = (match.group("q") or "").strip().lower()
        unit = match.group("unit")
        if unit.lower() == "dozen" and count in ("", "a", "an", "one", "1"):
            amount = "dozen"
        elif count.startswith("half"):
            amount = f"half {unit}"
        else:
            number = count if count[:1].isdigit() else number_from_words(count) if count else 1
            amount = f"{number} {unit}"
        name = match.group("name")
    elif match := re.match(r"^(?P<q>\d+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+(?P<name>[a-z].*)$", text, I):
        amount, name = (match.group("q") if match.group("q").isdigit() else str(number_from_words(match.group("q")))), match.group("name")
    elif match := re.match(r"^(?P<name>.+?)\s*[x×]\s*(?P<q>\d+)$", text, I):
        amount, name = match.group("q"), match.group("name")
    else:
        name = text
    name = _tidy_name(name)
    if name.isupper() and len(name) > 3:
        name = name.lower()  # "ADD MILK" -> "milk" (but keep "BBQ")
    if not name or re.fullmatch(r"(?:it|that|this|them|those|stuff|something|things?|some|everything|all|it\s+all|"
                                r"add|remove|delete|drop|put|buy|get|list|help|yes|no|skip)", name, I):
        return None
    return f"{name} ({amount})" if amount and amount not in ("0", "0 dozen") else name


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
        (r"[\s,]+(?:for|between)\s+(?P<who>[a-z][\w'-]*(?:\s*(?:,|and|&)\s*[a-z][\w'-]*)+)$",
         lambda m: None if _is_compound(m.group("who")) else people_text(m.group("who"))),
    )
    for pattern, make in patterns:
        match = re.search(pattern, text, I)
        if match and (split := make(match)) and _looks_like_people(split):
            return text[: match.start()], split
    return text, None


_NOT_A_NAME = re.compile(r"\b(?:the|a|an|they|them|do|does|have|has|is|are|it|that|this|what|which|if|when|guy|girl|"
                         r"person|people|store|one|percent|brand)\b", I)


def _is_compound(text: str) -> bool:
    """'mac and cheese' is one grocery item, not two people."""
    return " ".join(text.lower().split()) in _COMPOUNDS


def _looks_like_people(split: str) -> bool:
    """'me, Sam' or 'everyone' yes; 'do they have 1%' or 'the guy downstairs' no."""
    return all(len(person.split()) <= 2 and not _NOT_A_NAME.search(person) for person in split.split(", "))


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


_PER_UNIT = (r"(?:\s*(?:/|\bper\b|\ba\b|\ban\b)\s*(?:gallon|gal|lb|pound|oz|ounce|dozen|pack|bag|box|bottle|can|kg|"
             r"piece|bunch|carton|jar|loaf|each|unit|item)s?\b|\s+(?:each|ea)\b)?")


def extract_price(text: str) -> tuple[str, int | None]:
    """Find a price: returns the text without it, and cents (or None). '4.99' alone needs 2 decimals."""
    not_a_size = rf"(?!\s*(?:{_UNITS}))"
    patterns = (
        rf"(?:[\s,]+(?:for|at|@|costs?|costing|priced\s+at|which\s+is|it'?s|is|=))?[\s,]*\$\s?(?P<p>{_NUMBER}){not_a_size}{_PER_UNIT}",
        rf"[\s,]+(?:for|at|@|costs?|costing|priced\s+at)\s+(?P<p>{_NUMBER})(?:\s*(?:dollars?|bucks|usd))?\b{not_a_size}{_PER_UNIT}",
        rf"[\s,]+(?P<p>{_NUMBER})\s*(?:dollars?|bucks|usd)\b{_PER_UNIT}",
        r"[\s,]+(?P<p>\d+\.\d{2})(?=$|[\s,/])" + not_a_size + _PER_UNIT,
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


def _item_parts(text: str) -> list[str]:
    """'milk, eggs and mac and cheese' -> ['milk', 'eggs', 'mac and cheese'] (not tidied yet)."""
    protected = text
    for compound in _COMPOUNDS:
        protected = re.sub(re.escape(compound), compound.replace(" and ", " \x00 "), protected, flags=I)
    parts = re.split(r"\s*(?:,|&|\+|\bplus\b|\band\s+also\b|\band\b|\balso\b)\s*", protected, flags=I)
    return [part.replace(" \x00 ", " and ") for part in parts if part.strip()]


def split_item_names(text: str) -> list[str]:
    """'milk, eggs and mac and cheese' -> ['milk', 'eggs', 'mac and cheese']."""
    names = []
    for part in _item_parts(text):
        name = _tidy_name(part)
        if name and not re.fullmatch(r"(?:it|that|this|them|those|stuff|something|things?|some)", name, I):
            names.append(name)
    return names


def _tidy_name(text: str) -> str:
    """Drop words around a name: 'some more of the milk' -> 'milk'."""
    name = " ".join(text.split()).strip(" .,;:!?\"'")
    previous = None
    while previous != name:
        previous = name
        name = re.sub(r"^(?:a\s+couple(?:\s+of)?|a\s+few|a\s+bunch\s+of|a\s+lot\s+of|some\s+more|more\s+of\s+the|"
                      r"some|a|an|the|more|another|also|our|my|that|those|these|any)\s+", "", name, flags=I)
        name = re.sub(r"\s+(?:too|as\s+well|also|again)$", "", name, flags=I)
    return name


# --- Answers to the bot's questions ---


@dataclass(frozen=True)
class Details:
    """An answer to 'which brand? what price? who shares it?' (any or all of them)."""

    kind: str | None = None  # brand or size words, like "Lactaid 2%"
    price_cents: int | None = None
    same_price: bool = False  # "same as last time"
    store_price: bool = False  # "use the store price": what the bot just showed from the group's store
    split_text: str | None = None
    skip: bool = False  # "any", "just add it": keep it as it is
    question: str | None = None  # something they asked the bot, like "do they have 1%"

    @property
    def empty(self) -> bool:
        return not (self.kind or self.price_cents or self.same_price or self.store_price or self.split_text)


_YES = re.compile(r"^(?:y|yes|yeah|yep|yup|ya|yea|sure|ok|okay|k|correct|right|do\s+it|go\s+ahead|please\s+do|"
                  r"yes\s+please|confirm|confirmed|that'?s\s+right|exactly|mhm|affirmative|bet)$", I)
_NO = re.compile(r"^(?:n|no|nope|nah|no\s+thanks|cancel|stop|don'?t|dont|never\s*mind|nvm|wrong|not\s+that|"
                 r"forget\s+it|no\s+way)$", I)
_SKIP = re.compile(r"^(?:any|anything|whatever|doesn'?t\s+matter|does\s+not\s+matter|no\s+preference|skip|"
                   r"just\s+add\s+it|add\s+it|leave\s+it|leave\s+it\s+like\s+that|it'?s\s+fine|fine|idc|i\s+don'?t\s+care|"
                   r"dont\s+care|don'?t\s+know|idk|not\s+sure|any\s+is\s+fine|no\s+idea|that'?s\s+it|"
                   r"(?:whatever'?s\s+|whichever'?s\s+|whatever\s+is\s+|the\s+)?(?:cheapest|cheap)(?:\s+ones?)?"
                   r"(?:\s+(?:they\s+have|you\s+can\s+find|there\s+is|possible|please|pls))?|up\s+to\s+you|you\s+pick|you\s+choose|surprise\s+me|"
                   r"either|either\s+one|nothing|none|no\s+brand|whatever\s+they\s+have|whatever'?s\s+there)$", I)
_ANY_BRAND = re.compile(r"\b(?:any|no|whatever|whichever|generic|store)\s+(?:brand|kind|type)(?:\s+is\s+fine)?\b"
                        r"|\b(?:brand|kind)\s+(?:doesn'?t|does\s+not)\s+matter\b", I)


def refers_back(name: str) -> bool:
    """'it', 'that', 'those': the item being talked about, not a new one."""
    return name.casefold() in {"it", "that", "this", "them", "those", "these", "that one", "this one",
                               "it's", "its", "it is", "that's", "thats", "they're", "theyre"}


def yes_or_no(text: str) -> bool | None:
    """True for yes, False for no, None if it's neither."""
    message = clean_message(text)
    if _YES.match(message):
        return True
    if _NO.match(message):
        return False
    return None


_HEDGES = re.compile(
    r"\b(?:i\s+guess|i\s+think|i\s+believe|i'?d\s+say|probably|prob|maybe|roughly|approximately|approx|"
    r"around|about|like|or\s+so|ish|i\s+suppose)\b", I
)
_LEADS = re.compile(
    r"^(?:and|but|also|plus|oh|oh\s+and|then|wait|so|ok|okay|um+|uh+|hmm+|well)\b[\s,]*"
    r"|^(?:it'?ll\s+be|it\s+will\s+be|it\s+would\s+be|it\s+should\s+be|it'?s|its|it\s+is|that'?s|make\s+it|should\s+be|"
    r"let'?s\s+do|let'?s\s+go\s+with|go\s+with|get|i\s+want|i'?d\s+like|i\s+need|we\s+want|we\s+need)\s+",
    I,
)
_HAS_KIND = re.compile(r"^(?:do|does|can|could|would|will|is|are)\s+(?:they|it|you|u|the\s+store|there|we)\s+"
                       r"(?:have|sell|carry|stock|got|make|get|any)\s+(?:any\s+)?(?P<kind>.+)$", I)


def _clauses(text: str) -> list[tuple[str, bool]]:
    """Split an answer into parts, noting which are questions:
    'for me, and do they have 1%?' -> [('for me', False), ('do they have 1%', True)]."""
    raw = " ".join(text.split())
    parts = re.split(r"(?<=\?)\s*|\s*[,;]\s*|\s+(?=and\s+(?:do|does|is|are|can|could|what|how|which|where|will|would)\b)", raw, flags=I)
    clauses = []
    for part in parts:
        if not part or not part.strip(" ?!.,"):
            continue
        clause = clean_message(part, for_me_is_polite=False)
        previous = None
        while previous != clause:
            previous = clause
            clause = _LEADS.sub("", clause).strip(" ,")
        asked = part.strip().endswith("?") or bool(QUESTION_WORDS.match(clause))
        if not asked:
            clause = " ".join(_HEDGES.sub(" ", clause).split())
        if clause:
            clauses.append((clause, asked))
    return clauses


def read_details(text: str) -> Details:
    """Read an answer like 'Lactaid 2%, 4.99, split evenly' (in any order, any parts left out).

    Each part is read on its own: a price, who shares it, 'same as last time', 'idk' (skip),
    a question for the bot, or else the brand or kind."""
    message = clean_message(text)
    if _SKIP.match(message) or yes_or_no(message) is not None:
        return Details(skip=True)  # "yes"/"no"/"nah" to "which brand?": keep it as it is
    kinds: list[str] = []
    questions: list[str] = []
    price_cents = None
    same_price = store_price = skipped = False
    split_text = None
    for clause, asked in _clauses(text):
        if asked:
            questions.append(clause)
            if has := _HAS_KIND.match(clause):  # "do they have 1%?": they want 1%
                kind = _ANY_BRAND.sub(" ", has.group("kind")).strip()
                if kind and _looks_like_a_kind(kind, asked=False):
                    kinds.append(kind)
            continue
        if _SKIP.match(clause) or _ANY_BRAND.fullmatch(clause) or yes_or_no(clause) is not None:
            skipped = True
            continue
        rest = _ANY_BRAND.sub(" ", clause)
        if _STORE_PRICE.match(rest.strip()):
            store_price = True
            continue
        if _SAME_PRICE.match(rest.strip()):
            same_price = True
            continue
        rest, split = _split_in(rest)
        split_text = split or split_text
        rest, price = extract_price(" " + rest)
        if price is None:
            rest, price = _bare_price(rest)
        price_cents = price if price is not None else price_cents
        kind = re.sub(r"\b(?:brand|kind|type|please|the|one|price|split|just|only|i\s+want|get|make\s+it)\b", " ",
                      rest, flags=I)
        kind = " ".join(kind.split()).strip(" .;:-&") or None
        if kind and _looks_like_a_kind(kind, asked=False):
            kinds.append(kind)
    details = Details(
        kind=" ".join(kinds) or None,
        price_cents=price_cents,
        same_price=same_price,
        store_price=store_price,
        split_text=split_text,
        question="; ".join(questions) or None,
    )
    if details.empty and not details.question and skipped:
        return Details(skip=True)
    return details


def _split_in(clause: str) -> tuple[str, str | None]:
    """Who shares it, from one part of an answer: 'split with Sam', 'just me', 'everyone'."""
    rest, split = extract_split(" " + clause)
    if split is not None:
        return rest, split
    bare = re.search(rf"(?:^|\s+)(?:split\s+|for\s+)?(?P<who>evenly|equally|{_EVERYONE}|just\s+me|only\s+me|me|mine"
                     r"|me\s+(?:and|&)\s+.+|with\s+.+|between\s+.+)$", clause, I)
    if not bare:
        return clause, None
    who = bare.group("who")
    if re.fullmatch(r"evenly|equally", who, I):
        return clause[: bare.start()], "everyone"
    if re.fullmatch(r"just\s+me|only\s+me|me|mine", who, I):
        return clause[: bare.start()], "me"
    people = people_text(who, with_me=who.lower().startswith("with"))
    if not _looks_like_people(people):
        return clause, None  # "with the red cap" is not a list of people
    return clause[: bare.start()], people


def _bare_price(clause: str) -> tuple[str, int | None]:
    """A price with nothing around it, in an answer to 'how much?': '5', '4.5', 'two fifty', 'five'."""
    match = re.search(rf"(?:^|\s+)(?:price\s+)?(?P<p>{_NUMBER})(?=$|[\s/])(?!\s*(?:{_UNITS})){_PER_UNIT}", clause, I)
    if match:
        return clause[: match.start()] + " " + clause[match.end():], _price(match.group("p"))
    words = clause.lower().replace("-", " ").split()
    if not words or any(not re.fullmatch(_NUMBER_WORD, word, I) for word in words):
        return clause, None
    for cut in range(1, len(words)):  # "two fifty" -> $2.50, "four ninety nine" -> $4.99
        dollars, cents = number_from_words(" ".join(words[:cut])), number_from_words(" ".join(words[cut:]))
        if dollars is not None and cents is not None and dollars < 10 <= cents and cut == 1:
            return "", dollars * 100 + cents
    whole = number_from_words(" ".join(words))
    return ("", whole * 100) if whole else (clause, None)


_NOT_A_KIND = re.compile(
    r"\b(?:i|you|u|we|they|he|she|it|is|are|was|were|do|does|did|what|why|how|who|when|where|which|hmm+|huh|uh+|"
    r"um+|lol|lmao|idk|wait|ok|okay|yes|no|maybe|or|with|for|can|could|should|would|ways|split|"
    r"like|about|around|roughly|approximately|probably|bucks?|dollars?|will|be|gonna|per|each|cents?)\b",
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
_ABOUT_THE_LIST = re.compile(r"\b(?:list|cart|need|needs|have|got|so\s+far|buy|get|shopping|groceries|on\s+there)\b", I)
_ABOUT_MONEY_OWED = re.compile(r"\b(?:owe|owes|owed|owing|balances?|square|even|debts?|tab|pay|paid|money|settle)\b", I)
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
    if action == "show_list" and _ABOUT_THE_LIST.search(message):
        return ShowList()
    if action == "show_balances" and _ABOUT_MONEY_OWED.search(message):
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
        if not name or not re.search(r"[a-z]", name, I) or not _said(name, message):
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
