#!/usr/bin/env python3
"""Seed : crée l'admin par défaut + quelques données de démonstration.

Usage : python seed.py
Identifiants admin par défaut : admin / Admin1234!  (à changer après la 1re connexion)
"""
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from alembic import command
from alembic.config import Config

from app.config import BASE_DIR
from app.database import SessionLocal
from app.models import Acte, Medication, Patient, Practitioner, Supplier, User
from app.schemas import PatientCreate
from app.security import hash_password
from app.services import patients as patients_service


def main() -> None:
    """Applique les migrations puis crée les données de démonstration."""
    cfg = Config(str(BASE_DIR / "alembic.ini"))
    # Chemin absolu (même raison que dans app/__main__.py) : Alembic
    # résout « script_location » par rapport au répertoire courant.
    cfg.set_main_option("script_location", str(BASE_DIR / "alembic"))
    command.upgrade(cfg, "head")

    db = SessionLocal()
    try:
        if db.query(User).filter(User.username == "admin").first():
            print("Le seed a déjà été appliqué (compte admin existant).")
            return

        admin = User(
            username="admin", full_name="Administrateur", email="admin@clinique.local",
            hashed_password=hash_password("Admin1234!"), role="admin",
            must_change_password=True,
        )
        medecin = User(
            username="dr.diallo", full_name="Dr Aminata Diallo",
            email="diallo@clinique.local",
            hashed_password=hash_password("Medecin123!"), role="medecin",
            must_change_password=True,
        )
        reception = User(
            username="reception", full_name="Awa Traoré",
            hashed_password=hash_password("Reception123!"), role="reception",
            must_change_password=True,
        )
        caissier = User(
            username="caisse", full_name="Moussa Koné",
            hashed_password=hash_password("Caisse123!"), role="caissier",
            must_change_password=True,
        )
        db.add_all([admin, medecin, reception, caissier])
        db.flush()

        practitioner = Practitioner(
            user_id=medecin.id, speciality="Médecine générale",
            order_number="ORD-2026-001", created_by=admin.id,
        )
        db.add(practitioner)

        demo_patients = [
            ("Aïcha", "Diarra", "F", "2000-05-12", "+223 70 11 22 33", "O+"),
            ("Moussa", "Coulibaly", "M", "1985-09-03", "+223 76 44 55 66", "A+"),
            ("Fatoumata", "Keïta", "F", "1992-01-25", "+223 66 77 88 99", "B+"),
        ]
        for first, last, sex, birth, phone, blood in demo_patients:
            data = PatientCreate(
                first_name=first, last_name=last, sex=sex,
                birth_date=datetime.fromisoformat(birth).date(),
                phone=phone, blood_group=blood,
            )
            patients_service.create_patient(db, data, admin)

        demo_meds = [
            ("Paracétamol 500 mg", "comprimé", "500 mg", 100, 120, 10),
            ("Amoxicilline 500 mg", "gélule", "500 mg", 500, 60, 10),
            ("Ibuprofène 400 mg", "comprimé", "400 mg", 200, 40, 5),
            ("Sérum physiologique", "flacon", "500 ml", 1500, 25, 5),
        ]
        for name, form, dosage, price, qty, threshold in demo_meds:
            db.add(Medication(
                name=name, form=form, dosage=dosage, price=price,
                quantity=qty, alert_threshold=threshold, created_by=admin.id,
            ))

        demo_actes = [
            ("Consultation générale", "Consultation", 5000),
            ("Consultation spécialiste", "Consultation", 10000),
            ("Pansement", "Soins", 2000),
            ("Injection", "Soins", 1500),
            ("Analyse de sang (NFS)", "Laboratoire", 7500),
            ("Échographie", "Imagerie", 15000),
        ]
        for label, category, price in demo_actes:
            db.add(Acte(label=label, category=category, price=price,
                        created_by=admin.id))

        db.add(Supplier(
            name="PharmaPlus Bamako", phone="+223 20 22 33 44",
            email="contact@pharmaplus.ml", address="Bamako, Mali",
            created_by=admin.id,
        ))

        # Forfaits de soins démo (n°48) : exemples à adapter par la clinique.
        from app.models import DrugInteraction, Insurance, Package

        demo_interactions = [
            ("Warfarine", "Aspirine",
             "Risque hémorragique majoré : surveiller les saignements."),
            ("Ibuprofène", "Aspirine",
             "Risque d'ulcère et de saignement digestif majoré."),
            ("Métronidazole", "Alcool",
             "Effet antabuse : ne pas consommer d'alcool pendant le traitement."),
            ("Ciprofloxacine", "Théophylline",
             "Augmentation de la toxicité de la théophylline."),
            ("Amoxicilline", "Allopurinol",
             "Risque d'éruption cutanée augmenté."),
        ]
        for med_a, med_b, message in demo_interactions:
            db.add(DrugInteraction(medication_a=med_a, medication_b=med_b,
                                   message=message, created_by=admin.id))
        db.add(Insurance(name="INPS", notes="Convention 2026", created_by=admin.id))
        db.add(Insurance(name="CNAM", notes="Convention 2026", created_by=admin.id))
        demo_packages = [
            ("Famille", 50000, 365, 12, "Forfait famille : 12 consultations sur un an."),
            ("Prénatal", 30000, 270, 6, "Suivi de grossesse : 6 consultations."),
            ("Suivi diabète", 25000, 180, 6, "Suivi diabétique : 6 consultations sur 6 mois."),
        ]
        for name, price, days, included, notes in demo_packages:
            db.add(Package(name=name, price=price, duration_days=days,
                           consultations_included=included, notes=notes,
                           created_by=admin.id))
        db.commit()
        print("Seed appliqué.")
        print("Admin par défaut : admin / Admin1234!  (à changer après la 1re connexion)")
        print("Médecin démo : dr.diallo / Medecin123!")
    finally:
        db.close()


if __name__ == "__main__":
    main()
