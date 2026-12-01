"""Service Allergies : détection d'un médicament correspondant à une allergie.

Les allergies du patient sont une liste libre (séparées par des virgules).
Un médicament correspond à une allergie quand un mot d'allergie (3 lettres
minimum) apparaît dans le nom du médicament, ou l'inverse.
"""
import re

from app.models import Patient


def allergy_words(patient: Patient) -> list[str]:
    """Mots d'allergie du patient (minuscules, sans doublons)."""
    if not patient.allergies:
        return []
    words = []
    for part in re.split(r"[,;]", patient.allergies):
        for word in re.findall(r"[a-zà-ÿ]+", part.lower()):
            if len(word) >= 3 and word not in words:
                words.append(word)
    return words


def medication_matches_allergy(medication_name: str, words: list[str]) -> str | None:
    """Retourne le mot d'allergie correspondant au médicament, ou None."""
    name = medication_name.lower()
    for word in words:
        if word in name or name in word:
            return word
    return None


def prescription_allergy_warnings(patient: Patient,
                                  medication_names: list[str]) -> list[dict]:
    """Alertes d'allergie pour une liste de médicaments prescrits."""
    words = allergy_words(patient)
    warnings = []
    for name in medication_names:
        match = medication_matches_allergy(name, words)
        if match:
            warnings.append({"medication": name, "allergy": match})
    return warnings
