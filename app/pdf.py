"""Export PDF local (reportlab) : ordonnances et factures.

L'en-tête commun affiche le logo de la clinique quand il est configuré
(Réglages > logo, fichier dans data/), sinon le nom en texte.
L'ordonnance suit la structure modèle Mali (tête / tronc / membres)
et s'imprime au format A5 (148 x 210 mm).
"""
import re
from io import BytesIO
from pathlib import Path

from reportlab.lib.pagesizes import A4, A5
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas

from app import config
from app.models import Invoice, Prescription, SEX_LABELS

MONTH_NAMES = ["", "janvier", "février", "mars", "avril", "mai", "juin",
               "juillet", "août", "septembre", "octobre", "novembre", "décembre"]

# Villes du Mali (pour déduire la ville de l'adresse quand elle n'est pas
# configurée) et abréviations à ne jamais écrire sur une ordonnance
# (« bko » s'écrit « Bamako » en entier).
VILLES_MALI = (
    "Bamako", "Ségou", "Sikasso", "Kati", "Kayes", "Mopti", "Gao",
    "Tombouctou", "Koutiala", "San", "Bougouni", "Koulikoro",
    "Nioro du Sahel", "Kita", "Kolondiéba", "Banamba", "Dioïla",
)
ABREVIATIONS_VILLE = {"bko": "Bamako"}


def _sans_accents(texte: str) -> str:
    """Minuscules sans accents (comparaison de noms de villes)."""
    import unicodedata

    decompose = unicodedata.normalize("NFD", str(texte or ""))
    return "".join(
        c for c in decompose if unicodedata.category(c) != "Mn").casefold()


def _normaliser_ville(ville: str | None, adresse: str = "") -> str:
    """Ville en entier, jamais une abréviation (« bko » -> « Bamako »).

    Sans ville configurée, elle est déduite de l'adresse (nom de ville
    malienne présent dans l'adresse) ; sinon « Bamako » par défaut.
    """
    if ville and ville.strip():
        abregee = ABREVIATIONS_VILLE.get(_sans_accents(ville.strip()))
        if abregee:
            return abregee
        return ville.strip()
    adresse_norm = _sans_accents(adresse)
    for nom in VILLES_MALI:
        if re.search(r"\b" + re.escape(_sans_accents(nom)) + r"\b",
                     adresse_norm):
            return nom
    return "Bamako"


def format_date_fr_long(d) -> str:
    """Date en toutes lettres : « 1 décembre 2026 »."""
    if d is None:
        return ""
    return f"{d.day} {MONTH_NAMES[d.month]} {d.year}"


def doctor_display_name(nom: str | None) -> str | None:
    """Nom du docteur à imprimer sous la zone vide : « Dr <nom> ».

    Le préfixe « Dr » n'est ajouté que s'il n'y est pas déjà.
    """
    if not nom or not str(nom).strip():
        return None
    nom = str(nom).strip()
    bas = _sans_accents(nom)
    if bas.startswith("docteur "):
        return "Dr " + nom[len("docteur "):]
    if bas.startswith("dr ") or bas.startswith("dr."):
        return nom
    return f"Dr {nom}"


LOGO_SETTING_KEY = "clinic_logo"
LOGO_MAX_BYTES = 2 * 1024 * 1024
LOGO_EXTENSIONS = {".png", ".jpg", ".jpeg"}


def _clinic_info(db_session=None) -> dict:
    """Nom, téléphone, adresse, ville et logo de la clinique (paramètres)."""
    info = {"name": "Clinique", "phone": "", "address": "", "city": "Bamako",
            "logo_path": None}
    if db_session is None:
        return info
    from app.models import Setting

    ville_param = None
    for setting in db_session.query(Setting).all():
        if setting.key == "clinic_name" and setting.value:
            info["name"] = setting.value
        elif setting.key == "clinic_phone" and setting.value:
            info["phone"] = setting.value
        elif setting.key == "clinic_address" and setting.value:
            info["address"] = setting.value
        elif setting.key == "clinic_city" and setting.value:
            ville_param = setting.value
        elif setting.key == LOGO_SETTING_KEY and setting.value:
            info["logo_path"] = clinic_logo_path(setting.value)
    info["city"] = _normaliser_ville(ville_param, info["address"])
    return info


def clinic_logo_path(filename: str | None) -> Path | None:
    """Chemin du logo dans data/ (None si absent ou invalide).

    Seul un simple nom de fichier est accepté (pas de chemin, pas de « .. »).
    """
    if not filename:
        return None
    name = Path(str(filename)).name
    if not name or name != str(filename) or Path(name).suffix.lower() not in LOGO_EXTENSIONS:
        return None
    path = config.DATA_DIR / name
    return path if path.is_file() else None


def logo_image_size(path: Path) -> tuple[float, float] | None:
    """Dimensions (largeur, hauteur) d'un fichier image, ou None si illisible."""
    try:
        from PIL import Image

        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            return float(image.width), float(image.height)
    except (OSError, ValueError):
        return None


def _header(c: canvas.Canvas, clinic_name: str, title: str,
            clinic_phone: str = "", clinic_address: str = "",
            logo_path: Path | None = None, page_h: float = A4[1],
            extra_lines: list[str] | None = None) -> float:
    """En-tête commun des documents (logo ou nom, téléphone, adresse).

    Avec un logo : il est dessiné en haut à gauche (22 mm de large, 18 mm
    de haut maximum) et le texte est décalé à droite. Sans logo, le nom de
    la clinique est affiché en texte comme avant. Retourne l'ordonnée sous
    le trait de séparation (début du contenu).
    """
    text_x = 20 * mm
    logo_h = 0.0
    if logo_path is not None:
        size = logo_image_size(logo_path)
        if size is not None:
            width, height = size
            logo_w = 22 * mm
            logo_h = logo_w * height / width
            if logo_h > 18 * mm:
                logo_h = 18 * mm
                logo_w = logo_h * width / height
            c.drawImage(
                ImageReader(str(logo_path)), 15 * mm,
                page_h - 12 * mm - logo_h, width=logo_w, height=logo_h,
                mask="auto", preserveAspectRatio=True,
            )
            text_x = 42 * mm
    c.setFont("Helvetica-Bold", 16)
    c.drawString(text_x, page_h - 15 * mm, clinic_name)
    c.setFont("Helvetica", 10)
    contact = " · ".join(part for part in (clinic_phone, clinic_address) if part)
    if contact:
        c.drawString(text_x, page_h - 21 * mm, contact)
    shift = 0.0
    if extra_lines:
        c.setFont("Helvetica", 9)
        y_extra = page_h - 26 * mm
        for line in extra_lines:
            c.drawString(text_x, y_extra, line)
            y_extra -= 5 * mm
        shift = 5 * mm
    c.setFont("Helvetica", 11)
    c.drawString(text_x, page_h - 28 * mm - shift, title)
    c.line(20 * mm, page_h - 32 * mm - shift, 190 * mm if page_h > 250 * mm else 136 * mm,
           page_h - 32 * mm - shift)
    return page_h - 40 * mm - shift


def _age_years(patient) -> int | None:
    """Âge du patient en années (None si la date de naissance est inconnue)."""
    from datetime import date

    if not patient.birth_date:
        return None
    today = date.today()
    age = today.year - patient.birth_date.year
    if (today.month, today.day) < (patient.birth_date.month, patient.birth_date.day):
        age -= 1
    return age


def _last_known_weight(db_session, patient) -> float | None:
    """Dernier poids connu du patient (constantes des consultations)."""
    from app.models import Consultation

    if db_session is None:
        return None
    latest = (
        db_session.query(Consultation)
        .filter(Consultation.patient_id == patient.id,
                Consultation.archived.is_(False),
                Consultation.weight.is_not(None))
        .order_by(Consultation.created_at.desc())
        .first()
    )
    return latest.weight if latest else None


def _posology_text(line) -> str:
    """Posologie détaillée d'une ligne : dose, horaire, durée, repas."""
    parts: list[str] = []
    if line.posology:
        parts.append(str(line.posology))
    if line.schedule:
        parts.append(str(line.schedule))
    if line.duration:
        parts.append(f"pendant {line.duration}")
    if line.meal_timing == "avant_repas":
        parts.append("avant le repas")
    elif line.meal_timing == "apres_repas":
        parts.append("après le repas")
    return ", ".join(parts)


def prescription_pdf(prescription: Prescription, clinic_name: str,
                     clinic_phone: str = "", clinic_address: str = "",
                     practitioner_name: str | None = None,
                     order_number: str | None = None,
                     speciality: str | None = None,
                     clinic_city: str = "Bamako",
                     db_session=None) -> bytes:
    """Génère le PDF d'une ordonnance au format A5, comme le modèle manuscrit.

    En-tête en texte seulement, SANS logo : le nom de la clinique et ses
    coordonnées sont imprimés en texte, à gauche ; à droite la ville en
    entier + la date en toutes lettres (« Bamako, le 1 décembre 2026 »)
    et le patient. Le logo reste sur les autres documents (facture,
    certificats, dossier patient), pas sur l'ordonnance.
    Sous l'en-tête : ligne « SERVICES : » + spécialité du praticien.
    Titre « ORDONNANCE » centré, en gras et souligné, numéro petit dessous.
    Puis des LIGNES VIDES réglées : le docteur écrit les médicaments à la
    main au stylo. Les anciennes ordonnances qui ont des lignes saisies
    les affichent (DCI, dosage, forme, boîtes, posologie) avec le trait
    d'arrêt, comme avant. Ni QR, ni conseils, ni renouvellement, ni
    prochain rendez-vous sur la feuille.
    En bas, une zone blanche vide puis, en bas à droite, le nom du docteur
    (« Dr <nom> ») : il signe à la main au stylo au-dessus de son nom
    imprimé. Aucun mot n'est écrit dans la zone vide.
    """
    buf = BytesIO()
    page_w, page_h = A5
    c = canvas.Canvas(buf, pagesize=A5)
    margin = 12 * mm
    right = page_w - margin
    y_top = page_h - margin
    patient = prescription.patient
    date_long = format_date_fr_long(prescription.created_at.date())
    # --- Tête, à gauche : coordonnées de la clinique, en texte seulement
    # (pas de logo sur l'ordonnance). ---
    text_x = margin
    c.setFont("Helvetica-Bold", 14)
    c.drawString(text_x, y_top - 12, clinic_name)
    c.setFont("Helvetica", 10)
    y_left = y_top - 26
    if clinic_address:
        for morceau in simpleSplit(clinic_address, "Helvetica", 10,
                                   right - text_x):
            c.drawString(text_x, y_left, morceau)
            y_left -= 13
    if clinic_phone:
        c.drawString(text_x, y_left, f"Tél : {clinic_phone}")
        y_left -= 13
    # --- Tête, à droite : ville + date, patient (plus de QR). ---
    y_right = y_top - 12
    c.setFont("Helvetica", 10)
    c.drawRightString(right, y_right, f"{clinic_city}, le {date_long}")
    y_right -= 13
    age = _age_years(patient)
    patient_line = f"Patient : {patient.first_name} {patient.last_name} ({patient.code})"
    if age is not None:
        patient_line += f" — {age} ans"
    weight = _last_known_weight(db_session, patient)
    if weight is not None:
        patient_line += f" — {weight:g} kg"
    for morceau in simpleSplit(patient_line, "Helvetica", 10, right - margin):
        c.drawRightString(right, y_right, morceau)
        y_right -= 13
    y = min(y_left, y_right) - 4 * mm
    # --- Ligne SERVICES : spécialité du praticien, ou ligne pointillée. ---
    c.setFont("Helvetica-Bold", 10)
    c.drawString(margin, y, "SERVICES : ")
    services_x = margin + c.stringWidth("SERVICES : ", "Helvetica-Bold", 10)
    c.setFont("Helvetica", 10)
    if speciality:
        c.drawString(services_x, y, speciality)
    else:
        c.drawString(services_x, y, "." * 40)
    y -= 10 * mm
    # --- Titre centré, en gras et souligné ; numéro petit dessous. ---
    c.setFont("Helvetica-Bold", 16)
    titre = "ORDONNANCE"
    c.drawCentredString(page_w / 2, y, titre)
    largeur_titre = c.stringWidth(titre, "Helvetica-Bold", 16)
    c.line(page_w / 2 - largeur_titre / 2, y - 2,
           page_w / 2 + largeur_titre / 2, y - 2)
    y -= 7 * mm
    c.setFont("Helvetica", 10)
    c.drawCentredString(page_w / 2, y, f"N° {prescription.number or '—'}")
    y -= 8 * mm
    # Feuille à écrire à la main : lignes vides réglées. Les anciennes
    # ordonnances qui ont des lignes saisies les affichent, comme avant.
    if prescription.lines:
        for i, line in enumerate(prescription.lines, start=1):
            c.setFont("Helvetica-Bold", 11)
            title = f"{i}. {line.label}"
            if line.dosage:
                title += f" — {line.dosage}"
            for text in simpleSplit(title, "Helvetica-Bold", 11, right - margin):
                c.drawString(margin, y, text)
                y -= 6 * mm
            c.setFont("Helvetica", 10)
            details: list[str] = []
            if line.form:
                details.append(f"Forme : {line.form}")
            if line.quantity_boxes:
                details.append(
                    f"Quantité : {line.quantity_boxes} boîte(s)")
            if details:
                c.drawString(margin + 4 * mm, y, " — ".join(details))
                y -= 5 * mm
            posology = _posology_text(line)
            if posology:
                c.drawString(margin + 4 * mm, y, f"Posologie : {posology}")
                y -= 5 * mm
            if line.instructions:
                for text in simpleSplit(line.instructions, "Helvetica", 10,
                                        right - margin - 4 * mm):
                    c.drawString(margin + 4 * mm, y, text)
                    y -= 5 * mm
            y -= 3 * mm
            if y < 55 * mm:
                c.showPage()
                y = page_h - 15 * mm
        # Trait d'arrêt sous les lignes saisies.
        c.setLineWidth(1)
        c.line(margin, y, margin + 30 * mm, y)
        y -= 8 * mm
    else:
        c.setLineWidth(0.5)
        for _ in range(8):
            y -= 9 * mm
            if y < 55 * mm:
                c.showPage()
                y = page_h - 15 * mm
            c.line(margin, y, right, y)
        y -= 4 * mm
    # Zone blanche vide en bas, puis le nom du docteur en bas à droite :
    # il signe à la main au stylo au-dessus de son nom imprimé.
    nom_docteur = doctor_display_name(practitioner_name)
    if nom_docteur:
        y_nom = y - 22 * mm
        if y_nom < 32 * mm:
            c.showPage()
            y_nom = page_h - 40 * mm
        c.setFont("Helvetica-Bold", 11)
        c.drawRightString(right, y_nom, nom_docteur)
        if order_number:
            c.setFont("Helvetica", 9)
            c.drawRightString(right, y_nom - 12, f"N° d'ordre : {order_number}")
    c.showPage()
    c.save()
    return buf.getvalue()


def invoice_pdf(invoice: Invoice, clinic_name: str,
                clinic_phone: str = "", clinic_address: str = "",
                logo_path: Path | None = None) -> bytes:
    """Génère le PDF d'une facture (en-tête clinique + part assurance)."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _header(c, clinic_name, f"Facture {invoice.number}", clinic_phone, clinic_address,
            logo_path=logo_path)
    patient = invoice.patient
    c.setFont("Helvetica", 11)
    c.drawString(20 * mm, 255 * mm, f"Patient : {patient.first_name} {patient.last_name} ({patient.code})")
    c.drawString(20 * mm, 248 * mm, f"Date : {invoice.created_at.strftime('%d/%m/%Y')}")
    c.drawString(20 * mm, 241 * mm, f"Statut : {invoice.status}")
    y = 225 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(20 * mm, y, "Désignation")
    c.drawString(120 * mm, y, "Quantité")
    c.drawString(150 * mm, y, "Montant")
    y -= 7 * mm
    c.setFont("Helvetica", 11)
    for line in invoice.lines:
        c.drawString(20 * mm, y, line.description)
        c.drawString(120 * mm, y, str(line.quantity))
        c.drawString(150 * mm, y, f"{line.amount:,} FCFA".replace(",", " "))
        y -= 7 * mm
    y -= 5 * mm
    c.setFont("Helvetica-Bold", 12)
    c.drawString(20 * mm, y, f"Total : {invoice.total:,} FCFA".replace(",", " "))
    y -= 8 * mm
    if invoice.insurance_amount:
        c.setFont("Helvetica", 11)
        c.drawString(
            20 * mm, y,
            f"Prise en charge ({invoice.insurance_name or 'assurance'}) : "
            f"{invoice.insurance_amount:,} FCFA".replace(",", " "),
        )
        y -= 7 * mm
        c.setFont("Helvetica-Bold", 12)
        c.drawString(
            20 * mm, y,
            f"Reste à payer : "
            f"{max(invoice.total - invoice.insurance_amount, 0):,} FCFA".replace(",", " "),
        )
        y -= 10 * mm
    else:
        y -= 2 * mm
    c.setFont("Helvetica", 11)
    for payment in invoice.payments:
        c.drawString(
            20 * mm, y,
            f"Payé {payment.amount:,} FCFA ({payment.method}) le "
            f"{payment.created_at.strftime('%d/%m/%Y')}".replace(",", " "),
        )
        y -= 7 * mm
    c.showPage()
    c.save()
    return buf.getvalue()


def monthly_report_pdf(data: dict, clinic_name: str,
                       clinic_phone: str = "", clinic_address: str = "",
                       logo_path: Path | None = None) -> bytes:
    """Génère le PDF du rapport mensuel (CA, consultations, impayés)."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _header(
        c, clinic_name,
        f"Rapport mensuel — {data['month']:02d}/{data['year']}",
        clinic_phone, clinic_address, logo_path=logo_path,
    )
    y = 250 * mm
    c.setFont("Helvetica-Bold", 12)
    c.drawString(20 * mm, y, "Synthèse du mois")
    y -= 10 * mm
    c.setFont("Helvetica", 11)
    for label, value in (
        ("Chiffre d'affaires", f"{data['revenue']:,} FCFA".replace(",", " ")),
        ("Paiements encaissés", str(data["payments"])),
        ("Consultations", str(data["consultations"])),
        ("Factures impayées", f"{data['unpaid_total']:,} FCFA".replace(",", " ")),
    ):
        c.drawString(20 * mm, y, f"{label} : {value}")
        y -= 8 * mm
    y -= 4 * mm
    c.setFont("Helvetica-Bold", 12)
    c.drawString(20 * mm, y, "Consultations par praticien")
    y -= 8 * mm
    c.setFont("Helvetica", 11)
    for row in data.get("by_practitioner", []):
        c.drawString(20 * mm, y, f"- {row['speciality']} : {row['total']} consultation(s)")
        y -= 7 * mm
    y -= 4 * mm
    c.setFont("Helvetica-Bold", 12)
    c.drawString(20 * mm, y, "Factures impayées")
    y -= 8 * mm
    c.setFont("Helvetica", 11)
    for inv in data.get("unpaid", []):
        c.drawString(
            20 * mm, y,
            f"- {inv['number']} — {inv['patient']} : {inv['total']:,} FCFA "
            f"({inv['status']})".replace(",", " "),
        )
        y -= 7 * mm
    c.showPage()
    c.save()
    return buf.getvalue()


def ticket_pdf(payment, invoice: Invoice, clinic_name: str,
               clinic_phone: str = "", clinic_address: str = "",
               logo_path: Path | None = None) -> bytes:
    """Génère le ticket de caisse d'un paiement (reçu numéroté)."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _header(
        c, clinic_name, f"Ticket de caisse — TC-{payment.id:06d}",
        clinic_phone, clinic_address, logo_path=logo_path,
    )
    patient = invoice.patient
    c.setFont("Helvetica", 11)
    y = 250 * mm
    for line in (
        f"Patient : {patient.first_name} {patient.last_name} ({patient.code})",
        f"Facture : {invoice.number} — total {invoice.total:,} FCFA".replace(",", " "),
        f"Payé : {payment.amount:,} FCFA ({payment.method})".replace(",", " "),
        f"Date : {payment.created_at.strftime('%d/%m/%Y %H:%M')}",
    ):
        c.drawString(20 * mm, y, line)
        y -= 8 * mm
    if payment.reference:
        c.drawString(20 * mm, y, f"Référence : {payment.reference}")
        y -= 8 * mm
    y -= 6 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(20 * mm, y, "Merci de votre confiance.")
    c.showPage()
    c.save()
    return buf.getvalue()


def ticket_80mm_pdf(payment, invoice: Invoice, clinic_name: str,
                    clinic_phone: str = "", clinic_address: str = "") -> bytes:
    """Ticket de caisse au format imprimante thermique 80 mm.

    Même contenu que le ticket A4, en format étroit : clinique, date,
    actes (lignes de la facture), total, payé, reste à payer. La hauteur
    de la page s'adapte au nombre de lignes (pas de logo : les tickets
    thermiques sont en texte seul).
    """
    largeur = 80 * mm
    marge = 4 * mm
    utile = largeur - 2 * marge
    # (texte, police, taille, alignement) — la hauteur est calculée après.
    lignes: list[tuple[str, str, int, str]] = []

    def ajouter(texte: str, police: str = "Helvetica", taille: int = 9,
                align: str = "left") -> None:
        lignes.append((texte, police, taille, align))

    def separer() -> None:
        ajouter("-" * 42, "Helvetica", 8, "center")

    ajouter(clinic_name, "Helvetica-Bold", 11, "center")
    if clinic_phone:
        ajouter(f"Tél : {clinic_phone}", "Helvetica", 8, "center")
    if clinic_address:
        for morceau in simpleSplit(clinic_address, "Helvetica", 8, utile):
            ajouter(morceau, "Helvetica", 8, "center")
    separer()
    ajouter("TICKET DE CAISSE", "Helvetica-Bold", 10, "center")
    ajouter(f"TC-{payment.id:06d}", "Helvetica-Bold", 10, "center")
    ajouter(f"Date : {payment.created_at.strftime('%d/%m/%Y %H:%M')}")
    patient = invoice.patient
    for morceau in simpleSplit(
            f"Patient : {patient.first_name} {patient.last_name} "
            f"({patient.code})", "Helvetica", 9, utile):
        ajouter(morceau)
    ajouter(f"Facture : {invoice.number}")
    if payment.reference:
        ajouter(f"Référence : {payment.reference}")
    separer()
    for line in invoice.lines:
        for morceau in simpleSplit(line.description, "Helvetica", 9, utile):
            ajouter(morceau)
        ajouter(
            f"{line.quantity} x {line.unit_price:,} = "
            f"{line.amount:,} FCFA".replace(",", " "),
            "Helvetica", 9, "right",
        )
    separer()
    total_paye = sum(p.amount for p in invoice.payments)
    reste = max(0, invoice.total - total_paye)
    ajouter(f"Total : {invoice.total:,} FCFA".replace(",", " "),
            "Helvetica-Bold", 10)
    ajouter(f"Payé (ce ticket) : {payment.amount:,} FCFA".replace(",", " "))
    ajouter(f"Total payé : {total_paye:,} FCFA".replace(",", " "))
    ajouter(f"Reste à payer : {reste:,} FCFA".replace(",", " "),
            "Helvetica-Bold", 10)
    ajouter(f"Mode : {payment.method}")
    separer()
    ajouter("Merci de votre confiance.", "Helvetica", 9, "center")

    hauteur_ligne = 4.5 * mm
    hauteur = 8 * mm + len(lignes) * hauteur_ligne + 6 * mm
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(largeur, hauteur))
    y = hauteur - 6 * mm
    for texte, police, taille, align in lignes:
        c.setFont(police, taille)
        if align == "center":
            c.drawCentredString(largeur / 2, y, texte)
        elif align == "right":
            c.drawRightString(largeur - marge, y, texte)
        else:
            c.drawString(marge, y, texte)
        y -= hauteur_ligne
    c.showPage()
    c.save()
    return buf.getvalue()


CERTIFICATE_TITLES = {
    "aptitude": "Certificat d'aptitude",
    "arret_travail": "Arrêt de travail",
    "medical": "Certificat médical",
}


def certificate_pdf(certificate, clinic_name: str,
                    clinic_phone: str = "", clinic_address: str = "",
                    practitioner_name: str | None = None,
                    order_number: str | None = None,
                    logo_path: Path | None = None) -> bytes:
    """Génère le PDF d'un certificat médical (en-tête clinique + signature)."""
    from datetime import date, timedelta

    from app.models import CERTIFICATE_LABELS

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    title = CERTIFICATE_LABELS.get(certificate.cert_type, "Certificat médical")
    _header(c, clinic_name, title, clinic_phone, clinic_address,
            logo_path=logo_path)
    patient = certificate.patient
    c.setFont("Helvetica", 11)
    y = 250 * mm
    c.drawString(20 * mm, y, f"Patient : {patient.first_name} {patient.last_name} ({patient.code})")
    y -= 8 * mm
    c.drawString(20 * mm, y, f"Date : {certificate.created_at.strftime('%d/%m/%Y')}")
    y -= 14 * mm
    c.setFont("Helvetica", 11)
    if certificate.cert_type == "aptitude":
        lines = [
            "Je soussigné(e), certifie avoir examiné le patient ci-dessus",
            "et l'avoir trouvé(e) apte à la pratique des activités",
            "pour lesquelles ce certificat est demandé.",
        ]
    elif certificate.cert_type == "arret_travail":
        start = certificate.created_at.date()
        end = start + timedelta(days=(certificate.days or 1) - 1)
        lines = [
            "Je soussigné(e), certifie que l'état de santé du patient",
            "ci-dessus nécessite un arrêt de travail de "
            f"{certificate.days} jour(s),",
            f"du {start.strftime('%d/%m/%Y')} au {end.strftime('%d/%m/%Y')} inclus.",
        ]
    else:
        lines = [
            "Je soussigné(e), certifie avoir examiné le patient ci-dessus",
            "ce jour, dans le cadre de la consultation.",
        ]
    for line in lines:
        c.drawString(20 * mm, y, line)
        y -= 8 * mm
    if certificate.content:
        y -= 6 * mm
        c.drawString(20 * mm, y, f"Précisions : {certificate.content}")
        y -= 8 * mm
    y -= 10 * mm
    c.drawString(20 * mm, y, "Fait pour servir et valoir ce que de droit.")
    c.setFont("Helvetica", 10)
    c.drawString(20 * mm, 45 * mm, "Signature et tampon du médecin :")
    if practitioner_name:
        c.setFont("Helvetica-Bold", 11)
        c.drawString(20 * mm, 38 * mm, practitioner_name)
        if order_number:
            c.setFont("Helvetica", 10)
            c.drawString(20 * mm, 33 * mm, f"N° d'ordre : {order_number}")
    c.showPage()
    c.save()
    return buf.getvalue()


def _pdf_text_lines(c, text: str, x: float, y: float, max_width: float,
                    font: str = "Helvetica", size: int = 11) -> float:
    """Écrit un texte en le coupant sur plusieurs lignes si nécessaire."""
    from reportlab.lib.utils import simpleSplit

    c.setFont(font, size)
    for line in simpleSplit(str(text or ""), font, size, max_width):
        c.drawString(x, y, line)
        y -= 6 * mm
        if y < 25 * mm:
            c.showPage()
            y = 270 * mm
            c.setFont(font, size)
    return y


def patient_dossier_pdf(patient, clinic_name: str,
                        clinic_phone: str = "", clinic_address: str = "",
                        logo_path: Path | None = None) -> bytes:
    """Génère le dossier complet d'un patient en un seul PDF."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _header(c, clinic_name, f"Dossier patient — {patient.first_name} {patient.last_name}",
            clinic_phone, clinic_address, logo_path=logo_path)
    y = 250 * mm
    c.setFont("Helvetica", 11)
    info = [
        f"Code : {patient.code}",
        f"Sexe : {SEX_LABELS.get(patient.sex, patient.sex)}",
        f"Date de naissance : {patient.birth_date.strftime('%d/%m/%Y') if patient.birth_date else '—'}",
        f"Téléphone : {patient.phone or '—'}",
        f"Adresse : {patient.address or '—'}",
        f"Groupe sanguin : {patient.blood_group or '—'}",
        f"Allergies : {patient.allergies or '—'}",
        f"Antécédents : {patient.medical_history or '—'}",
    ]
    for line in info:
        y = _pdf_text_lines(c, line, 20 * mm, y, 170 * mm)
    y -= 4 * mm

    def section(title: str, rows: list[str]) -> None:
        """Ajoute une section au dossier (titre + lignes)."""
        nonlocal y
        if y < 45 * mm:
            c.showPage()
            y = 270 * mm
        c.setFont("Helvetica-Bold", 12)
        c.drawString(20 * mm, y, title)
        y -= 8 * mm
        if not rows:
            y = _pdf_text_lines(c, "Aucun élément.", 20 * mm, y, 170 * mm)
        for row in rows:
            y = _pdf_text_lines(c, f"- {row}", 20 * mm, y, 170 * mm)
        y -= 4 * mm

    consultations = sorted(
        (cons for cons in patient.consultations if not cons.archived),
        key=lambda cons: cons.created_at,
    )
    section("Consultations", [
        f"{cons.created_at.strftime('%d/%m/%Y')} — {cons.motif}"
        + (f" — Diagnostic : {cons.diagnosis}" if cons.diagnosis else "")
        + (f" (poids {cons.weight} kg, tension {cons.bp_systolic}/{cons.bp_diastolic}, "
            f"température {cons.temperature} °C)" if cons.weight or cons.temperature else "")
        for cons in consultations
    ])
    section("Ordonnances", [
        f"{rx.created_at.strftime('%d/%m/%Y')} — " + "; ".join(
            line.label + (f" ({line.posology})" if line.posology else "")
            for line in rx.lines
        )
        for rx in sorted(
            (rx for rx in patient.prescriptions if not rx.archived),
            key=lambda rx: rx.created_at,
        )
    ])
    section("Analyses de laboratoire", [
        f"{req.created_at.strftime('%d/%m/%Y')} — {req.test_name} : {req.status}"
        + (f" — Résultat : {req.result}" if req.result else "")
        for req in sorted(
            (req for req in patient.lab_requests if not req.archived),
            key=lambda req: req.created_at,
        )
    ])
    section("Vaccinations", [
        f"{v.vaccine}" + (f" ({v.dose})" if v.dose else "")
        + (f" — administré le {v.date_given.strftime('%d/%m/%Y')}" if v.date_given else "")
        + (f" — rappel le {v.next_due.strftime('%d/%m/%Y')}" if v.next_due else "")
        for v in sorted(
            (v for v in patient.vaccinations if not v.archived),
            key=lambda v: v.created_at,
        )
    ])
    section("Hospitalisations", [
        f"{adm.admitted_at.strftime('%d/%m/%Y')} — chambre {adm.room}, lit {adm.bed} ({adm.status})"
        + (f" — sortie le {adm.discharged_at.strftime('%d/%m/%Y')}" if adm.discharged_at else "")
        for adm in sorted(
            (adm for adm in patient.admissions if not adm.archived),
            key=lambda adm: adm.admitted_at,
        )
    ])
    c.showPage()
    c.save()
    return buf.getvalue()


def closing_ticket_pdf(closing, methods: dict, clinic_name: str,
                       clinic_phone: str = "", clinic_address: str = "",
                       logo_path: Path | None = None) -> bytes:
    """Génère le ticket de clôture de caisse d'une journée (imprimable)."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _header(c, clinic_name,
            f"Ticket de clôture — {closing.closing_date.strftime('%d/%m/%Y')}",
            clinic_phone, clinic_address, logo_path=logo_path)
    y = 250 * mm
    c.setFont("Helvetica", 11)
    for method, amount in sorted(methods.items()):
        c.drawString(20 * mm, y, f"{method} : {amount:,} FCFA".replace(",", " "))
        y -= 8 * mm
    y -= 4 * mm
    c.setFont("Helvetica-Bold", 13)
    c.drawString(20 * mm, y, f"Total encaissé : {closing.total:,} FCFA".replace(",", " "))
    y -= 8 * mm
    c.setFont("Helvetica", 11)
    c.drawString(20 * mm, y, f"Nombre de paiements : {closing.payments_count}")
    y -= 16 * mm
    c.drawString(20 * mm, y, "Signature du caissier : ______________________")
    y -= 10 * mm
    c.drawString(20 * mm, y, "Signature du gérant : ______________________")
    c.showPage()
    c.save()
    return buf.getvalue()


def health_report_pdf(report: dict, clinic_name: str,
                      clinic_phone: str = "", clinic_address: str = "",
                      logo_path: Path | None = None) -> bytes:
    """Génère le PDF du rapport sanitaire mensuel."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    month_name = MONTH_NAMES[report["month"]] if 1 <= report["month"] <= 12 else ""
    _header(c, clinic_name,
            f"Rapport sanitaire — {month_name} {report['year']}",
            clinic_phone, clinic_address, logo_path=logo_path)
    y = 250 * mm

    def section(title: str, rows: list[str]) -> None:
        """Ajoute une section au rapport."""
        nonlocal y
        if y < 45 * mm:
            c.showPage()
            y = 270 * mm
        c.setFont("Helvetica-Bold", 12)
        c.drawString(20 * mm, y, title)
        y -= 8 * mm
        for row in rows:
            y = _pdf_text_lines(c, row, 20 * mm, y, 170 * mm)
        y -= 4 * mm

    section("Activité du mois", [
        f"Consultations : {report['consultations_count']}",
        f"Nouveaux patients inscrits : {report['new_patients']}",
        f"Hospitalisations : {report['admissions_count']}",
        f"Analyses demandées : {report['lab_count']}",
    ])
    section("Consultations par motif", [
        f"{motif} : {count}" for motif, count in report["motifs"]
    ] or ["Aucune consultation ce mois-ci."])
    section("Diagnostics les plus fréquents", [
        f"{diag} : {count}" for diag, count in report["diagnostics"]
    ] or ["Aucun diagnostic enregistré."])
    section("Analyses par statut", [
        f"{status} : {count}" for status, count in report["lab_by_status"].items()
    ] or ["Aucune analyse ce mois-ci."])
    c.showPage()
    c.save()
    return buf.getvalue()


def consent_pdf(consent, clinic_name: str,
                clinic_phone: str = "", clinic_address: str = "",
                practitioner_name: str | None = None,
                logo_path: Path | None = None) -> bytes:
    """Génère le PDF d'un consentement éclairé signé (en-tête clinique)."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _header(c, clinic_name, "Consentement éclairé", clinic_phone, clinic_address,
            logo_path=logo_path)
    patient = consent.patient
    y = 250 * mm
    c.setFont("Helvetica", 11)
    y = _pdf_text_lines(c, f"Patient : {patient.first_name} {patient.last_name} ({patient.code})", 20 * mm, y, 170 * mm)
    y = _pdf_text_lines(c, f"Acte concerné : {consent.act_type}", 20 * mm, y, 170 * mm)
    if practitioner_name:
        y = _pdf_text_lines(c, f"Praticien : {practitioner_name}", 20 * mm, y, 170 * mm)
    y -= 6 * mm
    y = _pdf_text_lines(c, consent.consent_text, 20 * mm, y, 170 * mm)
    y -= 10 * mm
    y = _pdf_text_lines(c, "Je déclare avoir reçu toutes les explications nécessaires sur l'acte ci-dessus, ses bénéfices et ses risques, et je consens librement à sa réalisation.", 20 * mm, y, 170 * mm)
    y -= 10 * mm
    c.drawString(20 * mm, y, f"Fait le {consent.signed_at.strftime('%d/%m/%Y')}")
    y -= 16 * mm
    c.drawString(20 * mm, y, f"Signature : {consent.signer_name}")
    c.showPage()
    c.save()
    return buf.getvalue()
