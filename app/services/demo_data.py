"""Données de démo : le jeu de données de la démo web, chargeable à la demande.

La démo web (artifact gestion-de-clinique) contient les données de test
d'Ibrahim : 2 patients, 1 médecin, 1 employé, 1 consultation, 1 ordonnance,
1 paiement de 9 755 FCFA, les horaires du médecin (lun–mar 08:00–17:00) et
les réglages « BRONBAH / Kati / 73255873 ». L'appli locale démarre vide
(règle du produit vendu aux cliniques : chaque clinique cliente démarre
avec le seul compte admin) : ce jeu ne s'installe que quand
l'administrateur clique sur « Charger les données de démo » dans
Réglages.

Les noms approximatifs tapés dans la démo (« ,mc mcms », « hmkhmnf »,
« jjdncjs »…) sont remplacés par des noms propres et présentables, avec
les mêmes structures et les mêmes montants : Aïcha Diallo, Fatoumata
Koné, Dr Mariam Traoré. Les dates sont celles du jour du chargement,
pour que le tableau de bord ressemble à celui de la démo (1 consultation
aujourd'hui, 9 755 FCFA aujourd'hui).

Idempotence : un marqueur (paramètre « demo_data_loaded ») est posé à la
fin du chargement ; un deuxième clic est refusé. Chaque création est
aussi tolérante (réutilise l'existant) pour ne jamais échouer sur une
contrainte d'unicité si le chargement a déjà été partiellement fait.
"""
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from app import config
from app.audit import log_action
from app.models import (
    Consultation, Patient, Practitioner, Prescription,
    PrescriptionTemplate, Setting, User, WorkSchedule,
)
from app.schemas import PaymentCreate, TemplateCreate
from app.security import hash_password
from app.services import billing as billing_service
from app.services import cloture as cloture_service
from app.services import consultations as consultations_service
from app.services import modeles as modeles_service
from app.services import patients as patients_service

DEMO_LOADED_KEY = "demo_data_loaded"

# Logo de la démo (logo Bronbah d'Ibrahim), livré avec l'application.
# En mode figé (PyInstaller), il est dans le dossier des données
# embarquées ; en développement, dans app/data/.
DEMO_LOGO_FILENAME = "demo-logo.jpg"


def _demo_logo_bytes() -> bytes | None:
    """Octets du logo de démo, ou None si le fichier est absent."""
    candidates = [
        config.ASSETS_DIR / "app" / "data" / DEMO_LOGO_FILENAME,
        Path(__file__).resolve().parent.parent / "data" / DEMO_LOGO_FILENAME,
    ]
    for path in candidates:
        try:
            if path.is_file():
                return path.read_bytes()
        except OSError:
            continue
    return None


def demo_deja_charge(db: Session) -> bool:
    """Les données de démo sont-elles déjà chargées ?"""
    flag = db.query(Setting).filter(Setting.key == DEMO_LOADED_KEY).first()
    if flag is not None and (flag.value or "").strip() == "1":
        return True
    # Garde-fou : les codes patients de la démo sont déjà là.
    for code in ("PAT-000002", "PAT-000003"):
        if db.query(Patient).filter(Patient.code == code).first() is not None:
            return True
    return False


def _definir_parametre(db: Session, key: str, value: str, user: User) -> None:
    """Crée ou met à jour un paramètre de la clinique."""
    setting = db.query(Setting).filter(Setting.key == key).first()
    if setting is not None:
        setting.value = value
    else:
        db.add(Setting(key=key, value=value, created_by=user.id))
    db.flush()


def _utilisateur_ou_creer(db: Session, username: str, full_name: str,
                          email: str | None, role: str,
                          mot_de_passe_temporaire: str, user: User) -> tuple[User, bool]:
    """Réutilise le compte s'il existe, sinon le crée (mot de passe temporaire).

    Retourne (compte, True si créé, False si réutilisé).
    """
    existing = db.query(User).filter(User.username == username).first()
    if existing is not None:
        return existing, False
    account = User(
        username=username, full_name=full_name, email=email, role=role,
        hashed_password=hash_password(mot_de_passe_temporaire),
        must_change_password=True, is_active=True, created_by=user.id,
    )
    db.add(account)
    db.flush()
    return account, True


def _code_patient_ou_frais(db: Session, souhaite: str) -> str:
    """Code voulu s'il est libre, sinon le prochain code libre."""
    if db.query(Patient).filter(Patient.code == souhaite).first() is None:
        return souhaite
    return patients_service.generate_patient_code(db)


def charger_donnees_demo(db: Session, user: User) -> dict:
    """Charge le jeu de données de la démo dans la base locale.

    Lève ValueError si les données sont déjà chargées. Les dates sont
    celles du jour du chargement (tableau de bord comme dans la démo).
    Retourne les compteurs de ce qui a été créé.
    """
    if demo_deja_charge(db):
        raise ValueError("Les données de démo sont déjà chargées.")
    today = date.today()
    compteurs = {
        "patients": 0, "medecin": 0, "employe": 0, "consultation": 0,
        "ordonnance": 0, "paiement": 0, "modeles": 0, "cloture": 0,
    }

    # 1) Réglages de la clinique de la démo.
    _definir_parametre(db, "clinic_name", "BRONBAH", user)
    _definir_parametre(db, "clinic_phone", "73255873", user)
    _definir_parametre(db, "clinic_address", "Kati", user)

    # 2) Logo de la démo (logo Bronbah), copié dans data/ comme un
    # téléversement normal, pour qu'il apparaisse en haut de l'appli.
    logo = _demo_logo_bytes()
    if logo is not None:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        (config.DATA_DIR / "logo.jpg").write_bytes(logo)
        _definir_parametre(db, "clinic_logo", "logo.jpg", user)

    # 3) Comptes : Dr Mariam Traoré (médecin) et Douga Diarra (infirmier).
    medecin_user, medecin_cree = _utilisateur_ou_creer(
        db, "dr.traore", "Dr Mariam Traoré", "traore@clinique.local",
        "medecin", "Medecin123!", user)
    employe_user, employe_cree = _utilisateur_ou_creer(
        db, "douga", "Douga Diarra", None, "infirmier", "Infirmier123!", user)
    if medecin_cree:
        compteurs["medecin"] = 1
    if employe_cree:
        compteurs["employe"] = 1

    # 4) Praticien + horaires (lun–mar 08:00–17:00, mer–dim repos),
    # comme dans la démo.
    praticien = db.query(Practitioner).filter(
        Practitioner.user_id == medecin_user.id).first()
    if praticien is None:
        praticien = Practitioner(
            user_id=medecin_user.id, speciality="Médecine générale",
            order_number="ORD-2026-002", created_by=user.id)
        db.add(praticien)
        db.flush()
    if not db.query(WorkSchedule).filter(
            WorkSchedule.user_id == medecin_user.id).first():
        for weekday in range(7):
            if weekday in (0, 1):
                db.add(WorkSchedule(
                    user_id=medecin_user.id, weekday=weekday,
                    start_time="08:00", end_time="17:00", is_off=False,
                    created_by=user.id))
            else:
                db.add(WorkSchedule(
                    user_id=medecin_user.id, weekday=weekday,
                    start_time=None, end_time=None, is_off=True,
                    created_by=user.id))
        db.flush()

    # 5) Patients de la démo (codes comme dans la démo).
    aicha = Patient(
        code=_code_patient_ou_frais(db, "PAT-000002"),
        first_name="Aïcha", last_name="Diallo", sex="F",
        birth_date=date(1990, 5, 12), phone="+223 76 11 22 33",
        address="Hamdallaye ACI 2000, Bamako", blood_group="O+",
        allergies="Aucune connue",
        medical_history="Paludisme en 2024.",
        created_by=user.id)
    fatoumata = Patient(
        code=_code_patient_ou_frais(db, "PAT-000003"),
        first_name="Fatoumata", last_name="Koné", sex="F",
        birth_date=date(1988, 3, 4), phone="+223 70 44 55 66",
        address="Badalabougou, Bamako", blood_group="A+",
        allergies="Pénicilline",
        medical_history="Aucun antécédent notable.",
        created_by=user.id)
    db.add_all([aicha, fatoumata])
    db.flush()
    compteurs["patients"] = 2

    # 6) Consultation du jour (Aïcha, Dr Mariam Traoré) + facture +
    # paiement de 9 755 FCFA en espèces, comme dans la démo.
    consultation = Consultation(
        patient_id=aicha.id, practitioner_id=praticien.id,
        motif="Fièvre et maux de tête", diagnosis="Paludisme simple",
        observations="Patiente fébrile, céphalées depuis 2 jours.",
        bp_systolic=120, bp_diastolic=80, temperature=38.5, pulse=88,
        weight=62.0, created_by=user.id)
    db.add(consultation)
    db.flush()
    compteurs["consultation"] = 1
    facture = billing_service.create_invoice(
        db, aicha.id, user,
        [{"description": "Consultation", "quantity": 1, "unit_price": 9755}],
        consultation_id=consultation.id)
    billing_service.add_payment(
        db, facture,
        PaymentCreate(amount=9755, method="espece", reference="Consultation"),
        user, idempotency_key="demo-paiement-9755")
    compteurs["paiement"] = 1

    # 7) Ordonnance ORD-000001 (Fatoumata, feuille vierge à écrire à la
    # main, comme dans la démo), nom de clinique « BRONBAH ».
    if db.query(Prescription).filter(Prescription.number == "ORD-000001").first():
        numero = consultations_service.next_prescription_number(db)
    else:
        numero = "ORD-000001"
    ordonnance = Prescription(
        patient_id=fatoumata.id, practitioner_id=praticien.id,
        number=numero, clinic_name="BRONBAH",
        renewal="ne_pas_renouveler", created_by=user.id)
    db.add(ordonnance)
    db.flush()
    compteurs["ordonnance"] = 1

    # 8) Modèles d'ordonnances de la démo (« Palu » et « Fièvre »).
    for nom, lignes in (
        ("Palu", [{"label": "Doliprane 500 mg", "medication_id": None,
                   "posology": "1 comprimé × 3 par jour",
                   "duration": "3 jours", "instructions": None}]),
        ("Fièvre", [{"label": "Paracétamol 500 mg", "medication_id": None,
                     "posology": "1 comprimé × 3 par jour",
                     "duration": "3 jours",
                     "instructions": "En cas de fièvre"}]),
    ):
        deja = db.query(PrescriptionTemplate).filter(
            PrescriptionTemplate.practitioner_id == praticien.id,
            PrescriptionTemplate.name == nom,
            PrescriptionTemplate.archived.is_(False)).first()
        if deja is None:
            modeles_service.create_template(
                db, praticien.id, TemplateCreate(name=nom, lines=lignes), user)
            compteurs["modeles"] += 1

    # 9) Clôture de la journée (9 755 FCFA, 1 paiement), comme dans la démo.
    if cloture_service.get_closing(db, today) is None:
        cloture_service.close_day(db, user, day=today)
        compteurs["cloture"] = 1

    # 10) Marqueur + journal.
    _definir_parametre(db, DEMO_LOADED_KEY, "1", user)
    log_action(db, user, "demo.charger", "setting", None,
               {"patients": 2, "consultation": 1, "ordonnance": 1,
                "paiement_fcfa": 9755})
    db.commit()
    return compteurs
