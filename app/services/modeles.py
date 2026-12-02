"""Service Modèles d'ordonnances : ordonnances favorites du médecin."""
import json

from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import PrescriptionTemplate, User
from app.schemas import TemplateCreate


def list_templates(db: Session, practitioner_id: int | None = None) -> list[PrescriptionTemplate]:
    """Modèles d'ordonnances (d'un praticien si précisé)."""
    q = db.query(PrescriptionTemplate).filter(
        PrescriptionTemplate.archived.is_(False))
    if practitioner_id:
        q = q.filter(PrescriptionTemplate.practitioner_id == practitioner_id)
    return q.order_by(PrescriptionTemplate.name).all()


def template_lines(template: PrescriptionTemplate) -> list[dict]:
    """Lignes du modèle (JSON décodé)."""
    try:
        lines = json.loads(template.lines_json or "[]")
        return lines if isinstance(lines, list) else []
    except (ValueError, TypeError):
        return []


def create_template(db: Session, practitioner_id: int, data: TemplateCreate,
                    user: User) -> PrescriptionTemplate:
    """Enregistre un modèle d'ordonnance."""
    clean_lines = []
    for line in data.lines:
        label = str(line.get("label", "")).strip()
        if not label:
            continue
        clean_lines.append({
            "label": label,
            "medication_id": line.get("medication_id") or None,
            "posology": str(line.get("posology", "")).strip() or None,
            "duration": str(line.get("duration", "")).strip() or None,
            "instructions": str(line.get("instructions", "")).strip() or None,
        })
    if not clean_lines:
        raise ValueError("Le modèle doit contenir au moins une ligne.")
    template = PrescriptionTemplate(
        practitioner_id=practitioner_id, name=data.name,
        lines_json=json.dumps(clean_lines, ensure_ascii=False),
        created_by=user.id,
    )
    db.add(template)
    db.flush()
    log_action(db, user, "template.create", "prescription_template",
               template.id, {"nom": data.name})
    db.commit()
    db.refresh(template)
    return template


def delete_template(db: Session, template: PrescriptionTemplate,
                    user: User) -> None:
    """Supprime DÉFINITIVEMENT un modèle (v1.0.6, règle finale).

    « Supprimer » ne désactive jamais : la ligne est effacée de la
    base, pas seulement marquée archivée.
    """
    log_action(db, user, "template.supprimer", "prescription_template",
               template.id, {"nom": template.name})
    db.delete(template)
    db.commit()
