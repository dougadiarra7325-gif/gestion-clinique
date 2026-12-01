"""Recherche globale : une seule barre qui cherche partout.

Patients (nom, code, téléphone, allergies, antécédents), consultations
(motif, diagnostic, observations, nom du patient, nom du médecin),
ordonnances (numéro), médicaments (nom), factures (numéro, montant),
paiements (montant), rendez-vous (nom du patient, motif), médecins (nom).

Améliorations :
1. Mot du module : « consultation », « patient », « ordonnance »…
   (même partiel : « consul ») affiche les éléments de ce type + un lien
   « Voir tout » vers la liste du module. Un mot de module en tête de
   requête (« consultation paludisme ») limite la recherche à ce module.
3. Recherches récentes : 8 dernières par utilisateur, en base.
4. Tolérance aux accents et aux petites fautes : « Aicha » trouve
   « Aïcha », « paracetamol » trouve « Paracétamol » (normalisation NFD
   + repli flou léger par difflib sur les noms).
5. Recherche par date : « aujourd'hui », « hier », « demain », « 30/11 »,
   « 30/11/2026 », « 2026-11-30 » → consultations, rendez-vous et
   factures de ce jour-là.
6. Filtres sur la page de résultats (paramètre ?type=).
7. Raccourci action : « nouveau patient », « nouvelle consultation »…
   ouvre directement le formulaire de création.
8. Résultats triés par plus récent d'abord dans chaque groupe.
9. Dossier patient : allergies et antécédents (et observations des
   consultations) sont aussi cherchés.
10. Recherche par médecin : son nom montre ses consultations + le médecin.
11. « rupture » / « stock faible » / « en rupture » : médicaments en
    rupture (stock à 0 ou sous le seuil d'alerte).
12. Recherche par montant : un nombre seul (« 10000 ») montre les
    factures et les paiements de ce montant.
15. Recherche multi-mots : chaque mot doit correspondre quelque part
    (intersection des mots, pas une chaîne exacte).

La comparaison se fait en Python sur des candidats récents (plafond 500
par groupe) : SQLite LIKE ne connaît pas les accents, et la clinique
tient sur une seule machine. Les pages de détail gardent leurs propres
contrôles : la recherche n'expose rien qu'on ne puisse déjà voir.
"""
import re
import unicodedata
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from urllib.parse import quote_plus

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import (
    Appointment, Consultation, Invoice, Medication, Patient, Payment,
    Practitioner, Prescription, RecentSearch, User,
)

PAR_GROUPE = 5
TOTAL_MAX = 20
CANDIDATS_MAX = 500
MAX_RECHERCHES_RECENTES = 8

# Titres des groupes -> slug du filtre ?type= (amélioration n°6).
TYPE_TITRES = {
    "patients": "Patients",
    "consultations": "Consultations",
    "ordonnances": "Ordonnances",
    "medicaments": "Médicaments",
    "factures": "Factures",
    "rendez-vous": "Rendez-vous",
    "medecins": "Médecins",
    "paiements": "Paiements",
}
TITRE_TYPES = {titre: slug for slug, titre in TYPE_TITRES.items()}

# Mot du module (normalisé, sans accent) -> titre du groupe (n°1).
MODULES = {
    "patient": "Patients", "patients": "Patients",
    "consultation": "Consultations", "consultations": "Consultations",
    "ordonnance": "Ordonnances", "ordonnances": "Ordonnances",
    "facture": "Factures", "factures": "Factures",
    "medicament": "Médicaments", "medicaments": "Médicaments",
    "pharmacie": "Médicaments",
    "rendez-vous": "Rendez-vous", "rdv": "Rendez-vous",
    "agenda": "Rendez-vous",
    "medecin": "Médecins", "medecins": "Médecins",
    "docteur": "Médecins",
}

# Lien « Voir tout » de chaque groupe : la liste du module quand elle
# existe, sinon la page de résultats filtrée (les ordonnances n'ont pas
# de page liste, elles se créent depuis un patient ou une consultation).
VOIR_TOUT = {
    "Patients": "/patients",
    "Consultations": "/consultations",
    "Médicaments": "/pharmacie",
    "Factures": "/facturation",
    "Rendez-vous": "/agenda",
    "Médecins": "/medecins",
}

# Raccourcis action (n°7) : requête normalisée -> (label, sous-titre, url).
ACTIONS = {
    "nouveau patient": ("Nouveau patient", "Inscrire un nouveau patient",
                        "/patients/nouveau"),
    "nouvelle consultation": ("Nouvelle consultation",
                              "Ouvrir une consultation",
                              "/consultations/nouveau"),
    "nouveau rendez-vous": ("Nouveau rendez-vous",
                            "Planifier un rendez-vous",
                            "/rendez-vous/nouveau"),
    "nouveau rdv": ("Nouveau rendez-vous", "Planifier un rendez-vous",
                    "/rendez-vous/nouveau"),
    "nouvelle ordonnance": ("Nouvelle ordonnance",
                            "Choisissez un patient, puis "
                            "« Générer l'ordonnance »",
                            "/patients"),
    "nouvelle facture": ("Nouvelle facture", "Créer une facture",
                         "/factures/nouvelle"),
}


# ---------------------------------------------------------------------------
# Normalisation et correspondance floue (n°4)
# ---------------------------------------------------------------------------

def _normaliser(texte: str | None) -> str:
    """Minuscules sans accents : « Aïcha » -> « aicha »."""
    if not texte:
        return ""
    decompose = unicodedata.normalize("NFD", str(texte))
    sans_accents = "".join(
        c for c in decompose if unicodedata.category(c) != "Mn")
    return sans_accents.casefold()


def _chiffres(texte: str | None) -> str:
    """Que les chiffres : utile pour les téléphones (« 70 11 22 33 »)."""
    return "".join(c for c in (texte or "") if c.isdigit())


def _correspond(mot: str, cible: str) -> bool:
    """Un mot correspond à un texte : sous-chaîne normalisée, ou petite
    faute de frappe sur un des mots du texte (difflib, mots de 4+ lettres).
    Un mot tout en chiffres correspond aussi aux chiffres du texte
    (téléphone avec ou sans espaces)."""
    if not mot or not cible:
        return False
    if mot in cible:
        return True
    if mot.isdigit() and mot in _chiffres(cible):
        return True
    if len(mot) >= 4:
        for token in cible.split():
            if len(token) >= 4 and SequenceMatcher(
                    None, mot, token).ratio() >= 0.8:
                return True
    return False


def _mots_correspondent(mots: list[str], cibles: list[str]) -> bool:
    """Chaque mot doit correspondre à au moins une des cibles (n°15 :
    intersection des mots, l'ordre n'a pas d'importance)."""
    return all(any(_correspond(m, c) for c in cibles) for m in mots)


def _cibles_norm(*textes: str | None) -> list[str]:
    return [_normaliser(t) for t in textes if t]


# ---------------------------------------------------------------------------
# Détections spéciales (n°1, n°5, n°7, n°11, n°12)
# ---------------------------------------------------------------------------

def _detecter_action(qn: str) -> dict | None:
    """Raccourci action (n°7) : la requête exacte est une création."""
    if qn in ACTIONS:
        label, sub, url = ACTIONS[qn]
        return {"label": label, "sub": sub, "url": url}
    return None


def _analyser_date(qn: str) -> date | None:
    """Recherche par date (n°5)."""
    auj = date.today()
    if qn == "aujourd'hui":
        return auj
    if qn == "hier":
        return auj - timedelta(days=1)
    if qn == "demain":
        return auj + timedelta(days=1)
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?", qn)
    if m:
        jour, mois = int(m.group(1)), int(m.group(2))
        annee = int(m.group(3)) if m.group(3) else auj.year
        try:
            return date(annee, mois, jour)
        except ValueError:
            return None
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", qn)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    return None


def _detecter_rupture(qn: str) -> list[str] | None:
    """Recherche « rupture » / « stock faible » (n°11). Retourne les mots
    restants (filtre sur le nom du médicament) ou [] si rien d'autre."""
    if "rupture de stock" in qn:
        reste = qn.replace("rupture de stock", " ")
    elif "en rupture" in qn:
        reste = qn.replace("en rupture", " ")
    elif "stock faible" in qn:
        reste = qn.replace("stock faible", " ")
    elif "rupture" in qn:
        reste = qn.replace("rupture", " ")
    else:
        return None
    return [m for m in reste.split() if m]


def _analyser_montant(q: str) -> int | None:
    """Recherche par montant (n°12) : un nombre seul, espaces et « FCFA »
    tolérés (« 10000 », « 10 000 », « 10000 FCFA ») — ou le dernier mot
    de la requête (« facture 10000 »)."""
    mots = (q or "").strip().split()
    candidats = [q.strip()]
    if mots:
        candidats.append(mots[-1])
    for candidat in candidats:
        nettoye = (candidat.replace(" ", "").replace("\u00a0", "")
                   .replace(".", ""))
        if nettoye.lower().endswith("fcfa"):
            nettoye = nettoye[:-4]
        if nettoye.isdigit():
            return int(nettoye)
    return None


def _detecter_module(mots: list[str]) -> tuple[str | None, list[str]]:
    """Mot du module en tête de requête (n°1). Retourne (titre du groupe,
    mots restants). Un préfixe unique de 3+ lettres suffit (« consul »).
    « rendez vous » (deux mots) est reconnu aussi."""
    if not mots:
        return None, mots
    candidats = []
    if len(mots) >= 2:
        double = f"{mots[0]}-{mots[1]}"
        if double in MODULES:
            return MODULES[double], mots[2:]
    premier = mots[0]
    if premier in MODULES:
        return MODULES[premier], mots[1:]
    if len(premier) >= 3:
        trouves = {titre for mot, titre in MODULES.items()
                   if mot.startswith(premier)}
        if len(trouves) == 1:
            return next(iter(trouves)), mots[1:]
    return None, mots


# ---------------------------------------------------------------------------
# Recherches récentes (n°3)
# ---------------------------------------------------------------------------

def enregistrer_recherche(db: Session, user_id: int, requete: str) -> None:
    """Enregistre une recherche (page de résultats seulement, jamais les
    frappes ni les requêtes vides). Une requête déjà faite remonte en
    tête ; au-delà de 8, les plus anciennes sont effacées."""
    q = (requete or "").strip()
    if not q or len(q) > 200:
        return
    existante = (
        db.query(RecentSearch)
        .filter(RecentSearch.user_id == user_id,
                RecentSearch.requete == q)
        .first()
    )
    maintenant = datetime.utcnow()
    if existante:
        existante.created_at = maintenant
        existante.updated_at = maintenant
    else:
        db.add(RecentSearch(user_id=user_id, requete=q,
                            created_by=user_id))
    db.commit()
    anciennes = (
        db.query(RecentSearch)
        .filter(RecentSearch.user_id == user_id)
        .order_by(RecentSearch.created_at.desc())
        .offset(MAX_RECHERCHES_RECENTES).all()
    )
    for ancienne in anciennes:
        db.delete(ancienne)
    if anciennes:
        db.commit()


def dernieres_recherches(db: Session, user_id: int,
                         limit: int = MAX_RECHERCHES_RECENTES) -> list[str]:
    """Les dernières recherches de l'utilisateur, plus récente d'abord."""
    lignes = (
        db.query(RecentSearch)
        .filter(RecentSearch.user_id == user_id)
        .order_by(RecentSearch.created_at.desc())
        .limit(limit).all()
    )
    return [ligne.requete for ligne in lignes]


# ---------------------------------------------------------------------------
# Recherche globale
# ---------------------------------------------------------------------------

def _nom_patient(patient: Patient) -> str:
    return f"{patient.first_name} {patient.last_name}"


def _format_fcfa(montant: int) -> str:
    return f"{montant:,} FCFA".replace(",", " ")


def global_search(db: Session, requete: str, par_groupe: int = PAR_GROUPE,
                  total_max: int = TOTAL_MAX,
                  types: set[str] | None = None) -> dict:
    """Cherche partout. Retourne {"groups", "total", "query", "action",
    "jour", "jour_label", "module", "lien_tout"}.

    `types` (n°6) limite aux groupes demandés (titres). Requête vide
    (ou que des espaces) : aucun groupe, aucun résultat.
    """
    q = (requete or "").strip()
    if not q:
        return {"groups": [], "total": 0, "query": "", "action": None,
                "jour": None, "jour_label": "", "module": None,
                "lien_tout": ""}
    qn = _normaliser(q)
    mots = qn.split()
    groupes: list[dict] = []
    restant = total_max
    action = _detecter_action(qn)
    jour = _analyser_date(qn)
    rupture_mots = _detecter_rupture(qn)
    montant = _analyser_montant(q)
    module, mots_module = _detecter_module(mots)

    def ajouter(titre: str, items: list[dict],
                voir_tout_url: str | None = None) -> None:
        """Ajoute un groupe en respectant les limites et le filtre ?type=."""
        nonlocal restant
        if types is not None and titre not in types:
            return
        if not items or restant <= 0:
            return
        items = items[: min(par_groupe, restant)]
        restant -= len(items)
        if voir_tout_url is None:
            voir_tout_url = VOIR_TOUT.get(
                titre,
                f"/recherche?q={quote_plus(q)}"
                f"&type={TITRE_TYPES.get(titre, 'tous')}")
        groupes.append({"title": titre, "items": items,
                        "voir_tout_url": voir_tout_url})

    def _voir_tout_defaut(titre: str) -> str:
        return VOIR_TOUT.get(
            titre,
            f"/recherche?q={quote_plus(q)}"
            f"&type={TITRE_TYPES.get(titre, 'tous')}")

    # -- Patients (nom, prénom, code, téléphone, allergies, antécédents).
    def chercher_patients(mots_cherches: list[str]) -> list[dict]:
        candidats = (
            db.query(Patient)
            .filter(Patient.archived.is_(False))
            .order_by(Patient.created_at.desc())
            .limit(CANDIDATS_MAX).all()
        )
        trouves = []
        for p in candidats:
            cibles = _cibles_norm(p.first_name, p.last_name, p.code, p.phone,
                                  p.allergies, p.medical_history)
            if not mots_cherches or _mots_correspondent(mots_cherches, cibles):
                sub = f"{p.code}" + (f" · {p.phone}" if p.phone else "")
                if mots_cherches:
                    if any(_correspond(m, _normaliser(p.allergies))
                           for m in mots_cherches):
                        sub = ("Allergies : "
                               + (p.allergies or "")[:60])
                    elif any(_correspond(m, _normaliser(p.medical_history))
                             for m in mots_cherches):
                        sub = ("Antécédents : "
                               + (p.medical_history or "")[:60])
                trouves.append({"label": _nom_patient(p), "sub": sub,
                                "url": f"/patients/{p.id}"})
        return trouves

    # -- Consultations (motif, diagnostic, observations, patient, médecin).
    def chercher_consultations(mots_cherches: list[str]) -> list[dict]:
        candidats = (
            db.query(Consultation, Patient, User)
            .join(Patient, Consultation.patient_id == Patient.id)
            .join(Practitioner,
                  Consultation.practitioner_id == Practitioner.id)
            .join(User, Practitioner.user_id == User.id)
            .filter(Consultation.archived.is_(False))
            .order_by(Consultation.created_at.desc())
            .limit(CANDIDATS_MAX).all()
        )
        trouves = []
        for c, patient, medecin in candidats:
            cibles = _cibles_norm(patient.first_name, patient.last_name,
                                  c.motif, c.diagnosis, c.observations,
                                  medecin.full_name)
            if not mots_cherches or _mots_correspondent(mots_cherches, cibles):
                trouves.append({
                    "label": c.motif,
                    "sub": f"{_nom_patient(patient)} · "
                           f"{c.created_at.strftime('%d/%m/%Y')}",
                    "url": f"/consultations/{c.id}"})
        return trouves

    # -- Ordonnances (numéro ORD-…, nom du patient).
    def chercher_ordonnances(mots_cherches: list[str]) -> list[dict]:
        candidats = (
            db.query(Prescription, Patient)
            .join(Patient, Prescription.patient_id == Patient.id)
            .filter(Prescription.archived.is_(False))
            .order_by(Prescription.created_at.desc())
            .limit(CANDIDATS_MAX).all()
        )
        trouves = []
        for o, patient in candidats:
            cibles = _cibles_norm(o.number, patient.first_name,
                                  patient.last_name)
            if not mots_cherches or _mots_correspondent(mots_cherches, cibles):
                trouves.append({
                    "label": f"{o.number or '—'} — {_nom_patient(patient)}",
                    "sub": "Ordonnance médicale · "
                           f"{o.created_at.strftime('%d/%m/%Y')}",
                    "url": f"/ordonnances/{o.id}"})
        return trouves

    # -- Médicaments (nom = DCI). Pas de page de détail : le lien ouvre la
    # pharmacie filtrée sur ce médicament.
    def chercher_medicaments(mots_cherches: list[str],
                             en_rupture_seulement: bool = False) -> list[dict]:
        candidats = (
            db.query(Medication)
            .filter(Medication.archived.is_(False))
            .order_by(Medication.created_at.desc())
            .limit(CANDIDATS_MAX).all()
        )
        trouves = []
        for m in candidats:
            en_rupture = m.quantity == 0
            stock_faible = (not en_rupture
                            and m.quantity < (m.alert_threshold or 0))
            if en_rupture_seulement and not (en_rupture or stock_faible):
                continue
            if mots_cherches and not _mots_correspondent(
                    mots_cherches, _cibles_norm(m.name)):
                continue
            if en_rupture:
                etat = "RUPTURE — 0 en stock"
            elif stock_faible:
                etat = (f"Stock faible : {m.quantity} restant(s) "
                        f"(seuil {m.alert_threshold})")
            else:
                etat = f"{m.quantity} en stock"
            sub = " · ".join(part for part in (
                m.form or "", m.dosage or "", etat) if part)
            trouves.append({"label": m.name, "sub": sub,
                            "url": f"/pharmacie?q={quote_plus(m.name)}"})
        return trouves

    # -- Factures (numéro FAC-…, nom du patient).
    def chercher_factures(mots_cherches: list[str]) -> list[dict]:
        candidats = (
            db.query(Invoice, Patient)
            .join(Patient, Invoice.patient_id == Patient.id)
            .filter(Invoice.archived.is_(False))
            .order_by(Invoice.created_at.desc())
            .limit(CANDIDATS_MAX).all()
        )
        trouves = []
        for f, patient in candidats:
            cibles = _cibles_norm(f.number, patient.first_name,
                                  patient.last_name)
            if not mots_cherches or _mots_correspondent(mots_cherches, cibles):
                trouves.append({
                    "label": f"{f.number} — {_nom_patient(patient)}",
                    "sub": _format_fcfa(f.total) + f" · {f.status}",
                    "url": f"/factures/{f.id}"})
        return trouves

    # -- Rendez-vous (nom du patient, motif).
    def chercher_rendez_vous(mots_cherches: list[str]) -> list[dict]:
        candidats = (
            db.query(Appointment, Patient)
            .join(Patient, Appointment.patient_id == Patient.id)
            .filter(Appointment.archived.is_(False))
            .order_by(Appointment.start_at.desc())
            .limit(CANDIDATS_MAX).all()
        )
        trouves = []
        for r, patient in candidats:
            cibles = _cibles_norm(patient.first_name, patient.last_name,
                                  r.reason)
            if not mots_cherches or _mots_correspondent(mots_cherches, cibles):
                trouves.append({
                    "label": f"{_nom_patient(patient)}"
                             + (f" — {r.reason}" if r.reason else ""),
                    "sub": f"{r.start_at.strftime('%d/%m/%Y %H:%M')} · "
                           f"{r.status}",
                    "url": f"/agenda?jour={r.start_at.date().isoformat()}"})
        return trouves

    # -- Médecins (nom, spécialité) : leurs consultations sont aussi
    # trouvées par leur nom dans le groupe Consultations.
    def chercher_medecins(mots_cherches: list[str]) -> list[dict]:
        candidats = (
            db.query(Practitioner, User)
            .join(User, Practitioner.user_id == User.id)
            .order_by(User.full_name)
            .limit(CANDIDATS_MAX).all()
        )
        trouves = []
        for praticien, user in candidats:
            cibles = _cibles_norm(user.full_name, praticien.speciality)
            if not mots_cherches or _mots_correspondent(mots_cherches, cibles):
                trouves.append({
                    "label": user.full_name,
                    "sub": praticien.speciality or "Médecin",
                    "url": "/medecins"})
        return trouves

    if jour is not None:
        # Recherche par date (n°5) : consultations, rendez-vous et
        # factures de ce jour-là.
        iso = jour.isoformat()
        consultations = (
            db.query(Consultation, Patient)
            .join(Patient, Consultation.patient_id == Patient.id)
            .filter(Consultation.archived.is_(False))
            .filter(func.date(Consultation.created_at) == iso)
            .order_by(Consultation.created_at.desc())
            .limit(par_groupe).all()
        )
        ajouter("Consultations", [
            {"label": c.motif,
             "sub": f"{_nom_patient(p)} · {c.created_at.strftime('%H:%M')}",
             "url": f"/consultations/{c.id}"}
            for c, p in consultations
        ])
        rendez_vous = (
            db.query(Appointment, Patient)
            .join(Patient, Appointment.patient_id == Patient.id)
            .filter(Appointment.archived.is_(False))
            .filter(func.date(Appointment.start_at) == iso)
            .order_by(Appointment.start_at)
            .limit(par_groupe).all()
        )
        ajouter("Rendez-vous", [
            {"label": f"{_nom_patient(p)}"
                      + (f" — {r.reason}" if r.reason else ""),
             "sub": f"{r.start_at.strftime('%H:%M')} · {r.status}",
             "url": f"/agenda?jour={iso}"}
            for r, p in rendez_vous
        ])
        factures = (
            db.query(Invoice, Patient)
            .join(Patient, Invoice.patient_id == Patient.id)
            .filter(Invoice.archived.is_(False))
            .filter(func.date(Invoice.created_at) == iso)
            .order_by(Invoice.created_at.desc())
            .limit(par_groupe).all()
        )
        ajouter("Factures", [
            {"label": f"{f.number} — {_nom_patient(p)}",
             "sub": _format_fcfa(f.total) + f" · {f.status}",
             "url": f"/factures/{f.id}"}
            for f, p in factures
        ])
    elif rupture_mots is not None:
        # Recherche « rupture » / « stock faible » (n°11).
        ajouter("Médicaments",
                chercher_medicaments(rupture_mots, en_rupture_seulement=True))
    elif module is not None:
        # Mot du module (n°1) : seul ce groupe, avec les mots restants
        # comme filtre (ou les plus récents si rien d'autre).
        if module == "Patients":
            ajouter("Patients", chercher_patients(mots_module))
        elif module == "Consultations":
            ajouter("Consultations", chercher_consultations(mots_module))
        elif module == "Ordonnances":
            ajouter("Ordonnances", chercher_ordonnances(mots_module))
        elif module == "Médicaments":
            ajouter("Médicaments", chercher_medicaments(mots_module))
        elif module == "Factures":
            ajouter("Factures", chercher_factures(mots_module))
        elif module == "Rendez-vous":
            ajouter("Rendez-vous", chercher_rendez_vous(mots_module))
        elif module == "Médecins":
            ajouter("Médecins", chercher_medecins(mots_module))
    else:
        # Recherche générale multi-mots (n°15).
        ajouter("Patients", chercher_patients(mots))
        ajouter("Consultations", chercher_consultations(mots))
        ajouter("Ordonnances", chercher_ordonnances(mots))
        ajouter("Médicaments", chercher_medicaments(mots))
        ajouter("Factures", chercher_factures(mots))
        ajouter("Rendez-vous", chercher_rendez_vous(mots))
        ajouter("Médecins", chercher_medecins(mots))

    if montant is not None and (types is None or "Factures" in types):
        # Recherche par montant (n°12) : factures de ce montant.
        factures_montant = (
            db.query(Invoice, Patient)
            .join(Patient, Invoice.patient_id == Patient.id)
            .filter(Invoice.archived.is_(False),
                    Invoice.total == montant)
            .order_by(Invoice.created_at.desc())
            .limit(par_groupe).all()
        )
        # S'il y a déjà un groupe Factures (recherche générale), on y
        # ajoute les factures de ce montant sans doublon.
        existantes = {g["title"]: g for g in groupes}
        if "Factures" in existantes:
            vues = {item["url"] for item in existantes["Factures"]["items"]}
            for f, p in factures_montant:
                if f"/factures/{f.id}" not in vues and restant > 0:
                    existantes["Factures"]["items"].append({
                        "label": f"{f.number} — {_nom_patient(p)}",
                        "sub": _format_fcfa(f.total) + f" · {f.status}",
                        "url": f"/factures/{f.id}"})
                    restant -= 1
        else:
            ajouter("Factures", [
                {"label": f"{f.number} — {_nom_patient(p)}",
                 "sub": _format_fcfa(f.total) + f" · {f.status}",
                 "url": f"/factures/{f.id}"}
                for f, p in factures_montant
            ])

    if montant is not None:
        # Paiements de ce montant (n°12).
        paiements = (
            db.query(Payment, Invoice, Patient)
            .join(Invoice, Payment.invoice_id == Invoice.id)
            .join(Patient, Invoice.patient_id == Patient.id)
            .filter(Payment.amount == montant)
            .order_by(Payment.created_at.desc())
            .limit(par_groupe).all()
        )
        ajouter("Paiements", [
            {"label": f"Paiement de {_format_fcfa(pay.amount)}",
             "sub": f"{fact.number} — {_nom_patient(pat)} · {pay.method}",
             "url": f"/factures/{fact.id}"}
            for pay, fact, pat in paiements
        ])

    total = sum(len(g["items"]) for g in groupes)
    if len(groupes) == 1:
        lien_tout = groupes[0]["voir_tout_url"]
    else:
        lien_tout = f"/recherche?q={quote_plus(q)}"
    return {"groups": groupes, "total": total, "query": q,
            "action": action,
            "jour": jour.isoformat() if jour else None,
            "jour_label": jour.strftime("%d/%m/%Y") if jour else "",
            "module": module, "lien_tout": lien_tout}
