# Gestion de Clinique — application locale

Logiciel de gestion pour cliniques et cabinets médicaux, **100 % local** :
une seule machine, base **SQLite** sur le disque dur, **aucun cloud, aucun
serveur externe, aucune donnée envoyée à l'extérieur**.

## Fonctionnalités

- **Utilisateurs & rôles** : admin, médecin, infirmier, réception, caissier.
  Mot de passe hashé bcrypt, JWT local (8 h), verrouillage après 5 échecs,
  journal d'audit de toute action sensible (dont la lecture d'un dossier).
- **Patients** : CRUD complet, code auto `PAT-000001`, recherche par nom /
  code / téléphone, dossier complet (RDV, consultations, factures, ordonnances).
- **Praticiens** : liés à un compte médecin, spécialité, numéro d'ordre.
- **Rendez-vous** : statuts (planifié, confirmé, en cours, terminé, annulé,
  absent), agenda jour/semaine par praticien, chevauchement refusé.
- **Consultations** : motif, observations, diagnostic, constantes
  (TA, température, pouls, SpO2, poids, taille), ordonnance liée.
- **Ordonnances** : lignes (médicament du stock ou texte libre), posologie,
  durée, instructions, export PDF, dispensation avec décrément du stock.
- **Pharmacie / Stock** : médicaments, entrées/sorties, seuil d'alerte,
  alerte visuelle si stock ≤ seuil.
- **Facturation & caisse** : numérotation auto `FAC-000001`, paiements
  multiples (espèce, carte, mobile, assurance), statuts (impayée, partielle,
  payée, annulée), idempotence des paiements (clé unique anti double-clic),
  avoir automatique si annulation d'une facture payée, export PDF.
- **Rapports** : activité du jour/mois, chiffre d'affaires, impayés,
  consultations par praticien, export CSV.
- **Sauvegarde & restauration** : bouton « Sauvegarder maintenant »,
  sauvegarde automatique quotidienne (02:00), archives zippées horodatées
  dans `./backups/`.
- **Identité visuelle** : bleu médical `#087F8C`, vert santé `#0D9488`,
  mode sombre, couleurs modifiables dans Admin > Paramètres.

## Règles métier

- Toute écriture en base est dans une transaction.
- Facturation + paiement + décrément stock : une seule transaction.
- Jamais de suppression physique (patient, consultation, facture) :
  champ `archived` (soft delete). Une facture payée ne se supprime pas :
  on crée un avoir.
- Toute lecture d'un dossier patient est journalisée dans `audit_log`.
- Validation stricte : dates, montants positifs, champs obligatoires.

## Installation

Prérequis : Python 3.11+.

```bash
# 1. Créer l'environnement virtuel et installer les dépendances
python -m venv .venv
.venv/bin/pip install -r requirements.txt        # Linux / Mac
.venv\Scripts\pip install -r requirements.txt   # Windows

# 2. Initialiser la base de données (migrations Alembic)
.venv/bin/alembic upgrade head

# 3. Créer l'admin par défaut + données de démonstration
.venv/bin/python seed.py
```

Identifiants par défaut (à changer après la 1re connexion) :

| Compte | Mot de passe |
|---|---|
| `admin` | `Admin1234!` |
| `dr.diallo` (médecin) | `Medecin123!` |
| `reception` | `Reception123!` |
| `caisse` | `Caisse123!` |

## Lancement

```bash
python -m app          # ou : ./run.sh (Linux/Mac) / run.bat (Windows)
```

Puis ouvrir http://127.0.0.1:8000 dans le navigateur.

## Sauvegarde et restauration

```bash
python scripts/backup.py        # sauvegarde manuelle -> ./backups/clinique-AAAAMMJJ-HHMMSS.zip
```

Restauration : dézipper l'archive et remplacer `data/clinique.db` par le
fichier `.sqlite` contenu dans l'archive (application arrêtée).

## Tests

```bash
.venv/bin/pytest -v
```

Les tests couvrent : authentification et verrouillage, création de patient,
refus de chevauchement de RDV, facturation + paiement + idempotence,
décrément du stock à la dispensation, journal d'audit, et sécurité
(`tests/test_security.py` : falsification JWT, CSRF, contrôle des rôles,
usurpation de praticien, erreurs 500, injection CSS, journalisation des
connexions échouées, changement de mot de passe obligatoire, Zip Slip,
en-têtes de sécurité).

## Sécurité

Audit de sécurité réalisé le 2026-11-30 (20 attaques testées, toutes
bloquées après durcissement). Menace considérée : un utilisateur du
logiciel qui essaie d'en faire plus que son rôle, ou quelqu'un qui a
accès au réseau local ou à l'ordinateur.

- **Secret JWT fort, jamais codé en dur** : la clé de signature vient de
  la variable d'environnement `CLINIQUE_SECRET_KEY`. Sinon, une clé
  aléatoire (32 octets) est générée au premier lancement et conservée
  dans `data/.jwt_secret` (permissions 0600, jamais versionné). Un JWT
  forgé avec un ancien secret par défaut est rejeté. Session de 8 h.
- **Mots de passe** : hachés avec bcrypt. Minimum 8 caractères pour un
  nouveau mot de passe. Les comptes de démonstration (`admin`,
  `dr.diallo`, `reception`, `caisse`) doivent changer leur mot de passe
  à la première connexion — tant que ce n'est pas fait, l'accès au reste
  de l'application est bloqué. Changez aussi le mot de passe `admin`
  après l'installation.
- **Verrouillage après 5 échecs** : 5 tentatives de connexion ratées
  verrouillent le compte 15 minutes. Les connexions échouées, les
  verrouillages et les connexions réussies sont journalisés dans
  `audit_log` (jamais avec le mot de passe).
- **Protection CSRF** : chaque formulaire qui modifie des données
  envoie un jeton CSRF (claim `csrf` du JWT, comparé en temps
  constant). Les requêtes POST venues d'un autre site (`Origin`
  différent) sont refusées (403). La déconnexion se fait en POST
  uniquement : une page tierce ne peut pas vous déconnecter.
- **Contrôle des rôles** : chaque route vérifie le rôle (admin,
  medecin, infirmier, reception, caissier). Un caissier ne peut pas
  changer le statut d'un rendez-vous ni créer de compte ; une
  réception ne peut pas encaisser. Un médecin consulte toujours en son
  propre nom : il ne peut pas signer une consultation au nom d'un
  autre praticien, et un rendez-vous ne peut être lié qu'à une
  consultation du même patient et du même praticien.
- **En-têtes de sécurité** : `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy` et une CSP de base
  (`frame-ancestors 'none'`, `form-action 'self'`). La CSP reste
  partielle car l'interface utilise Tailwind Play (CDN) et des scripts
  en ligne : elle est une seconde barrière, pas un remplacement de
  l'échappement HTML (Jinja2 échappe toutes les données saisies — pas
  de XSS stocké vérifié).
- **Validation des entrées** : requêtes SQL paramétrées (ORM) — pas
  d'injection SQL. Les identifiants et les dates invalides affichent
  un message d'erreur au lieu d'une erreur 500. Les couleurs du thème
  doivent être des codes hexadécimaux (pas d'injection CSS). La
  restauration d'une sauvegarde n'accepte qu'un seul fichier `.sqlite`
  nommé simplement, dans le dossier `./backups/` (pas de Zip Slip).
- **Cookies** : le cookie de session est `HttpOnly` et `SameSite=lax`.

### Limite honnête : accès physique au PC

Avec un accès physique à l'ordinateur, le fichier `data/clinique.db`
est lisible directement (SQLite non chiffré) : aucun mot de passe
d'application ne protège la base elle-même. Pour une clinique, cela
signifie : session Windows verrouillée quand on s'éloigne du poste
(aucun verrouillage automatique après 10 minutes n'est installé, par
choix du propriétaire), disque chiffré (BitLocker) recommandé, et
sauvegardes conservées dans un endroit sûr. Le chiffrement de la base
(SQLCipher) est possible mais non installé.

## Arborescence

```
.
├── app/                  # application FastAPI
│   ├── main.py           # point d'entrée FastAPI
│   ├── __main__.py       # python -m app (migrations + serveur + sauvegarde auto)
│   ├── config.py         # chemins, JWT, rôles, thème
│   ├── database.py       # SQLite WAL (journal_mode=WAL, foreign_keys=ON)
│   ├── security.py       # bcrypt (passlib) + JWT local
│   ├── deps.py           # utilisateur courant, contrôle par rôle
│   ├── models.py         # 14 tables SQLAlchemy 2.x
│   ├── schemas.py        # validation Pydantic
│   ├── audit.py          # journal d'audit
│   ├── ui.py             # rendu Jinja2 + thème
│   ├── pdf.py            # export PDF (reportlab)
│   ├── services/         # logique métier (patients, RDV, consultations,
│   │                     # pharmacie, facturation, rapports, sauvegarde)
│   ├── routers/          # routes HTML (auth, tableau de bord, patients,
│   │                     # agenda, consultations, ordonnances, pharmacie,
│   │                     # facturation, rapports, admin)
│   ├── templates/        # Jinja2 + HTMX + TailwindCSS (CDN)
│   └── static/           # style.css (identité visuelle)
├── alembic/              # migrations (alembic upgrade head)
├── scripts/backup.py     # sauvegarde manuelle
├── seed.py               # admin par défaut + données de démonstration
├── tests/                # tests pytest
├── data/                 # base SQLite + documents (local, jamais synchronisé)
├── backups/              # archives de sauvegarde
├── requirements.txt
├── run.sh / run.bat
└── README.md
```

## Limites connues de SQLite

- **Mono-machine** : la base est un fichier local (`data/clinique.db`).
  Un seul poste à la fois. Pour plusieurs PC en réseau local, il faudrait
  PostgreSQL ou MySQL (serveur de base de données).
- **Concurrence** : SQLite autorise un seul écrivain à la fois. En mode WAL,
  les lectures concurrentes fonctionnent, mais deux écritures simultanées
  peuvent attendre ou échouer (erreur `database is locked`). Pour un usage
  mono-utilisateur, ce n'est pas un problème.
- **Sauvegarde** : la sauvegarde utilise l'API `.backup` de SQLite
  (copie cohérente même pendant l'utilisation), puis un zip horodaté.
  Les sauvegardes ne sont **pas chiffrées** : conservez le dossier
  `./backups/` dans un endroit sûr (clé USB, disque externe).
- **Sécurité** : voir la section « Sécurité » ci-dessus (secret JWT fort,
  CSRF, rôles, en-têtes). Ne pas exposer le port 8000 sur Internet.
