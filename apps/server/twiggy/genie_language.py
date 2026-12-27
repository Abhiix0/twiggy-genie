"""Bounded command and constraint interpretation for Romanized Hindi and Hinglish."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class LanguageTurn:
    text: str
    hinglish: bool = False
    browse: bool = False
    clarify: bool = False
    alternative: tuple[str, bool] | None = None
    unverified_ingredients: tuple[str, ...] = ()


HINDI = re.compile(
    r"\b(?:bhai|mujhe|muje|chahiye|chaiye|dikhao|dikha do|dikhana|kar do|karo|karna|"
    r"nahi|nahin|nhi|nai|mat|haan|han|lekin|agar|wala|wali|wale|pichli|pichhli|"
    r"khana|khaun|kuch|andar|zyada|sasta|sasti|jaldi|mera|meri|aur|dono|rupaye|bina|logon|"
    r"se allergy)\b"
)
NO = r"(?:nahi|nahin|nhi|nai)"
NUMBER = r"(?:[0-9]+|ek|do|teen|chaar|char|paanch|panch)"
NUMBERS = {
    "ek": "1",
    "do": "2",
    "teen": "3",
    "chaar": "4",
    "char": "4",
    "paanch": "5",
    "panch": "5",
}
ORDINALS = {
    "pehla": "first",
    "pehli": "first",
    "pehle": "first",
    "dusra": "second",
    "doosra": "second",
    "dusre": "second",
    "doosre": "second",
    "teesra": "third",
    "teesre": "third",
}
ORDINAL = "|".join(ORDINALS)
EXACT = (
    (r"(?:mera|meri) cart dikha(?:o| do)", "Show my cart"),
    (r"(?:pichli|pichhli) baar maine kya order kiya tha", "What did I order last time?"),
    (r"(?:wahi|vahi) wala phir se dikha(?:o| do)", "Find something like my previous order"),
    (r"(?:mera )?favou?rite kuch suggest karo", "Suggest my favourites"),
    (r"mera usual order (?:kar do|karo)", "Order my usual"),
    (r"(?:order ka status kya hai|mera order (?:kahan|kaha) hai)", "Where is my order?"),
    (r"(?:mera )?order cancel (?:kar do|karo)(?: (.+))?", r"Cancel my order \1"),
    (r"(?:abhi )?kya khaun", "What should I eat right now?"),
    (r"(?:kuch )?sast[ai] dikha(?:o| do)", "Something cheaper"),
    (r"woh hata do", "Remove that"),
    (r"(?:ek plate aur add karo|ek aur plate add kar do)", "Another portion"),
    (r"(?:mera )?(?:checkout|order preview|order ka total) dikha(?:o| do)", "Checkout"),
    (r"(?:mehenge|high[ -]value) order (?:ko )?approve (?:kar do|karo)", "Approve high value"),
    (r"(?:budget overage|budget se zyada kharch) approve (?:kar do|karo)", "Approve budget"),
)
EXCLUSION_WORDS = {
    "peanut": "peanuts",
    "peanuts": "peanuts",
    "groundnuts": "peanuts",
    "groundnut": "peanuts",
    "moongfali": "peanuts",
    "mungfali": "peanuts",
    "dairy": "dairy",
    "milk": "dairy",
    "doodh": "dairy",
    "gluten": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybeans": "soy",
    "egg": "egg",
    "eggs": "egg",
    "anda": "egg",
    "ande": "egg",
    "nuts": "nuts",
    "nut": "nuts",
    "tree nuts": "tree nuts",
    "tree nut": "tree nuts",
    "tree_nut": "tree nuts",
    "tree-nut": "tree nuts",
    "shellfish": "shellfish",
    "prawns": "shellfish",
}
ALLERGEN = "|".join(sorted(EXCLUSION_WORDS, key=len, reverse=True))
ALLERGEN_LIST = rf"\b((?:{ALLERGEN})(?:(?:\s*,\s*|\s+(?:aur|and|ya|or)\s+)(?:{ALLERGEN}))*)\b"
MEAT = r"(?:chicken|mutton|fish|meat|pork|beef)"
NON_INGREDIENT_NEGATIONS = {
    "abhi",
    "order",
    "karna",
    "kar",
    "karo",
    "cancel",
    "cancellation",
    "haan",
    "han",
    "yes",
    "it",
    "do",
    "chahiye",
    "chaiye",
    "dikhao",
    "show",
}

QUESTION_MARKS = "?？؟"


def is_question(text: str) -> bool:
    """Recognize uncertainty before stripping punctuation from a command."""
    return any(mark in text for mark in QUESTION_MARKS) or bool(
        re.search(
            r"^\s*(?:(?:can|could|may|might|should|shall|would|will|do|did|does|"
            r"am|are|is)\s+(?:i|we|you|it|this|that)\b|kya\b)",
            text,
            re.I,
        )
    )


def number(text: str) -> str:
    return NUMBERS.get(text, text)


def interpret(raw: str) -> LanguageTurn:
    text = " ".join(raw.casefold().replace("’", "'").split()).translate(
        str.maketrans("？！。؟", "?!.?")
    )
    # Common script spellings produced by hi-IN recognition. Unknown words remain intact.
    text = text.translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    for source, target in {
        "मुझे": "mujhe",
        "चाहिए": "chahiye",
        "दिखाओ": "dikhao",
        "अंदर": "andar",
        "के": "ke",
        "नहीं": "nahi",
        "मत": "mat",
        "करो": "karo",
        "कर": "kar",
        "दो": "do",
        "और": "aur",
        "हाँ": "haan",
        "ऑर्डर": "order",
        "अभी": "abhi",
        "मिनट": "minute",
        "रुपये": "rupaye",
        "जैन": "jain",
        "खाना": "khana",
        "मूंगफली": "moongfali",
        "मेरा": "mera",
        "कार्ट": "cart",
        "प्लेट": "plate",
        "बिरयानी": "biryani",
        "शाकाहारी": "veg",
        "डोसा": "dosa",
        "पनीर": "paneer",
        "बिना": "bina",
        "में": "mein",
        "लिए": "liye",
        "दूध": "doodh",
        "डेयरी": "dairy",
        "नट्स": "nuts",
        "अंडा": "anda",
        "सोया": "soy",
        "ग्लूटेन": "gluten",
        "चिकन": "chicken",
    }.items():
        text = re.sub(rf"(?<![\w\u0900-\u097f]){source}(?![\w\u0900-\u097f])", target, text)
    if not HINDI.search(text):
        return LanguageTurn(raw)
    command = text.rstrip(".!?").replace(",", " ")
    command = " ".join(command.split())
    if re.fullmatch(r"(?:haan|han) order kar do", command):
        return LanguageTurn("Yes, place the order" + ("?" if is_question(raw) else ""), True)
    if re.fullmatch(r"(?:haan|han)", command):
        return LanguageTurn("haan" + ("?" if is_question(raw) else ""), True)
    if re.fullmatch(
        rf"(?:(?:abhi )?(?:order )?mat (?:karo|karna)|(?:order )?{NO} (?:karna|chahiye))", command
    ):
        return LanguageTurn("No", True)
    # Restriction extraction still runs for a message that cannot authorize an action.
    uncertain_action = bool(
        re.search(r"\b(?:agar|lekin|unless|only if|if|but)\b", text)
        or (re.match(r"(?:haan|han)\b", text) and not re.fullmatch(r"(?:haan|han)", command))
        or re.search(r"\b(?:cancel|cancellation)\b.*\bmat\b", text)
    )
    if re.fullmatch(rf"dono(?: {NO} chahiye| avoid karo)?", command):
        return LanguageTurn("both", True)
    for pattern, replacement in EXACT:
        if match := re.fullmatch(pattern, text.rstrip(".!?")):
            return LanguageTurn(match.expand(replacement).strip(), True)
    if match := re.fullmatch(rf"({ORDINAL}) wal[aei] (add kar do|hata do|order kar do)", command):
        verb = {"add kar do": "Add", "hata do": "Remove", "order kar do": "Order"}[match[2]]
        return LanguageTurn(f"{verb} the {ORDINALS[match[1]]} one", True)
    if match := re.fullmatch(rf"({ORDINAL}) wale ki quantity ({NUMBER}) kar do", command):
        return LanguageTurn(f"Make the {ORDINALS[match[1]]} item {number(match[2])}", True)
    if match := re.fullmatch(
        rf"({ORDINAL}) wale ki ({NUMBER}) (?:plates?|portions?) add (?:kar do|karo)", command
    ):
        return LanguageTurn(f"Add {number(match[2])} of the {ORDINALS[match[1]]} one", True)
    if match := re.fullmatch(r"(.+?) ki jagah kuch (kam spicy|sast[ai]) dikha(?:o| do)", command):
        return LanguageTurn("", True, alternative=(match[1], match[2] != "kam spicy"))

    text = re.sub(r"\b(?:bhai|mujhe|muje)\b[ ,]*", "", text)
    text = re.sub(
        r"\b([0-9]+)\s*(?:minutes?|mins?)\s*(?:ke andar|se kam|se zyada " + NO + r")\b",
        r"within \1 minutes",
        text,
    )
    text = re.sub(
        r"(?<!\w)₹?\s*([0-9][0-9,.]*)\s*(?:rupaye |rupees |rs )?"
        r"(?:ke andar|se kam|se zyada " + NO + r")\b",
        r" under ₹\1",
        text,
    )
    text = re.sub(
        r"\bmera budget\s*(?:hai\s*)?₹?([0-9][0-9,.]*)\s*(?:rupaye|rupees)?\s*(?:hai)?",
        r"under ₹\1",
        text,
    )
    text = re.sub(r"\b([0-9][0-9,.]*)\s*(?:rupaye|rupees)\b", r"₹\1", text)
    text = re.sub(
        rf"\b({NUMBER}) (?:log|logon) ke liye\b",
        lambda match: f"for {number(match[1])} people",
        text,
    )

    def exclude(match: re.Match[str]) -> str:
        values = re.split(r"\s*,\s*|\s+(?:aur|and|ya|or)\s+", match[1])
        return "without " + " and ".join(EXCLUSION_WORDS[value] for value in values)

    text = re.sub(
        ALLERGEN_LIST + rf"[\s,]+(?:dono\s+)?(?:{NO}(?: chahiye)?|avoid karna hai|mat dena)\b",
        exclude,
        text,
    )
    text = re.sub(rf"\bbina\s+{ALLERGEN_LIST}\s+ke\b", exclude, text)
    text = re.sub(rf"{ALLERGEN_LIST}\s+ke\s+bina\b", exclude, text)
    text = re.sub(rf"{ALLERGEN_LIST}\s+se\s+allergy\s+{NO}\s+hai\b", "", text)
    text = re.sub(rf"{ALLERGEN_LIST}\s+se\s+allergy\s+hai\b", exclude, text)
    text = re.sub(rf"\b(?:without|exclude|avoid)\s+{ALLERGEN_LIST}", exclude, text)
    text = re.sub(rf"\b(?:spicy|teekha|tikha)\s+{NO}(?:\s+chahiye)?\b", "mild", text)
    ingredients: list[str] = []

    def keep_unverified(match: re.Match[str]) -> str:
        name = next(group for group in match.groups() if group)
        if name in NON_INGREDIENT_NEGATIONS:
            return match[0]
        ingredients.append(name)
        return " "

    text = re.sub(
        rf"\b(?:without|no) ({MEAT}|paneer|onion|garlic)\b|"
        rf"\b([a-z][\w-]*)[\s,]+(?:{NO}|mat dena)\b|"
        r"\bbina ([\w-]+(?: [\w-]+){0,2}) ke\b|\b([\w-]+) ke bina\b",
        keep_unverified,
        text,
    )
    if ingredients:
        return LanguageTurn(text, True, clarify=True, unverified_ingredients=tuple(ingredients))
    if uncertain_action or re.search(rf"\b(?:{NO}|mat)\b", text):
        return LanguageTurn(text, True, clarify=True)

    if match := re.fullmatch(rf"({NUMBER}) plates? (.+?) order kar do", " ".join(text.split())):
        return LanguageTurn(f"Order {match[2]} for {number(match[1])}", True)
    if match := re.fullmatch(
        rf"({NUMBER}) plates? (.+?) (?:dikha(?:o| do)|chahiye|chaiye)",
        " ".join(text.split()).rstrip(".!?"),
    ):
        return LanguageTurn(f"{match[2]} for {number(match[1])}", True, browse=True)
    text = re.sub(r"\bkam spicy\b", "mild", text)
    text = re.sub(r"\bzyada spicy\b", "spicy", text)
    text = re.sub(
        r"\b(?:jaldi kuch|kuch|khana|mil sakta hai|dikha(?:o| do)|suggest karo|chahiye|chaiye)\b",
        " ",
        text,
    )
    return LanguageTurn(" ".join(text.strip(" ,.!?").split()), True, browse=True)


PHRASES = {
    "Here is the current cart.": "Yeh aapka cart hai.",
    "These dishes match your filters. Check the listed allergens and ETA.": (
        "Yeh dishes aapke filters mein fit hoti hain. Listed allergens aur delivery ETA dekhiye."
    ),
    "Should I exclude peanuts, tree nuts, or both?": "Peanuts, tree nuts ya dono exclude karun?",
    "Which dish should I change?": "Kaunsa item change karna hai?",
    "Which order ID should I use?": "Kaunsa order ID use karun?",
    "Which dish would you like?": "Aapko kaunsi dish chahiye?",
    "I added the selected recommendation to your cart.": "Yeh dish aapke cart mein add kar di.",
    "I removed that item from your cart.": "Yeh item aapke cart se hata diya.",
    "I updated the quantity. Review the cart total and delivery estimate.": (
        "Quantity update ho gayi. Cart total aur delivery ETA dekhiye."
    ),
    "Review this exact quote. Say yes or approve it to place the order.": (
        "Is quote ko check karein. Order place karne ke liye approve karein."
    ),
    "The cart exceeds your requested budget.": "Cart total aapke budget se zyada hai.",
    "Your default budget is exceeded. Say “approve budget” to authorize it.": (
        "Total aapke default budget se zyada hai. Budget overage ko alag se approve karein."
    ),
    "Above ₹2,000 needs a second approval. Say “approve high value”.": (
        "₹2,000 se zyada ke order ke liye alag high-value confirmation chahiye."
    ),
    "Please clarify what you’d like me to do.": "Aap kya karwana chahte hain?",
    "For a spoken request, use the visible approval button to place the order.": (
        "Is voice request ke liye, order place karne se pehle visible approval button use karein."
    ),
}


def local_reply(message: str) -> str:
    if match := re.fullmatch(r"The current order status is (\w+)\.", message):
        return f"Aapke order ka status {match[1]} hai."
    if message.startswith("I found no matching "):
        return "Aapke filters ke andar delivery city mein koi matching option nahi mila."
    return PHRASES.get(message, message)
