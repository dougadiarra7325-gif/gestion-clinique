"""Service Carte patient : code QR encodant l'identifiant du dossier.

Le QR contient le code du patient (ex : PAT-000001) : en le scannant,
on retrouve le dossier en cherchant ce code dans Patients.
"""
import base64
import io

import qrcode

from app.models import Patient


def qr_content(patient: Patient) -> str:
    """Contenu du QR : le code du dossier patient."""
    return patient.code


def qr_png_base64(patient: Patient) -> str:
    """Image QR (PNG) encodée en base64, prête pour un <img src="data:…">."""
    qr = qrcode.QRCode(box_size=8, border=2)
    qr.add_data(qr_content(patient))
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")
