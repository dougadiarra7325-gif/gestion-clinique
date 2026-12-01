"""Configuration pytest : base SQLite temporaire + client de test authentifié."""
import os

# Le TestClient déclenche le lifespan à l'arrêt : sans ceci, chaque test
# créerait une vraie sauvegarde dans ./Sauvegardes/ sur la base réelle.
os.environ["CLINIQUE_AUTO_BACKUP"] = "0"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import Medication, Patient, Practitioner, User
from app.schemas import PatientCreate
from app.security import hash_password
from app.services import patients as patients_service


@pytest.fixture()
def db_session(tmp_path):
    """Base de test vide (SQLite temporaire) avec un admin, un médecin et un patient."""
    db_file = tmp_path / "test.db"
    engine = create_engine(
        f"sqlite:///{db_file}", connect_args={"check_same_thread": False}
    )
    TestingSession = sessionmaker(bind=engine)
    Base.metadata.create_all(engine)
    session = TestingSession()
    admin = User(
        username="admin", full_name="Administrateur",
        hashed_password=hash_password("Admin1234!"), role="admin",
    )
    medecin = User(
        username="dr.test", full_name="Dr Test",
        hashed_password=hash_password("Medecin123!"), role="medecin",
    )
    session.add_all([admin, medecin])
    session.flush()
    practitioner = Practitioner(
        user_id=medecin.id, speciality="Médecine générale",
        order_number="ORD-TEST-001", created_by=admin.id,
    )
    session.add(practitioner)
    session.commit()
    patient = patients_service.create_patient(
        session,
        PatientCreate(first_name="Aïcha", last_name="Diarra", sex="F",
                      phone="+223 70 11 22 33"),
        admin,
    )
    med = Medication(
        name="Paracétamol 500 mg", form="comprimé", dosage="500 mg",
        price=100, quantity=10, alert_threshold=5, created_by=admin.id,
    )
    session.add(med)
    session.commit()
    yield session
    session.close()


@pytest.fixture()
def client(db_session):
    """Client HTTP de test branché sur la base temporaire."""
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def auth_client(client):
    """Client déjà connecté en admin."""
    response = client.post(
        "/login", data={"username": "admin", "password": "Admin1234!"}
    )
    assert response.status_code == 200
    assert "Tableau de bord" in response.text
    return client


def csrf_token(client) -> str:
    """Extrait le jeton CSRF du JWT de session du client de test.

    Simule un vrai navigateur : le jeton est rendu dans chaque formulaire
    (champ caché) et renvoyé avec le POST.
    """
    from jose import jwt as jose_jwt

    from app.config import JWT_ALGORITHM, SECRET_KEY

    token = client.cookies.get("access_token")
    payload = jose_jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALGORITHM])
    return str(payload["csrf"])
