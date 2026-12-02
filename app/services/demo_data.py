"""Données de démo : le jeu de données de la démo web, chargeable à la demande
et chargé automatiquement au premier lancement (v1.0.4).

La démo web (artifact gestion-de-clinique) contient les données de test
d'Ibrahim : 2 patients, 1 médecin, 1 employé, 1 consultation, 1 ordonnance,
1 paiement de 9 755 FCFA, les horaires du médecin (lun–mar 08:00–17:00) et
les réglages « BRONBAH / Kati / 73255873 ». Ces données de base sont
reprises ici, avec des noms propres et présentables à la place des
frappes de test de la démo (« ,mc mcms », « hmkhmnf », « jjdncjs »…) :
Aïcha Diallo, Fatoumata Koné, Dr Mariam Traoré. Les dates sont celles du
jour du chargement, pour que le tableau de bord ressemble à celui de la
démo (1 consultation aujourd'hui, 9 755 FCFA aujourd'hui).

Depuis la v1.0.4, le jeu est élargi pour que CHAQUE partie de l'application
ait des données, comme Ibrahim l'a demandé : 6 patients, 2 médecins,
des rendez-vous aujourd'hui et demain, une salle d'attente remplie, 2
ordonnances, 2 factures, 6 médicaments en stock, des actes, des tâches,
un congé, un certificat, un consentement, une analyse, une hospitalisation,
un soin infirmier, un vaccin, un forfait, un fournisseur avec commande,
des charges, une satisfaction, un rendez-vous récurrent, une liste
d'attente, une interaction médicamenteuse et un patient archivé.

Chargement automatique : au premier lancement, si la base est vide (aucun
patient), `charger_auto_si_vide` charge tout le jeu toute seule — l'appli
s'ouvre AVEC les données dedans. Un marqueur séparé
(« demo_auto_charge_faite ») retient que le chargement automatique a déjà
eu lieu : il n'est JAMAIS effacé par le vidage, pour qu'une appli vidée
ne se recharge pas toute seule au redémarrage. Le bouton « Charger les
données de démo » reste dans Réglages pour recharger après un vidage, et
le bouton « Vider les données de démo » (`vider_donnees_demo`) supprime
toutes les données de démo et laisse une appli propre (compte admin
seulement) — pour donner l'appli vide à une clinique cliente.

Idempotence : un marqueur (paramètre « demo_data_loaded ») est posé à la
fin du chargement ; un deuxième clic est refusé. Chaque création est
aussi tolérante (réutilise l'existant) pour ne jamais échouer sur une
contrainte d'unicité si le chargement a déjà été partiellement fait.
"""
from datetime import date, datetime, time, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from app import config
from app.audit import log_action
from app.models import (
    Acte, Admission, Appointment, AuditLog, CashClosing, Certificate,
    Consent, Consultation, DrugInteraction, Expense, Insurance,
    InsuranceRate, Invoice, InvoiceLine,
    LabRequest, Medication, MedicationLot, NursingCare, Package, Patient,
    Payment, Practitioner, Prescription, PrescriptionLine,
    PrescriptionTemplate, RecurringAppointment, SatisfactionSurvey, Setting,
    StaffLeave, StaffTask, StockMovement, Subscription, Supplier,
    SupplierOrder, SupplierOrderLine, User, Vaccination, WaitingListEntry,
    WorkSchedule,
)
from app.schemas import (
    AdmissionCreate, AppointmentCreate, CertificateCreate, ConsentCreate,
    ExpenseCreate, LabRequestCreate, MedicationCreate, NursingCareCreate,
    PackageCreate, PaymentCreate, RecurringCreate, SatisfactionCreate,
    StaffLeaveCreate, StaffTaskCreate, SubscriptionCreate, SupplierCreate,
    SupplierOrderCreate, TemplateCreate, VaccinationCreate,
    WaitingListCreate,
)
from app.security import hash_password
from app.services import billing as billing_service
from app.services import certificats as certificats_service
from app.services import cloture as cloture_service
from app.services import consentements as consentements_service
from app.services import consultations as consultations_service
from app.services import forfaits as forfaits_service
from app.services import fournisseurs as fournisseurs_service
from app.services import gerant as gerant_service
from app.services import hospitalisation as hospitalisation_service
from app.services import laboratoire as laboratoire_service
from app.services import liste_attente as liste_attente_service
from app.services import modeles as modeles_service
from app.services import patients as patients_service
from app.services import pharmacy as pharmacy_service
from app.services import planning as planning_service
from app.services import recurrents as recurrents_service
from app.services import satisfaction as satisfaction_service
from app.services import soins as soins_service
from app.services import vaccination as vaccination_service
from app.services.appointments import create_appointment

DEMO_LOADED_KEY = "demo_data_loaded"
# Marqueur du chargement AUTOMATIQUE au premier lancement. Il n'est
# jamais effacé par le vidage : une appli vidée ne se recharge pas
# toute seule au redémarrage.
DEMO_AUTO_KEY = "demo_auto_charge_faite"

# Logo de la démo (logo Bronbah d'Ibrahim), livré avec l'application.
# En mode figé (PyInstaller), il est dans le dossier des données
# embarquées ; en développement, dans app/data/.
DEMO_LOGO_FILENAME = "demo-logo.jpg"

# Comptes de démo (identifiants à donner en main propre, comme pour tout
# nouveau compte ; mot de passe temporaire à changer à la 1re connexion).
DEMO_USERNAMES = ("dr.traore", "dr.diallo", "douga")

# Réglages posés par le jeu de démo (remis à zéro par le vidage).
DEMO_SETTING_KEYS = (
    "clinic_name", "clinic_phone", "clinic_address", "clinic_city",
    "clinic_logo",
)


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


def demo_auto_deja_faite(db: Session) -> bool:
    """Le chargement automatique du premier lancement a-t-il déjà eu lieu ?"""
    flag = db.query(Setting).filter(Setting.key == DEMO_AUTO_KEY).first()
    return flag is not None and (flag.value or "").strip() == "1"


def charger_auto_si_vide(db: Session, user: User) -> bool:
    """Charge les données de démo au premier lancement, si la base est vide.

    Renvoie True si le jeu a été chargé, False sinon (déjà fait, ou base
    non vide : une clinique cliente avec ses propres patients ne reçoit
    jamais les données de démo). Ne lève jamais d'exception : un échec
    ne doit jamais empêcher le démarrage de l'application.
    """
    try:
        if demo_auto_deja_faite(db):
            return False
        if db.query(Patient).count() > 0:
            # Base non vide : on marque quand même, pour ne jamais
            # recharger plus tard si la clinique vide ses patients.
            _definir_parametre(db, DEMO_AUTO_KEY, "1", user)
            db.commit()
            return False
        charger_donnees_demo(db, user)
        _definir_parametre(db, DEMO_AUTO_KEY, "1", user)
        db.commit()
        return True
    except Exception:
        db.rollback()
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


def _horaires_ou_creer(db: Session, user_id: int, jours: tuple[int, ...],
                       debut: str, fin: str, user: User) -> None:
    """Horaires de travail (jours donnés 08:00–17:00, repos les autres)."""
    if db.query(WorkSchedule).filter(WorkSchedule.user_id == user_id).first():
        return
    for weekday in range(7):
        if weekday in jours:
            db.add(WorkSchedule(
                user_id=user_id, weekday=weekday,
                start_time=debut, end_time=fin, is_off=False,
                created_by=user.id))
        else:
            db.add(WorkSchedule(
                user_id=user_id, weekday=weekday,
                start_time=None, end_time=None, is_off=True,
                created_by=user.id))
    db.flush()


def _praticien_ou_creer(db: Session, user_id: int, specialite: str,
                        numero_ordre: str, user: User) -> Practitioner:
    """Praticien lié au compte médecin (réutilisé s'il existe)."""
    praticien = db.query(Practitioner).filter(
        Practitioner.user_id == user_id).first()
    if praticien is None:
        praticien = Practitioner(
            user_id=user_id, speciality=specialite,
            order_number=numero_ordre, created_by=user.id)
        db.add(praticien)
        db.flush()
    return praticien


def _creer_rdv(db: Session, patient: Patient, praticiens: list[Practitioner],
               jour: date, heure: time, duree_minutes: int, motif: str,
               user: User) -> Appointment | None:
    """Crée un rendez-vous si un praticien est disponible ce jour-là.

    Essaie chaque praticien (horaires + congés + chevauchement) ; renvoie
    None si personne ne consulte ce jour-là (ex : dimanche, clinique
    fermée) — le chargement continue sans ce rendez-vous.
    """
    debut = datetime.combine(jour, heure)
    fin = debut + timedelta(minutes=duree_minutes)
    for praticien in praticiens:
        probleme = planning_service.doctor_availability(
            db, praticien.id, debut, fin)
        if probleme:
            continue
        try:
            return create_appointment(
                db,
                AppointmentCreate(
                    patient_id=patient.id, practitioner_id=praticien.id,
                    start_at=debut, end_at=fin, reason=motif),
                user)
        except ValueError:
            continue
    return None


def _prochain_jour_disponible(db: Session, praticiens: list[Practitioner],
                              depart: date, heure: time,
                              duree_minutes: int) -> date | None:
    """Premier jour (à partir de `depart`) où un praticien consulte."""
    for decalage in range(8):
        jour = depart + timedelta(days=decalage)
        debut = datetime.combine(jour, heure)
        fin = debut + timedelta(minutes=duree_minutes)
        for praticien in praticiens:
            if planning_service.doctor_availability(
                    db, praticien.id, debut, fin) is None:
                return jour
    return None


def charger_donnees_demo(db: Session, user: User) -> dict:
    """Charge le jeu de données de démo dans la base locale.

    Lève ValueError si les données sont déjà chargées. Les dates sont
    celles du jour du chargement (tableau de bord comme dans la démo).
    Retourne les compteurs de ce qui a été créé.
    """
    if demo_deja_charge(db):
        raise ValueError("Les données de démo sont déjà chargées.")
    today = date.today()
    hier = today - timedelta(days=1)
    demain = today + timedelta(days=1)
    avant_hier = today - timedelta(days=2)
    compteurs = {
        "patients": 0, "medecin": 0, "employe": 0, "consultation": 0,
        "ordonnance": 0, "paiement": 0, "modeles": 0, "cloture": 0,
        "rendez_vous": 0, "medicaments": 0, "actes": 0, "taches": 0,
        "conge": 0, "certificat": 0, "consentement": 0, "analyse": 0,
        "admission": 0, "soin": 0, "vaccin": 0, "forfait": 0,
        "fournisseur": 0, "charge": 0, "satisfaction": 0, "recurrent": 0,
        "liste_attente": 0, "interaction": 0, "archive": 0,
    }

    # 1) Réglages de la clinique de la démo.
    _definir_parametre(db, "clinic_name", "BRONBAH", user)
    _definir_parametre(db, "clinic_phone", "73255873", user)
    _definir_parametre(db, "clinic_address", "Kati", user)

    # 2) Logo de la démo (logo Bronbah), copié dans data/ comme un
    # téléversement normal, pour qu'il apparaisse en haut de l'appli.
    # Fichier « demo-logo.jpg » (et non « logo.jpg ») : le vidage sait
    # ainsi que c'est le logo de démo et peut le retirer sans toucher
    # au logo d'une vraie clinique.
    logo = _demo_logo_bytes()
    if logo is not None:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        (config.DATA_DIR / DEMO_LOGO_FILENAME).write_bytes(logo)
        _definir_parametre(db, "clinic_logo", DEMO_LOGO_FILENAME, user)

    # 3) Comptes : Dr Mariam Traoré et Dr Aminata Diallo (médecins),
    # Douga Diarra (infirmier).
    medecin_user, medecin_cree = _utilisateur_ou_creer(
        db, "dr.traore", "Dr Mariam Traoré", "traore@clinique.local",
        "medecin", "Medecin123!", user)
    medecin2_user, medecin2_cree = _utilisateur_ou_creer(
        db, "dr.diallo", "Dr Aminata Diallo", "diallo@clinique.local",
        "medecin", "Medecin123!", user)
    employe_user, employe_cree = _utilisateur_ou_creer(
        db, "douga", "Douga Diarra", None, "infirmier", "Infirmier123!", user)
    if medecin_cree:
        compteurs["medecin"] += 1
    if medecin2_cree:
        compteurs["medecin"] += 1
    if employe_cree:
        compteurs["employe"] = 1

    # 4) Praticiens + horaires.
    # Dr Traoré : lun–mar 08:00–17:00, mer–dim repos (comme dans la démo).
    praticien = _praticien_ou_creer(
        db, medecin_user.id, "Médecine générale", "ORD-2026-002", user)
    _horaires_ou_creer(db, medecin_user.id, (0, 1), "08:00", "17:00", user)
    # Dr Diallo : lun–ven 08:00–17:00.
    praticien2 = _praticien_ou_creer(
        db, medecin2_user.id, "Pédiatrie", "ORD-2026-014", user)
    _horaires_ou_creer(db, medecin2_user.id, (0, 1, 2, 3, 4),
                       "08:00", "17:00", user)
    # Douga (infirmier) : lun–ven 08:00–17:00.
    _horaires_ou_creer(db, employe_user.id, (0, 1, 2, 3, 4),
                       "08:00", "17:00", user)
    praticiens = [praticien, praticien2]

    # 5) Patients de la démo (codes comme dans la démo) + 4 autres.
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
    moussa = Patient(
        code=_code_patient_ou_frais(db, "PAT-000004"),
        first_name="Moussa", last_name="Traoré", sex="M",
        birth_date=date(1985, 8, 20), phone="+223 76 99 88 77",
        address="Faladié, Bamako", blood_group="B+",
        allergies="Aucune connue",
        medical_history="Hypertension artérielle, suivi régulier.",
        created_by=user.id)
    aminata = Patient(
        code=_code_patient_ou_frais(db, "PAT-000005"),
        first_name="Aminata", last_name="Diallo", sex="F",
        birth_date=date(1995, 11, 30), phone="+223 65 12 34 56",
        address="Sotuba, Bamako", blood_group="AB+",
        allergies="Aucune connue",
        medical_history="Aucun antécédent notable.",
        created_by=user.id)
    ibrahim = Patient(
        code=_code_patient_ou_frais(db, "PAT-000006"),
        first_name="Ibrahim", last_name="Koné", sex="M",
        birth_date=date(2000, 1, 15), phone="+223 73 25 58 73",
        address="Kati Fouga, Kati", blood_group="O-",
        allergies="Aucune connue",
        medical_history="Aucun antécédent notable.",
        created_by=user.id)
    mariam = Patient(
        code=_code_patient_ou_frais(db, "PAT-000007"),
        first_name="Mariam", last_name="Coulibaly", sex="F",
        birth_date=date(1992, 6, 25), phone="+223 66 78 90 12",
        address="Lafiabougou, Bamako", blood_group="A-",
        allergies="Arachide",
        medical_history="Paludisme en 2025.",
        created_by=user.id)
    db.add_all([aicha, fatoumata, moussa, aminata, ibrahim, mariam])
    db.flush()
    compteurs["patients"] = 6

    # 5 bis) Un patient archivé (dossier ancien, pour la partie Archives).
    ousmane = Patient(
        code=_code_patient_ou_frais(db, "PAT-000008"),
        first_name="Ousmane", last_name="Barry", sex="M",
        birth_date=date(1978, 2, 10), phone="+223 70 11 22 33",
        address="Ségou", blood_group="O+",
        allergies="Aucune connue",
        medical_history="Dossier ancien, sans visite depuis longtemps.",
        archived=True, created_by=user.id)
    db.add(ousmane)
    db.flush()
    compteurs["archive"] = 1

    # 6) Rendez-vous : 2 aujourd'hui (salle d'attente remplie), 1 demain,
    # 1 honoré hier (Mariam, pour qu'elle ne soit pas « perdue de vue »).
    # Le dimanche, la clinique est fermée : les rendez-vous du jour sont
    # alors placés le prochain jour ouvrable.
    for patient_rdv, heure in ((moussa, time(9, 0)), (aminata, time(14, 0))):
        jour_rdv = _prochain_jour_disponible(
            db, praticiens, today, heure, 30)
        if jour_rdv is not None:
            rdv = _creer_rdv(db, patient_rdv, praticiens, jour_rdv, heure,
                             30, "Consultation", user)
            if rdv is not None:
                compteurs["rendez_vous"] += 1
    jour_demain = _prochain_jour_disponible(
        db, praticiens, demain, time(10, 0), 30)
    if jour_demain is not None:
        rdv = _creer_rdv(db, ibrahim, praticiens, jour_demain, time(10, 0),
                         30, "Consultation de contrôle", user)
        if rdv is not None:
            compteurs["rendez_vous"] += 1
    rdv_hier = _creer_rdv(db, mariam, praticiens, hier, time(11, 0),
                          30, "Consultation", user)
    if rdv_hier is not None:
        from app.services.appointments import change_status

        change_status(db, rdv_hier, "termine", user)
        compteurs["rendez_vous"] += 1

    # 7) Consultation du jour (Aïcha, Dr Mariam Traoré) + facture +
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

    # 7 bis) Consultation d'avant-hier (Moussa, Dr Traoré) + facture de
    # 5 000 FCFA payée. Antidatée pour ne pas gonfler les recettes du
    # jour (qui restent à 9 755 FCFA, comme dans la démo).
    consultation_moussa = Consultation(
        patient_id=moussa.id, practitioner_id=praticien.id,
        motif="Tension artérielle élevée", diagnosis="Hypertension",
        observations="Tension 150/95, à surveiller.",
        bp_systolic=150, bp_diastolic=95, temperature=37.0, pulse=76,
        weight=78.0, created_by=user.id,
        created_at=datetime.combine(avant_hier, time(10, 30)),
        updated_at=datetime.combine(avant_hier, time(10, 30)))
    db.add(consultation_moussa)
    db.flush()
    compteurs["consultation"] += 1
    facture_moussa = billing_service.create_invoice(
        db, moussa.id, user,
        [{"description": "Consultation", "quantity": 1, "unit_price": 5000}],
        consultation_id=consultation_moussa.id)
    paiement_moussa = billing_service.add_payment(
        db, facture_moussa,
        PaymentCreate(amount=5000, method="espece",
                      reference="Consultation"),
        user, idempotency_key="demo-paiement-5000")
    horodatage = datetime.combine(avant_hier, time(10, 35))
    facture_moussa.created_at = horodatage
    facture_moussa.updated_at = horodatage
    paiement_moussa.created_at = horodatage
    paiement_moussa.updated_at = horodatage
    db.commit()
    compteurs["paiement"] += 1

    # 8) Ordonnances : ORD-000001 (Fatoumata, comme dans la démo) et
    # ORD-000002 (Moussa) — feuilles vierges à écrire à la main.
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
    numero2 = consultations_service.next_prescription_number(db)
    ordonnance2 = Prescription(
        patient_id=moussa.id, practitioner_id=praticien.id,
        number=numero2, clinic_name="BRONBAH",
        renewal="ne_pas_renouveler", created_by=user.id)
    db.add(ordonnance2)
    db.flush()
    compteurs["ordonnance"] += 1

    # 9) Modèles d'ordonnances de la démo (« Palu » et « Fièvre »).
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

    # 10) Clôture de la journée (9 755 FCFA, 1 paiement), comme dans la démo.
    if cloture_service.get_closing(db, today) is None:
        cloture_service.close_day(db, user, day=today)
        compteurs["cloture"] = 1

    # 11) Stock : 6 médicaments avec lots (dont 1 en rupture et 1 faible).
    medicaments = {}
    for nom, forme, dosage, prix, quantite, seuil, peremption, lot in (
        ("Paracétamol", "comprimé", "500 mg", 100, 120, 10,
         date(2027, 6, 30), "LOT-PARA-01"),
        ("Doliprane", "comprimé", "1000 mg", 250, 80, 10,
         date(2027, 3, 31), "LOT-DOLI-01"),
        ("Amoxicilline", "gélule", "500 mg", 500, 45, 10,
         date(2026, 12, 31), "LOT-AMOX-01"),
        ("Ibuprofène", "comprimé", "400 mg", 200, 0, 10, None, None),
        ("Sérum physiologique", "flacon", "0,9 %", 1000, 30, 5,
         date(2027, 12, 31), "LOT-SERUM-01"),
        ("Cotrimoxazole", "comprimé", "480 mg", 150, 15, 20,
         date(2027, 5, 31), "LOT-COTRI-01"),
    ):
        med = pharmacy_service.create_medication(
            db,
            MedicationCreate(name=nom, form=forme, dosage=dosage, price=prix,
                             quantity=quantite, alert_threshold=seuil),
            user)
        if peremption is not None:
            med.expiry_date = peremption
            db.commit()
        if lot is not None:
            pharmacy_service.create_lot(
                db, med, quantite, expiry_date=peremption, batch=lot,
                user=user)
            db.commit()
        medicaments[nom] = med
        compteurs["medicaments"] += 1

    # 12) Actes / tarifs.
    for libelle, categorie, prix in (
        ("Consultation", "Consultation", 5000),
        ("Consultation urgente", "Consultation", 7500),
        ("Pansement", "Soins", 2000),
        ("Injection", "Soins", 1500),
        ("Échographie", "Imagerie", 15000),
    ):
        db.add(Acte(label=libelle, category=categorie, price=prix,
                    created_by=user.id))
        compteurs["actes"] += 1
    db.flush()

    # 13) Tâches du jour (2 à faire, 1 faite).
    tache1 = planning_service.create_task(
        db,
        StaffTaskCreate(title="Préparer les dossiers du jour",
                        description="Sortir les dossiers des patients du jour.",
                        assigned_to_id=employe_user.id, due_date=today),
        user)
    planning_service.create_task(
        db,
        StaffTaskCreate(title="Commander du Paracétamol",
                        description="Stock encore suffisant, anticiper la commande.",
                        assigned_to_id=employe_user.id, due_date=today),
        user)
    tache3 = planning_service.create_task(
        db,
        StaffTaskCreate(title="Nettoyer la salle d'attente",
                        description="Après la fermeture.",
                        assigned_to_id=employe_user.id, due_date=today),
        user)
    planning_service.toggle_task_done(db, tache3, user)
    compteurs["taches"] = 3

    # 14) Congé de Douga dans quelques jours (congé annuel).
    planning_service.create_leave(
        db,
        StaffLeaveCreate(user_id=employe_user.id,
                         start_date=today + timedelta(days=7),
                         end_date=today + timedelta(days=11),
                         kind="conge", reason="Congé annuel"),
        user)
    compteurs["conge"] = 1

    # 15) Certificat d'aptitude (Moussa).
    certificats_service.create_certificate(
        db,
        CertificateCreate(patient_id=moussa.id,
                          consultation_id=consultation_moussa.id,
                          cert_type="aptitude",
                          content="Apte à reprendre le travail."),
        user)
    compteurs["certificat"] = 1

    # 16) Consentement éclairé (Aïcha).
    consentements_service.create_consent(
        db,
        ConsentCreate(patient_id=aicha.id, practitioner_id=praticien.id,
                      consultation_id=consultation.id,
                      act_type="Injection intramusculaire",
                      consent_text="Je soussignée Aïcha Diallo, consens à "
                      "recevoir une injection intramusculaire.",
                      signer_name="Aïcha Diallo", signed_at=today),
        user)
    compteurs["consentement"] = 1

    # 17) Analyse de laboratoire (Aïcha, NFS, terminée avec résultat).
    demande = laboratoire_service.create_request(
        db,
        LabRequestCreate(patient_id=aicha.id,
                         consultation_id=consultation.id,
                         test_name="NFS (numération formule sanguine)"),
        user)
    laboratoire_service.save_result(
        db, demande, "NFS normale, hémoglobine 12,5 g/dL.", user)
    compteurs["analyse"] = 1

    # 18) Hospitalisation (Mariam, chambre 1, lit 1, observation paludisme).
    hospitalisation_service.admit_patient(
        db,
        AdmissionCreate(patient_id=mariam.id, room="1", bed="1",
                        reason="Observation paludisme",
                        notes="Surveillance 48 h."),
        user)
    compteurs["admission"] = 1

    # 19) Soin infirmier (pansement de Moussa, aujourd'hui, à faire).
    soins_service.create_care(
        db,
        NursingCareCreate(patient_id=moussa.id, care_type="pansement",
                          scheduled_date=today, nurse="Douga Diarra",
                          notes="Pansement main droite."),
        user)
    compteurs["soin"] = 1

    # 20) Vaccin (Aïcha, antitétanique, rappel dans 30 jours).
    vaccination_service.add_vaccination(
        db, aicha,
        VaccinationCreate(vaccine="Antitétanique", dose="Rappel",
                          date_given=today,
                          next_due=today + timedelta(days=30),
                          notes="Prochain rappel dans 1 mois."),
        user)
    compteurs["vaccin"] = 1

    # 21) Forfait « Forfait Famille » + abonnement de Moussa (sans paiement).
    forfait = forfaits_service.create_package(
        db,
        PackageCreate(name="Forfait Famille", price=25000,
                      duration_days=30, consultations_included=4,
                      notes="Pour toute la famille, 4 consultations."),
        user)
    compteurs["forfait"] = 1
    forfaits_service.subscribe(
        db,
        SubscriptionCreate(patient_id=moussa.id, package_id=forfait.id,
                           start_date=today - timedelta(days=5)),
        user)

    # 22) Fournisseur « Pharma Plus » + commande en attente (non livrée :
    # le stock n'est pas touché).
    fournisseur = fournisseurs_service.create_supplier(
        db,
        SupplierCreate(name="Pharma Plus", phone="+223 20 22 33 44",
                       email="contact@pharmaplus.ml", address="Bamako"),
        user)
    compteurs["fournisseur"] = 1
    fournisseurs_service.create_order(
        db, fournisseur,
        SupplierOrderCreate(lines=[
            {"label": "Paracétamol 500 mg",
             "medication_id": medicaments["Paracétamol"].id,
             "quantity": 100, "unit_price": 100},
            {"label": "Doliprane 1000 mg",
             "medication_id": medicaments["Doliprane"].id,
             "quantity": 50, "unit_price": 250},
        ]),
        user)

    # 23) Charges du mois (loyer, électricité).
    gerant_service.add_expense(
        db,
        ExpenseCreate(label="Loyer du local", category="Loyer",
                      amount=40000, date=today, notes="Loyer mensuel."),
        user)
    gerant_service.add_expense(
        db,
        ExpenseCreate(label="Facture d'électricité", category="Électricité",
                      amount=15000, date=today, notes="EDM."),
        user)
    compteurs["charge"] = 2

    # 24) Satisfaction (consultation d'Aïcha, 5/5).
    satisfaction_service.save_survey(
        db, consultation,
        SatisfactionCreate(rating=5, comment="Très bien accueillie."),
        user)
    compteurs["satisfaction"] = 1

    # 25) Rendez-vous récurrent (Moussa, suivi tension, tous les 30 jours).
    recurrents_service.create_recurring(
        db,
        RecurringCreate(patient_id=moussa.id, practitioner_id=praticien.id,
                        reason="Suivi tension artérielle",
                        frequency_days=30,
                        next_at=datetime.combine(
                            today + timedelta(days=30), time(9, 0))),
        user)
    compteurs["recurrent"] = 1

    # 26) Liste d'attente (Ibrahim, Dr Diallo).
    liste_attente_service.add_to_waiting_list(
        db,
        WaitingListCreate(patient_id=ibrahim.id,
                          practitioner_id=praticien2.id,
                          reason="Consultation de contrôle",
                          desired_date=demain),
        user)
    compteurs["liste_attente"] = 1

    # 27) Interaction médicamenteuse (Paracétamol + Ibuprofène).
    db.add(DrugInteraction(
        medication_a="Paracétamol", medication_b="Ibuprofène",
        message="Association déconseillée sans avis médical.",
        created_by=user.id))
    db.flush()
    compteurs["interaction"] = 1

    # 28) Marqueur + journal.
    _definir_parametre(db, DEMO_LOADED_KEY, "1", user)
    log_action(db, user, "demo.charger", "setting", None,
               {"patients": 6, "consultation": 2, "ordonnance": 2,
                "paiement_fcfa": 9755})
    db.commit()
    return compteurs


def vider_donnees_demo(db: Session, user: User) -> dict:
    """Vide toutes les données de démo et laisse une appli propre.

    Supprime toutes les données métier (patients, consultations,
    ordonnances, factures, rendez-vous, stock, planning, etc.), les
    comptes de démo (médecins, infirmier) et les réglages de démo
    (nom de clinique, téléphone, adresse, logo). Le compte admin et
    son mot de passe sont gardés, le journal d'activité est gardé
    (avec une ligne « demo.vider » qui trace le vidage), et le marqueur
    du chargement automatique (« demo_auto_charge_faite ») n'est JAMAIS
    effacé : une appli vidée ne se recharge pas toute seule au
    redémarrage. Le bouton « Charger les données de démo » permet de
    recharger ensuite.

    Renvoie les compteurs de ce qui a été supprimé.
    """
    compteurs = {}

    def _vider(modele, nom: str) -> None:
        nombre = db.query(modele).count()
        if nombre:
            db.query(modele).delete(synchronize_session=False)
            compteurs[nom] = nombre

    # Enfants d'abord (lignes, paiements, suivis), puis parents.
    # L'ordre compte : les clés étrangères sont vérifiées (PRAGMA
    # foreign_keys=ON) — une ligne de commande fournisseur référence
    # un médicament, une ligne de facture sa facture, etc.
    _vider(SatisfactionSurvey, "satisfaction")
    _vider(PrescriptionLine, "lignes_ordonnance")
    _vider(PrescriptionTemplate, "modeles")
    _vider(Prescription, "ordonnances")
    _vider(Vaccination, "vaccins")
    _vider(Consent, "consentements")
    _vider(Certificate, "certificats")
    _vider(LabRequest, "analyses")
    _vider(NursingCare, "soins")
    _vider(Admission, "admissions")
    _vider(Payment, "paiements")
    _vider(InvoiceLine, "lignes_facture")
    # Avoirs d'abord (un avoir référence sa facture d'origine).
    db.query(Invoice).filter(
        Invoice.credit_note_of_id.is_not(None)).delete(
            synchronize_session=False)
    _vider(Invoice, "factures")
    _vider(Consultation, "consultations")
    _vider(Appointment, "rendez_vous")
    _vider(RecurringAppointment, "recurrents")
    _vider(WaitingListEntry, "liste_attente")
    _vider(StockMovement, "mouvements_stock")
    _vider(SupplierOrderLine, "lignes_commande")
    _vider(SupplierOrder, "commandes")
    _vider(MedicationLot, "lots")
    _vider(Medication, "medicaments")
    _vider(Supplier, "fournisseurs")
    _vider(Expense, "charges")
    # Actes et conventions (les données de démo en créent) : les tarifs
    # d'abord (ils référencent actes + assurances), puis les actes et
    # les assurances. Oubliés avant la v1.0.6 : « Vider les données de
    # démo » laissait les actes en place.
    _vider(InsuranceRate, "tarifs_conventionnes")
    _vider(Acte, "actes")
    _vider(Insurance, "assurances")
    _vider(Subscription, "abonnements")
    _vider(Package, "forfaits")
    _vider(DrugInteraction, "interactions")
    _vider(StaffTask, "taches")
    _vider(StaffLeave, "conges")
    _vider(WorkSchedule, "horaires")
    _vider(Practitioner, "praticiens")
    _vider(CashClosing, "clotures")
    _vider(Patient, "patients")

    # Comptes de démo (jamais le compte admin). Le journal est gardé :
    # les lignes qui citent un compte de démo perdent leur auteur
    # (affiché « — ») au lieu de bloquer la suppression.
    for nom_utilisateur in DEMO_USERNAMES:
        compte = db.query(User).filter(
            User.username == nom_utilisateur).first()
        if compte is not None:
            db.query(AuditLog).filter(
                AuditLog.user_id == compte.id).update(
                    {"user_id": None}, synchronize_session=False)
            db.delete(compte)
            compteurs["comptes"] = compteurs.get("comptes", 0) + 1

    # Réglages de démo : supprimés (les valeurs par défaut s'appliquent).
    for cle in DEMO_SETTING_KEYS:
        parametre = db.query(Setting).filter(Setting.key == cle).first()
        if parametre is not None:
            db.delete(parametre)
    # Marqueur « données chargées » : effacé (on peut recharger).
    marqueur = db.query(Setting).filter(
        Setting.key == DEMO_LOADED_KEY).first()
    if marqueur is not None:
        db.delete(marqueur)
    # Le marqueur automatique N'EST PAS effacé (voir docstring).

    # Logo de démo : retiré seulement si c'est bien celui de la démo.
    try:
        logo_demo = config.DATA_DIR / DEMO_LOGO_FILENAME
        if logo_demo.is_file():
            logo_demo.unlink()
    except OSError:
        pass

    log_action(db, user, "demo.vider", "setting", None,
               {"supprime": compteurs})
    db.commit()
    return compteurs
