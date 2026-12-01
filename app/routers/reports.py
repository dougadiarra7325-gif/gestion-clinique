"""Routes Rapports : activité jour/mois, chiffre d'affaires, impayés, exports."""
import csv
import io
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.audit import log_action
from app.database import get_db
from app.deps import login_required_redirect, require_roles
from app.models import Consultation, Invoice, Patient, Payment, SEX_LABELS, User
from app.pdf import health_report_pdf, monthly_report_pdf
from app.services import rapports_sanitaires as rapports_sanitaires_service
from app.services import reports as reports_service
from app.ui import render

router = APIRouter()


@router.get("/rapports")
def reports_page(request: Request, db: Session = Depends(get_db),
                 user: User = Depends(require_roles("admin", "caissier"))):
    """Rapports : activité du jour, du mois, impayés, consultations par praticien."""
    today = date.today()
    daily = reports_service.daily_activity(db, today)
    monthly = reports_service.monthly_revenue(db, today.year, today.month)
    unpaid = reports_service.unpaid_invoices(db)
    start = datetime(today.year, today.month, 1)
    end = start + timedelta(days=32)
    by_practitioner = reports_service.consultations_by_practitioner(db, start, end)
    six_months = reports_service.last_six_months_revenue(db)
    return render(request, db, "reports.html", {
        "user": user, "daily": daily, "monthly": monthly, "unpaid": unpaid,
        "by_practitioner": by_practitioner, "six_months": six_months,
    })


@router.get("/rapports/export.csv")
def reports_csv(request: Request, db: Session = Depends(get_db),
                user: User = Depends(require_roles("admin", "caissier"))):
    """Export CSV des factures impayées et partiellement payées."""
    unpaid = reports_service.unpaid_invoices(db)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["numero", "patient", "statut", "total_fcfa", "date"])
    for inv in unpaid:
        writer.writerow([
            inv.number,
            f"{inv.patient.first_name} {inv.patient.last_name}",
            inv.status,
            inv.total,
            inv.created_at.strftime("%Y-%m-%d"),
        ])
    log_action(db, user, "report.csv_export", "invoice", None,
               {"lignes": len(unpaid)})
    db.commit()
    return Response(
        content=buf.getvalue(), media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=impayes.csv"},
    )


@router.get("/rapports/mensuel.pdf")
def reports_monthly_pdf(request: Request, annee: int | None = None,
                        mois: int | None = None,
                        db: Session = Depends(get_db),
                        user: User = Depends(require_roles("admin", "caissier"))):
    """Export PDF du rapport mensuel (CA, consultations, impayés)."""
    today = date.today()
    year = annee or today.year
    month = mois or today.month
    if month < 1 or month > 12:
        month = today.month
    monthly = reports_service.monthly_revenue(db, year, month)
    start = datetime(year, month, 1)
    end = start + timedelta(days=32)
    by_practitioner = reports_service.consultations_by_practitioner(db, start, end)
    daily = reports_service.daily_activity(db, today)
    unpaid = reports_service.unpaid_invoices(db)
    consultations = db.query(Consultation).filter(
        Consultation.archived.is_(False),
        Consultation.created_at >= start,
        Consultation.created_at < end,
    ).count()
    from app.pdf import _clinic_info

    clinic = _clinic_info(db)
    pdf = monthly_report_pdf({
        "year": year, "month": month, "revenue": monthly["revenue"],
        "payments": monthly["payments"], "consultations": consultations,
        "unpaid_total": daily["unpaid_total"],
        "by_practitioner": by_practitioner,
        "unpaid": [{
            "number": inv.number,
            "patient": f"{inv.patient.first_name} {inv.patient.last_name}",
            "total": inv.total, "status": inv.status,
        } for inv in unpaid],
    }, clinic["name"], clinic["phone"], clinic["address"],
       logo_path=clinic["logo_path"])
    log_action(db, user, "report.pdf_export", "invoice", None,
               {"mois": f"{year}-{month:02d}"})
    db.commit()
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename=rapport-{year}-{month:02d}.pdf"},
    )


@router.get("/rapports/sanitaire")
def health_report_page(request: Request, annee: int | None = None,
                       mois: int | None = None,
                       db: Session = Depends(get_db),
                       user: User = Depends(require_roles("admin", "caissier"))):
    """Rapport sanitaire mensuel : consultations, patients, hospitalisations, analyses."""
    today = date.today()
    year = annee or today.year
    month = mois or today.month
    if month < 1 or month > 12:
        month = today.month
    report = rapports_sanitaires_service.health_report(db, year, month)
    return render(request, db, "rapport_sanitaire.html",
                  {"user": user, "report": report})


@router.get("/rapports/sanitaire.pdf")
def health_report_pdf_export(request: Request, annee: int | None = None,
                             mois: int | None = None,
                             db: Session = Depends(get_db),
                             user: User = Depends(require_roles("admin", "caissier"))):
    """Export PDF du rapport sanitaire mensuel."""
    today = date.today()
    year = annee or today.year
    month = mois or today.month
    if month < 1 or month > 12:
        month = today.month
    report = rapports_sanitaires_service.health_report(db, year, month)
    from app.pdf import _clinic_info

    clinic = _clinic_info(db)
    pdf = health_report_pdf(report, clinic["name"], clinic["phone"],
                            clinic["address"], logo_path=clinic["logo_path"])
    log_action(db, user, "report.health_pdf", "report", None,
               {"mois": f"{year}-{month:02d}"})
    db.commit()
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition":
                 f"inline; filename=rapport-sanitaire-{year}-{month:02d}.pdf"},
    )


@router.get("/rapports/sanitaire.csv")
def health_report_csv(request: Request, annee: int | None = None,
                      mois: int | None = None,
                      db: Session = Depends(get_db),
                      user: User = Depends(require_roles("admin", "caissier"))):
    """Export CSV du rapport sanitaire mensuel (motifs, diagnostics, analyses)."""
    today = date.today()
    year = annee or today.year
    month = mois or today.month
    if month < 1 or month > 12:
        month = today.month
    report = rapports_sanitaires_service.health_report(db, year, month)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["rapport_sanitaire", f"{year}-{month:02d}"])
    writer.writerow([])
    writer.writerow(["consultations", report["consultations_count"]])
    writer.writerow(["nouveaux_patients", report["new_patients"]])
    writer.writerow(["hospitalisations", report["admissions_count"]])
    writer.writerow(["analyses", report["lab_count"]])
    writer.writerow([])
    writer.writerow(["motif", "nombre"])
    for motif, count in report["motifs"]:
        writer.writerow([motif, count])
    writer.writerow([])
    writer.writerow(["diagnostic", "nombre"])
    for diag, count in report["diagnostics"]:
        writer.writerow([diag, count])
    log_action(db, user, "report.health_csv", "report", None,
               {"mois": f"{year}-{month:02d}"})
    db.commit()
    return Response(
        content=buf.getvalue(), media_type="text/csv",
        headers={"Content-Disposition":
                 f"attachment; filename=rapport-sanitaire-{year}-{month:02d}.csv"},
    )


@router.get("/rapports/comptable")
def accounting_page(request: Request, annee: int | None = None,
                    mois: int | None = None,
                    db: Session = Depends(get_db),
                    user: User = Depends(require_roles("admin", "caissier"))):
    """Journal comptable du mois : recettes par méthode, dépenses par catégorie, solde."""
    from app.services import comptabilite as comptabilite_service

    today = date.today()
    year = annee or today.year
    month = mois or today.month
    if month < 1 or month > 12:
        month = today.month
    journal = comptabilite_service.accounting_journal(db, year, month)
    return render(request, db, "comptable.html",
                  {"user": user, "journal": journal})


@router.get("/rapports/comptable.xlsx")
def accounting_xlsx(request: Request, annee: int | None = None,
                    mois: int | None = None,
                    db: Session = Depends(get_db),
                    user: User = Depends(require_roles("admin", "caissier"))):
    """Export Excel du journal comptable du mois (pour le comptable)."""
    from openpyxl import Workbook

    from app.services import comptabilite as comptabilite_service

    today = date.today()
    year = annee or today.year
    month = mois or today.month
    if month < 1 or month > 12:
        month = today.month
    journal = comptabilite_service.accounting_journal(db, year, month)
    wb = Workbook()
    ws = wb.active
    ws.title = "Journal comptable"
    ws.append(["Journal comptable", f"{year}-{month:02d}"])
    ws.append([])
    ws.append(["Recettes par méthode de paiement"])
    ws.append(["Méthode", "Montant (FCFA)"])
    for method, amount in journal["receipts_by_method"].items():
        ws.append([method, amount])
    ws.append(["Total recettes", journal["receipts"]])
    ws.append([])
    ws.append(["Dépenses par catégorie"])
    ws.append(["Catégorie", "Montant (FCFA)"])
    for category, amount in journal["expenses_by_category"].items():
        ws.append([category, amount])
    ws.append(["Total dépenses", journal["charges"]])
    ws.append([])
    ws.append(["Solde (recettes - dépenses)", journal["balance"]])
    ws.append([])
    ws.append(["Détail des dépenses"])
    ws.append(["Date", "Libellé", "Catégorie", "Montant (FCFA)"])
    for expense in journal["expenses"]:
        ws.append([expense.date.strftime("%Y-%m-%d"), expense.label,
                   expense.category or "", expense.amount])
    buf = io.BytesIO()
    wb.save(buf)
    log_action(db, user, "report.accounting_xlsx", "report", None,
               {"mois": f"{year}-{month:02d}"})
    db.commit()
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition":
                 f"attachment; filename=comptabilite-{year}-{month:02d}.xlsx"},
    )


@router.get("/rapports/comptable.csv")
def accounting_csv(request: Request, annee: int | None = None,
                   mois: int | None = None,
                   db: Session = Depends(get_db),
                   user: User = Depends(require_roles("admin", "caissier"))):
    """Export CSV du journal comptable du mois (pour le comptable)."""
    from app.services import comptabilite as comptabilite_service

    today = date.today()
    year = annee or today.year
    month = mois or today.month
    if month < 1 or month > 12:
        month = today.month
    journal = comptabilite_service.accounting_journal(db, year, month)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["journal_comptable", f"{year}-{month:02d}"])
    writer.writerow([])
    writer.writerow(["methode_paiement", "montant_fcfa"])
    for method, amount in journal["receipts_by_method"].items():
        writer.writerow([method, amount])
    writer.writerow(["total_recettes", journal["receipts"]])
    writer.writerow([])
    writer.writerow(["categorie_depense", "montant_fcfa"])
    for category, amount in journal["expenses_by_category"].items():
        writer.writerow([category, amount])
    writer.writerow(["total_depenses", journal["charges"]])
    writer.writerow(["solde", journal["balance"]])
    log_action(db, user, "report.accounting_csv", "report", None,
               {"mois": f"{year}-{month:02d}"})
    db.commit()
    return Response(
        content=buf.getvalue(), media_type="text/csv",
        headers={"Content-Disposition":
                 f"attachment; filename=comptabilite-{year}-{month:02d}.csv"},
    )


@router.get("/rapports/export.xlsx")
def reports_xlsx(request: Request, db: Session = Depends(get_db),
                 user: User = Depends(require_roles("admin", "caissier"))):
    """Export Excel : patients, factures et paiements."""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Patients"
    ws.append(["Code", "Nom", "Prénom", "Sexe", "Téléphone", "Groupe sanguin"])
    for p in db.query(Patient).filter(Patient.archived.is_(False)).order_by(
            Patient.last_name).all():
        ws.append([p.code, p.last_name, p.first_name,
                   SEX_LABELS.get(p.sex, p.sex), p.phone or "",
                   p.blood_group or ""])
    ws2 = wb.create_sheet("Factures")
    ws2.append(["Numéro", "Patient", "Total (FCFA)", "Statut", "Date"])
    for inv in db.query(Invoice).filter(Invoice.archived.is_(False)).order_by(
            Invoice.created_at.desc()).all():
        ws2.append([inv.number, f"{inv.patient.first_name} {inv.patient.last_name}",
                    inv.total, inv.status, inv.created_at.strftime("%Y-%m-%d")])
    ws3 = wb.create_sheet("Paiements")
    ws3.append(["Facture", "Montant (FCFA)", "Méthode", "Date"])
    for pay in db.query(Payment).order_by(Payment.created_at.desc()).all():
        ws3.append([pay.invoice.number, pay.amount, pay.method,
                    pay.created_at.strftime("%Y-%m-%d %H:%M")])
    buf = io.BytesIO()
    wb.save(buf)
    log_action(db, user, "report.xlsx_export", "invoice", None, {})
    db.commit()
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=clinique.xlsx"},
    )
