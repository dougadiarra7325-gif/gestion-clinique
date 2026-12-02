"""Palettes de couleurs prêtes et variantes sombres (v1.0.5).

Une palette = les 6 couleurs du thème (primaire, secondaire, fond,
carte, texte, bordures). L'administrateur choisit une palette dans
Réglages, ou règle chaque couleur à la main : les couleurs s'appliquent
à toute l'application (variables CSS) et sont enregistrées dans les
réglages.

Mode sombre : les couleurs choisies restent belles — les accents sont
éclaircis automatiquement (mélange avec du blanc), les fonds restent
les bleus nuit de la démo. Les variantes sont calculées côté serveur
(pas de color-mix : la fenêtre WebView2 des vieux Windows ne le gère
pas toujours).
"""

# Les 6 clés de couleur du thème (voir app/config.py THEME_DEFAULTS).
CLES_COULEUR = (
    "theme_primary", "theme_secondary", "theme_background",
    "theme_card", "theme_text", "theme_border",
)

PALETTES = [
    {
        "id": "bleu-medical",
        "nom": "Bleu médical",
        "description": "Les couleurs d'origine de l'application.",
        "couleurs": {
            "theme_primary": "#087F8C",
            "theme_secondary": "#0D9488",
            "theme_background": "#F8FAFC",
            "theme_card": "#FFFFFF",
            "theme_text": "#1E293B",
            "theme_border": "#E2E8F0",
        },
    },
    {
        "id": "vert-sante",
        "nom": "Vert santé",
        "description": "Un vert franc et apaisant, joli en clair et en sombre.",
        "couleurs": {
            "theme_primary": "#15803D",
            "theme_secondary": "#16A34A",
            "theme_background": "#F6FBF7",
            "theme_card": "#FFFFFF",
            "theme_text": "#1E293B",
            "theme_border": "#D9E8DC",
        },
    },
    {
        "id": "violet-elegant",
        "nom": "Violet élégant",
        "description": "Violet et rose mélangés, doux et moderne.",
        "couleurs": {
            "theme_primary": "#7C3AED",
            "theme_secondary": "#DB2777",
            "theme_background": "#FAF7FE",
            "theme_card": "#FFFFFF",
            "theme_text": "#1E293B",
            "theme_border": "#E7E0F2",
        },
    },
    {
        "id": "terracotta",
        "nom": "Terracotta",
        "description": "Orange et ocre chaleureux, comme une terre cuite.",
        "couleurs": {
            "theme_primary": "#C2410C",
            "theme_secondary": "#D97706",
            "theme_background": "#FFFBF5",
            "theme_card": "#FFFFFF",
            "theme_text": "#292524",
            "theme_border": "#EADFD2",
        },
    },
]


def melanger(hex_couleur: str, hex_cible: str, part: float) -> str:
    """Mélange deux couleurs hexadécimales (#RRGGBB).

    part = 0 → la première couleur, part = 1 → la couleur cible.
    Toute valeur invalide rend la première couleur telle quelle.
    """
    def _canaux(valeur: str) -> tuple[int, int, int] | None:
        valeur = (valeur or "").strip().lstrip("#")
        if len(valeur) == 3:
            valeur = "".join(c * 2 for c in valeur)
        if len(valeur) != 6:
            return None
        try:
            return (int(valeur[0:2], 16), int(valeur[2:4], 16),
                    int(valeur[4:6], 16))
        except ValueError:
            return None

    base = _canaux(hex_couleur)
    cible = _canaux(hex_cible)
    if base is None or cible is None:
        return hex_couleur
    part = min(1.0, max(0.0, part))
    melange = tuple(
        round(b + (c - b) * part) for b, c in zip(base, cible))
    return "#%02X%02X%02X" % melange


def eclaircir(hex_couleur: str, part: float = 0.30) -> str:
    """Éclaircit une couleur (mélange avec du blanc) pour le mode sombre."""
    return melanger(hex_couleur, "#FFFFFF", part)


def variantes_sombres(theme: dict) -> dict:
    """Variantes sombres d'un thème : accents éclaircis, barre latérale
    assombrie. Les fonds sombres restent ceux de la démo."""
    primaire = theme.get("theme_primary", "#087F8C")
    secondaire = theme.get("theme_secondary", "#0D9488")
    return {
        "dark_primary": eclaircir(primaire),
        "dark_secondary": eclaircir(secondaire),
        "dark_sidebar": melanger(primaire, "#0b1220", 0.55),
    }
