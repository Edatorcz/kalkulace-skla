"""Barvy pro zvýraznění položek zakázky (karta v aplikaci i řádky v PDF)."""

# klíč: (název, výrazná barva proužku, světlý podklad, tmavý podklad)
ITEM_COLORS: dict[str, tuple[str, str, str, str]] = {
    "yellow": ("Žlutá", "#E0B000", "#FFF4C2", "#3A3418"),
    "orange": ("Oranžová", "#E8862E", "#FFE3C7", "#3D2B19"),
    "red": ("Červená", "#D9534F", "#FAD4D0", "#40221F"),
    "pink": ("Růžová", "#D6609E", "#F8D6E8", "#3B2131"),
    "purple": ("Fialová", "#8E6CC9", "#E5DAF5", "#2E2540"),
    "blue": ("Modrá", "#4A86D9", "#D6E4FA", "#1E2B40"),
    "cyan": ("Tyrkysová", "#2BA6B0", "#D2F0F2", "#1B3538"),
    "green": ("Zelená", "#5BAE4C", "#DCF2D6", "#22351F"),
}
