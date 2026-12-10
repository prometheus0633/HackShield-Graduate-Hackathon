import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


def fold(text):
    return "".join(
        c for c in unicodedata.normalize("NFKD", str(text).lower()) if not unicodedata.combining(c)
    )


def normalize_date(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Date must be a string")
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    # Reject timestamps and ambiguous month/day formats rather than guessing.
    return date.fromisoformat(value).isoformat()


def money(value):
    if isinstance(value, bool):
        raise ValueError("Boolean is not an amount")
    text = re.sub(r"[\s\u00a0\u202f]", "", str(value))
    if not re.fullmatch(r"\d+(?:[.,]\d+)*", text):
        raise ValueError("Invalid monetary amount")
    if "," in text and "." in text:
        decimal_sep = "," if text.rfind(",") > text.rfind(".") else "."
        grouping = "." if decimal_sep == "," else ","
        integer, fraction = text.rsplit(decimal_sep, 1)
        if not re.fullmatch(rf"\d{{1,3}}(?:\{grouping}\d{{3}})+", integer):
            raise ValueError("Invalid monetary grouping")
        text = integer.replace(grouping, "") + "." + fraction
    elif "," in text or "." in text:
        sep = "," if "," in text else "."
        tail = text.rsplit(sep, 1)[1]
        if len(tail) == 3 and re.fullmatch(rf"\d{{1,3}}(?:\{sep}\d{{3}})+", text):
            text = text.replace(sep, "")
        elif text.count(sep) == 1 and len(tail) <= 2:
            text = text.replace(sep, ".")
        else:
            raise ValueError("Ambiguous monetary precision")
    try:
        amount = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("Invalid amount") from exc
    if not amount.is_finite() or amount < 0 or amount > Decimal("1000000000"):
        raise ValueError("Amount outside supported range")
    return amount.quantize(Decimal("0.01"))


def incident_type(value):
    if value is None:
        return "unknown"
    aliases = {
        "choc": "collision",
        "accident": "collision",
        "vol": "theft",
        "bris de glace": "glass",
        "panne mecanique": "mechanical_failure",
    }
    value = fold(value).replace("-", "_")
    return aliases.get(
        value,
        value if value in {"collision", "theft", "glass", "mechanical_failure"} else "unknown",
    )


PART_ALIASES = {
    "front_bumper": ["front bumper", "pare-chocs avant", "pare chocs avant"],
    "rear_bumper": ["rear bumper", "pare-chocs arriere"],
    "hood": ["hood", "bonnet", "capot"],
    "windshield": ["windshield", "pare-brise"],
    "rear_windshield": ["rear windshield", "lunette arriere"],
    "roof": ["roof", "toit"],
    "trunk": ["trunk", "coffre"],
    "wheel": ["wheel", "roue"],
    "mirror": ["mirror", "retroviseur"],
    "left_headlight": ["left headlight", "phare gauche"],
    "right_headlight": ["right headlight", "phare droit"],
}
for end, fr_end in (("front", "avant"), ("rear", "arriere")):
    for side, fr_side in (("left", "gauche"), ("right", "droite")):
        for part, fr_part in (("door", "portiere"), ("fender", "aile")):
            key = f"{end}_{side}_{part}"
            PART_ALIASES[key] = [
                key,
                key.replace("_", " "),
                f"{side} {end} {part}",
                f"{fr_part} {fr_end} {fr_side}",
                f"porte {fr_end} {fr_side}" if part == "door" else key,
            ]


def vehicle_parts(text):
    text = fold(text)
    matches = []
    for part, aliases in PART_ALIASES.items():
        for alias in [part, *aliases]:
            for match in re.finditer(r"(?<!\w)" + re.escape(fold(alias)) + r"(?!\w)", text):
                matches.append((match.start(), match.end(), part))
    accepted = []
    for start, end, part in sorted(matches, key=lambda m: m[0] - m[1]):
        if not any(start < b and end > a for a, b, _ in accepted):
            accepted.append((start, end, part))
    return sorted({part for _, _, part in accepted})
