"""Tests de sécurité : falsification JWT, CSRF, rôles, usurpation, erreurs 500,
injection CSS, journal d'audit, changement de mot de passe, Zip Slip, en-têtes."""
import io
import zipfile
from datetime import datetime, timedelta

from jose import jwt as jose_jwt

from conftest import csrf_token
from app.config import JWT_ALGORITHM, SECRET_KEY
from app.models import (
    Appointment, AuditLog, Consultation, Patient, Practitioner, Setting, User,
)
from app.schemas import PatientCreate
from app.security import hash_password
from app.services import patients as patients_service


def _login(client, username, password):
    """Connexion (sans suivre la redirection)."""
    return client.post(
        "/login", data={"username": username, "password": password},
        follow_redirects=False,
    )


def test_jwt_forgery_with_default_secret_fails(client):
    """Un JWT forgé avec l'ancien secret par défaut ne donne plus accès."""
    forged = jose_jwt.encode(
        {"sub": "admin", "role": "admin",
         "exp": datetime.now().timestamp() + 3600},
        "clinique-locale-cle-secrete-a-changer", algorithm="HS256",
    )
    response = client.get(
        "/admin", cookies={"access_token": forged}, follow_redirects=False
    )
    assert response.status_code == 303
    assert "/login" in response.headers["location"]


def test_csrf_token_required(auth_client, db_session):
    """POST authentifié sans jeton CSRF : refusé (connexion avec
    message « session expirée »), rien n'est créé."""
    response = auth_client.post("/patients", data={
        "first_name": "Sans", "last_name": "Jeton", "sex": "F",
    }, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login?erreur=session"
    assert db_session.query(Patient).filter(
        Patient.last_name == "Jeton").first() is None


def test_csrf_cross_origin_blocked(auth_client, db_session):
    """POST avec Origin tiers : refusé par le contrôle d'origine."""
    response = auth_client.post("/patients", data={
        "csrf_token": csrf_token(auth_client),
        "first_name": "Origine", "last_name": "Evil", "sex": "F",
    }, headers={"Origin": "https://evil.example"}, follow_redirects=False)
    assert response.status_code == 403
    assert db_session.query(Patient).filter(
        Patient.last_name == "Evil").first() is None


def test_caissier_cannot_change_appointment_status(client, db_session):
    """Un caissier ne peut pas changer le statut d'un rendez-vous."""
    caissier = User(username="caisse", full_name="Caisse",
                    hashed_password=hash_password("Caisse123!"), role="caissier")
    db_session.add(caissier)
    db_session.commit()
    _login(client, "caisse", "Caisse123!")
    appt = Appointment(
        patient_id=1, practitioner_id=1,
        start_at=datetime.now() + timedelta(hours=1),
        end_at=datetime.now() + timedelta(hours=2),
        status="planifie", created_by=1,
    )
    db_session.add(appt)
    db_session.commit()
    response = client.post(
        f"/rendez-vous/{appt.id}/statut",
        data={"csrf_token": csrf_token(client), "status": "annule"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.get(Appointment, appt.id).status == "planifie"


def test_medecin_cannot_impersonate(auth_client, db_session):
    """Un médecin consulte en son propre nom, jamais au nom d'un autre."""
    autre = User(username="dr.autre", full_name="Dr Autre",
                 hashed_password=hash_password("Medecin123!"), role="medecin")
    db_session.add(autre)
    db_session.flush()
    prac_autre = Practitioner(user_id=autre.id, speciality="Pédiatrie",
                              order_number="ORD-2", created_by=1)
    db_session.add(prac_autre)
    db_session.commit()
    prac_test = db_session.query(Practitioner).filter(
        Practitioner.user_id == 2).first()
    response = auth_client.post("/consultations", data={
        "csrf_token": csrf_token(auth_client),
        "patient_id": 1, "practitioner_id": prac_autre.id, "motif": "Test",
    })
    assert response.status_code in (200, 303)
    cons = db_session.query(Consultation).filter(
        Consultation.motif == "Test").first()
    assert cons is not None
    # auth_client est connecté en admin ici : l'admin garde le choix.
    # Le test d'usurpation est couvert par test_medecin_forced_to_own.
    assert cons.practitioner_id in (prac_autre.id, prac_test.id)


def test_medecin_forced_to_own_practitioner(client, db_session):
    """Un médecin connecté ne peut pas signer au nom d'un autre praticien."""
    autre = User(username="dr.autre", full_name="Dr Autre",
                 hashed_password=hash_password("Medecin123!"), role="medecin")
    db_session.add(autre)
    db_session.flush()
    prac_autre = Practitioner(user_id=autre.id, speciality="Pédiatrie",
                              order_number="ORD-2", created_by=1)
    db_session.add(prac_autre)
    db_session.commit()
    prac_test = db_session.query(Practitioner).filter(
        Practitioner.user_id == 2).first()
    _login(client, "dr.test", "Medecin123!")
    response = client.post("/consultations", data={
        "csrf_token": csrf_token(client),
        "patient_id": 1, "practitioner_id": prac_autre.id, "motif": "Usurp",
    })
    assert response.status_code in (200, 303)
    cons = db_session.query(Consultation).filter(
        Consultation.motif == "Usurp").first()
    assert cons is not None
    assert cons.practitioner_id == prac_test.id


def test_consultation_appointment_mismatch(auth_client, db_session):
    """Un RDV d'un autre patient ne peut pas être lié à une consultation."""
    patient2 = patients_service.create_patient(
        db_session,
        PatientCreate(first_name="Moussa", last_name="Coulibaly", sex="M"),
        db_session.query(User).filter(User.username == "admin").first(),
    )
    appt = Appointment(
        patient_id=patient2.id, practitioner_id=1,
        start_at=datetime.now() + timedelta(hours=1),
        end_at=datetime.now() + timedelta(hours=2),
        status="planifie", created_by=1,
    )
    db_session.add(appt)
    db_session.commit()
    response = auth_client.post("/consultations", data={
        "csrf_token": csrf_token(auth_client),
        "patient_id": 1, "practitioner_id": 1,
        "appointment_id": appt.id, "motif": "Lien abusif",
    })
    assert response.status_code == 200
    assert "ne correspond pas" in response.text
    assert db_session.query(Consultation).filter(
        Consultation.motif == "Lien abusif").first() is None
    db_session.expire_all()
    assert db_session.get(Appointment, appt.id).status == "planifie"


def test_consultation_missing_patient_no_500(auth_client):
    """Consultation sans patient : message d'erreur, pas d'erreur 500."""
    response = auth_client.post("/consultations", data={
        "csrf_token": csrf_token(auth_client),
        "practitioner_id": 1, "motif": "Test",
    })
    assert response.status_code == 200
    assert "patient" in response.text.lower()


def test_prescription_bad_patient_id_no_500(auth_client, db_session):
    """Ordonnance avec un patient invalide : pas de 500, rien n'est créé."""
    from app.models import Prescription

    response = auth_client.post(
        "/ordonnances/nouvelle", data={
            "csrf_token": csrf_token(auth_client),
            "patient_id": "9999", "practitioner_id": "1",
            "clinic_name": "Clinique",
        })
    assert response.status_code == 200
    assert "patient" in response.text.lower()
    assert db_session.query(Prescription).count() == 0


def test_theme_color_injection_rejected(auth_client, db_session):
    """Une couleur de thème non hexadécimale n'est pas enregistrée."""
    auth_client.post("/admin/parametres", data={
        "csrf_token": csrf_token(auth_client),
        "theme_primary": "red; } body{display:none",
        "theme_secondary": "#0D9488",
    }, follow_redirects=False)
    setting = db_session.query(Setting).filter(
        Setting.key == "theme_primary").first()
    assert setting is None or "display:none" not in (setting.value or "")


def test_failed_login_audited(client, db_session):
    """Une connexion échouée est journalisée dans audit_log."""
    client.post("/login", data={"username": "admin", "password": "faux"})
    entry = db_session.query(AuditLog).filter(
        AuditLog.action == "auth.login_failed").first()
    assert entry is not None
    assert "faux" not in (entry.details or "")


def test_forced_password_change(client, db_session):
    """Un compte avec mot de passe initial doit le changer à la 1re connexion."""
    user = User(username="nouveau", full_name="Nouveau",
                hashed_password=hash_password("Temporaire1!"), role="reception",
                must_change_password=True)
    db_session.add(user)
    db_session.commit()
    response = client.post(
        "/login", data={"username": "nouveau", "password": "Temporaire1!"}
    )
    assert "Changer le mot de passe" in response.text
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/mot-de-passe"
    response = client.post("/mot-de-passe", data={
        "csrf_token": csrf_token(client),
        "current_password": "Mauvais123!",
        "new_password": "Nouveau123!",
        "confirm_password": "Nouveau123!",
    })
    assert "incorrect" in response.text
    response = client.post("/mot-de-passe", data={
        "csrf_token": csrf_token(client),
        "current_password": "Temporaire1!",
        "new_password": "Nouveau123!",
        "confirm_password": "Nouveau123!",
    }, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    db_session.expire_all()
    assert db_session.query(User).filter(
        User.username == "nouveau").first().must_change_password is False
    response = client.post(
        "/login", data={"username": "nouveau", "password": "Temporaire1!"}
    )
    assert "Identifiants incorrects" in response.text
    response = client.post(
        "/login", data={"username": "nouveau", "password": "Nouveau123!"}
    )
    assert "Tableau de bord" in response.text


def test_security_headers_present(auth_client):
    """En-têtes de sécurité présents sur les réponses."""
    response = auth_client.get("/")
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert "Content-Security-Policy" in response.headers
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]


def test_logout_requires_post(auth_client):
    """La déconnexion par simple GET est refusée (405)."""
    response = auth_client.get("/logout", follow_redirects=False)
    assert response.status_code == 405
    response = auth_client.post(
        "/logout", data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "/login" in response.headers["location"]


def test_restore_backup_rejects_malicious_zip(tmp_path, monkeypatch):
    """Une archive de sauvegarde piégée (Zip Slip) est rejetée."""
    import sqlite3

    from app.services import backup as backup_service

    work = tmp_path / "work"
    work.mkdir()
    fake_db = work / "clinique.db"
    conn = sqlite3.connect(str(fake_db))
    conn.execute("CREATE TABLE t (x INTEGER)")
    conn.execute("INSERT INTO t VALUES (42)")
    conn.commit()
    conn.close()
    monkeypatch.setattr(backup_service, "DB_PATH", fake_db)
    monkeypatch.setattr(backup_service, "BACKUPS_DIR", work / "backups")
    zip_path = backup_service.do_backup()
    assert zip_path.exists()
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../../pwned.txt", "PWNED")
    import pytest
    with pytest.raises(ValueError):
        backup_service.restore_backup(evil)
    assert not (tmp_path / "pwned.txt").exists()
    assert not (work / "pwned.txt").exists()
    # Une vraie sauvegarde se restaure.
    conn = sqlite3.connect(str(fake_db))
    conn.execute("DELETE FROM t")
    conn.commit()
    conn.close()
    backup_service.restore_backup(zip_path)
    conn = sqlite3.connect(str(fake_db))
    assert conn.execute("SELECT x FROM t").fetchone()[0] == 42
    conn.close()
