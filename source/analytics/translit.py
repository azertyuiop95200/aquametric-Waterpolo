"""P2-328 : repli ASCII qui translittère le cyrillique et le grec au lieu de les effacer.

Avant, ``NFKD + encode('ascii', 'ignore')`` supprimait toute lettre cyrillique ou grecque : un export serbe, russe ou
grec (pays majeurs du water-polo) avait des en-têtes VIDES (« colonnes obligatoires absentes »), des types
« inconnus '' », et deux noms cyrilliques différents (« Петровић », « Јокић ») se normalisaient tous deux en « » —
donc comparés égaux (conflits de noms non détectés). La translittération est déterministe (lettre par lettre, sans
dictionnaire) et suit, pour le serbe, le latin de Gaj replié en ASCII, de sorte que « Шут » donne le même mot que
« Šut » (« sut »).
"""
import unicodedata

_CYRILLIC = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'ђ': 'dj', 'е': 'e', 'ё': 'e', 'ж': 'z', 'з': 'z', 'и': 'i',
    'й': 'j', 'ј': 'j', 'к': 'k', 'л': 'l', 'љ': 'lj', 'м': 'm', 'н': 'n', 'њ': 'nj', 'о': 'o', 'п': 'p', 'р': 'r',
    'с': 's', 'т': 't', 'ћ': 'c', 'у': 'u', 'ф': 'f', 'х': 'h', 'ц': 'c', 'ч': 'c', 'џ': 'dz', 'ш': 's', 'щ': 'sc',
    'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'ju', 'я': 'ja', 'і': 'i', 'ї': 'ji', 'є': 'je', 'ґ': 'g', 'ѓ': 'g',
    'ќ': 'k', 'ѕ': 'dz',
}
_GREEK = {
    'α': 'a', 'β': 'v', 'γ': 'g', 'δ': 'd', 'ε': 'e', 'ζ': 'z', 'η': 'i', 'θ': 'th', 'ι': 'i', 'κ': 'k', 'λ': 'l',
    'μ': 'm', 'ν': 'n', 'ξ': 'x', 'ο': 'o', 'π': 'p', 'ρ': 'r', 'σ': 's', 'ς': 's', 'τ': 't', 'υ': 'y', 'φ': 'f',
    'χ': 'ch', 'ψ': 'ps', 'ω': 'o',
}
# P2-430 : lettres latines SANS décomposition Unicode (NFKD ne les sépare pas de leur signe) : avant, effacées par
# ``encode('ascii', 'ignore')`` — « Słupek » (poteau, polonais) donnait « supek », « Đorđević » « orevic », « Takım »
# « takm », « Weiß » « wei », « Sørensen » « srensen ». « đ » suit le cyrillique « ђ » (« dj ») comme le veut le latin
# de Gaj (« Đorđević » = « Ђорђевић » = « djordjevic »).
_LATIN = {
    'ł': 'l', 'đ': 'dj', 'ı': 'i', 'ø': 'o', 'æ': 'ae', 'œ': 'oe', 'ß': 'ss', 'þ': 'th', 'ð': 'd', 'ħ': 'h',
    'ŀ': 'l', 'ŧ': 't', 'ƒ': 'f', 'ĸ': 'k', 'ŋ': 'ng',
}
_LATIN_TABLE = str.maketrans(_LATIN)
_CYR_TABLE = str.maketrans(_CYRILLIC)
_GREEK_TABLE = str.maketrans(_GREEK)


def fold_ascii(value):
    """Texte -> ASCII minuscule : accents retirés, cyrillique et grec translittérés (jamais effacés)."""
    # Cyrillique translittéré AVANT la décomposition (й -> j, pas « и » + brève -> i).
    text = unicodedata.normalize('NFC', str(value or '')).lower().translate(_CYR_TABLE)
    text = ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))
    # Grec après la décomposition (accents retirés) ; « ου » se lit « ou » (Σουτ -> sout, άουτ -> aout).
    text = text.replace('ου', 'ou').translate(_GREEK_TABLE).translate(_LATIN_TABLE)
    return text.encode('ascii', 'ignore').decode()
