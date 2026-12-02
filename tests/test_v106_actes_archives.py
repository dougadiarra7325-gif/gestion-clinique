"""Tests v1.0.6 — Actes « Supprimer tout » + Archives (actes archivés,
« Supprimer tout » / réinitialisation).

Règle finale d'Ibrahim (2026-12-02 07:07) : dans TOUTE l'appli,
« Supprimer » = suppression DÉFINITIVE, jamais désactiver — actes
inclus (fin de l'exception v1.0.5 : un acte supprimé n'est plus
seulement désactivé). Pour garder un acte sans le supprimer, on
l'ARCHIVE (bouton « Archiver », il va dans les Archives, restaurable).
"""
import json

from conftest import csrf_token

from app.models import (
    Acte, AuditLog, Insurance, InsuranceRate, Patient,
)


def _journal(db_session, action):
    db_session.expire_all()
    entree = db_session.query(AuditLog).filter(
        AuditLog.action == action).order_by(AuditLog.id.desc()).first()
    assert entree is not None, f"aucune ligne de journal {action}"
    return entree


def _medecin_client(client):
    response = client.post("/login", data={
        "username": "dr.test", "password": "Medecin123!"})
    assert response.status_code == 200
    return client


def _actes(db_session):
    actes = [
        Acte(label="Consultation", category="Consultation", price=5000,
             active=True),
        Acte(label="Pansement", category="Soins", price=1500, active=True),
        Acte(label="Analyse sanguine", category="Laboratoire", price=8000,
             active=True),
    ]
    db_session.add_all(actes)
    assurance = Insurance(name="INPS")
    db_session.add(assurance)
    db_session.flush()
    db_session.add(InsuranceRate(
        insurance_id=assurance.id, acte_id=actes[0].id, price=4000))
    db_session.commit()
    return actes


def _archiver_acte(auth_client, acte_id):
    """Archive un acte via le bouton « Archiver » (pas « Supprimer »)."""
    response = auth_client.post(
        f"/actes/{acte_id}/archiver",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303


# ------------------------------------------------------------------ Actes : Supprimer tout (définitif)
def test_actes_supprimer_tout(db_session, auth_client):
    """« Supprimer tout » : la page Actes devient vide, les actes sont
    EFFACÉS définitivement (avec leurs tarifs) — ils ne vont nulle
    part. Journal « actes.tout_supprimer »."""
    actes = _actes(db_session)
    ids = [a.id for a in actes]
    response = auth_client.get("/actes/supprimer-tout")
    assert response.status_code == 200
    assert "Consultation" in response.text
    assert "3 acte(s)" in response.text
    assert "DÉFINITIVEMENT" in response.text
    response = auth_client.post(
        "/actes/supprimer-tout",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/actes"
    db_session.expire_all()
    for aid in ids:
        assert db_session.get(Acte, aid) is None
    assert db_session.query(InsuranceRate).count() == 0
    response = auth_client.get("/actes")
    assert response.status_code == 200
    assert "Aucun tarif configuré" in response.text
    response = auth_client.get("/archives")
    assert "Aucun acte archivé" in response.text
    entree = _journal(db_session, "actes.tout_supprimer")
    assert json.loads(entree.details)["actes"] == 3


def test_actes_supprimer_tout_vide_redirige(db_session, auth_client):
    """Pas d'acte : la confirmation redirige vers /actes."""
    response = auth_client.get("/actes/supprimer-tout",
                               follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/actes"


def test_actes_supprimer_tout_non_admin_refuse(db_session, client):
    """Un médecin ne peut pas tout supprimer : redirigé, rien ne change."""
    _actes(db_session)
    medecin = _medecin_client(client)
    response = medecin.post(
        "/actes/supprimer-tout",
        data={"csrf_token": csrf_token(medecin)},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    db_session.expire_all()
    assert db_session.query(Acte).count() == 3


# ------------------------------------------------------------------ Acte seul : suppression définitive
def test_acte_supprimer_individuel_definitif(db_session, auth_client):
    """Supprimer un acte seul : la ligne est EFFACÉE (pas désactivée),
    avec ses tarifs ; l'acte ne reste nulle part."""
    actes = _actes(db_session)
    response = auth_client.get(f"/supprimer/acte/{actes[0].id}")
    assert response.status_code == 200
    assert "définitivement" in response.text.lower()
    response = auth_client.post(
        f"/supprimer/acte/{actes[0].id}",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.get(Acte, actes[0].id) is None
    assert db_session.get(Acte, actes[1].id) is not None
    assert db_session.query(InsuranceRate).count() == 0
    _journal(db_session, "acte.supprimer")
    response = auth_client.get("/archives")
    assert "Aucun acte archivé" in response.text


# ------------------------------------------------------------------ Archiver (pas Supprimer) + restaurer
def test_acte_archiver_puis_restaurer(db_session, auth_client):
    """Le bouton « Archiver » met l'acte dans les Archives (il n'est
    pas supprimé) ; on peut le restaurer, il revient actif."""
    actes = _actes(db_session)
    _archiver_acte(auth_client, actes[2].id)
    db_session.expire_all()
    garde = db_session.get(Acte, actes[2].id)
    assert garde is not None
    assert garde.archived is True
    assert garde.active is False
    _journal(db_session, "acte.archive")
    response = auth_client.get("/archives")
    assert "Analyse sanguine" in response.text
    response = auth_client.post(
        f"/archives/actes/{actes[2].id}/restaurer",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    garde = db_session.get(Acte, actes[2].id)
    assert garde.archived is False
    assert garde.active is True
    _journal(db_session, "acte.restore")
    response = auth_client.get("/actes")
    assert "Analyse sanguine" in response.text


def test_acte_supprimer_depuis_archives(db_session, auth_client):
    """Un acte archivé, supprimé depuis les Archives : effacé
    définitivement (la ligne disparaît)."""
    actes = _actes(db_session)
    _archiver_acte(auth_client, actes[1].id)
    db_session.expire_all()
    assert db_session.get(Acte, actes[1].id) is not None
    response = auth_client.post(
        f"/supprimer/acte/{actes[1].id}",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.get(Acte, actes[1].id) is None
    _journal(db_session, "acte.supprimer")


# ------------------------------------------------------------------ Archives : Supprimer tout
def test_archives_vider(db_session, auth_client):
    """« Supprimer tout » dans les Archives : patients archivés supprimés
    en cascade + actes archivés effacés, journal (détail + synthèse)."""
    actes = _actes(db_session)
    _archiver_acte(auth_client, actes[0].id)
    patient = db_session.get(Patient, 1)
    patient.archived = True
    db_session.commit()
    response = auth_client.get("/archives/vider")
    assert response.status_code == 200
    assert "Aïcha" in response.text
    assert "Consultation" in response.text
    response = auth_client.post(
        "/archives/vider",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/archives"
    db_session.expire_all()
    assert db_session.get(Patient, 1) is None
    assert db_session.get(Acte, actes[0].id) is None
    assert db_session.get(Acte, actes[1].id) is not None
    _journal(db_session, "patient.supprimer")
    _journal(db_session, "acte.supprimer")
    entree = _journal(db_session, "archives.vider")
    details = json.loads(entree.details)
    assert details["patients"] == 1
    assert details["actes"] == 1


def test_archives_vider_non_admin_refuse(db_session, client):
    """Un médecin ne peut pas vider les archives : redirigé."""
    _actes(db_session)
    medecin = _medecin_client(client)
    response = medecin.post(
        "/archives/vider",
        data={"csrf_token": csrf_token(medecin)},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
