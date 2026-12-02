# Gestion de Clinique — Installation (Windows)

## Méthode recommandée : l'installateur (comme VS Code)

Le fichier `Gestion-Clinique-Setup-v1.0.5.exe` est un vrai
installateur Windows : assistant d'installation, icône sur le bureau,
raccourci dans le menu Démarrer, désinstallation propre depuis les
Paramètres Windows.

1. Téléchargez `Gestion-Clinique-Setup-v1.0.5.exe` depuis la page de
   téléchargement (GitHub, section Releases).
2. Double-cliquez dessus. Si Windows affiche « Windows a protégé votre
   ordinateur » (SmartScreen, parce que l'installateur n'est pas signé),
   cliquez sur « Informations complémentaires », puis « Exécuter
   quand même ».
3. Suivez l'assistant : « Suivant, Suivant, Installer ». L'installation
   ne demande **aucun droit administrateur** : le programme s'installe
   dans votre dossier personnel (`%LOCALAPPDATA%\GestionClinique`),
   ce qui convient aux PC de secrétaires de clinique.
4. À la fin, cochez « Lancer Gestion de Clinique » : **la fenêtre de
   l'application s'ouvre toute seule** — c'est sa propre fenêtre
   Windows, comme n'importe quel logiciel (plus le navigateur).
5. Pour lancer ensuite, double-cliquez sur l'icône **Gestion de
   Clinique** sur le bureau (ou dans le menu Démarrer).
6. Pour arrêter l'application, **fermez simplement sa fenêtre** (la
   croix en haut à droite) : une sauvegarde est faite automatiquement
   à la fermeture. Il n'y a plus de fenêtre noire derrière
   l'application : si elle s'ouvre un jour dans le navigateur (WebView2
   absent, voir plus bas), on l'arrête depuis le Gestionnaire des
   tâches (Ctrl+Maj+Échap → GestionClinique.exe → Fin de tâche).

Pour désinstaller : Paramètres Windows → Applications → Gestion de
Clinique → Désinstaller. Vos données ne sont pas effacées (voir plus
bas).

## Méthode alternative : le zip

Le fichier `Gestion-Clinique-v1.0.5-windows.zip` contient le logiciel
complet, sans installateur.

1. Dézippez le fichier (clic droit → « Extraire tout ») dans un
   dossier, par exemple `C:\GestionClinique`.
2. Double-cliquez sur **GestionClinique.exe** : la fenêtre de
   l'application s'ouvre toute seule (sa propre fenêtre Windows).
3. Pour arrêter : fermez la fenêtre de l'application (une sauvegarde
   est faite automatiquement à la fermeture).

Astuce : pour lancer en un clic depuis le bureau, faites un clic droit
sur `GestionClinique.exe` → « Envoyer vers » → « Bureau (créer un
raccourci) ».

## L'application s'ouvre dans sa propre fenêtre

Depuis la version 1.0.2, l'application s'ouvre dans **sa propre
fenêtre Windows** (comme Word ou VS Code), plus dans le navigateur.
Elle tourne toujours **sur votre ordinateur, sans internet** : ce
n'est pas un site web, la fenêtre n'est que l'affichage du logiciel.
Vos données restent sur votre ordinateur, personne d'autre ne peut y
accéder, et l'application fonctionne même sans connexion internet.

Depuis la version 1.0.3, il n'y a plus de fenêtre noire (console)
derrière l'application, et un seul exemplaire tourne à la fois : si
vous double-cliquez une deuxième fois sur l'icône pendant que
l'application est déjà ouverte, rien ne se passe (la fenêtre déjà
ouverte reste la seule).

Si la fenêtre ne s'ouvre pas sur un très vieux Windows (WebView2
absent), l'application s'ouvre dans le navigateur à la place, pour
ne jamais vous bloquer. Pour retrouver la fenêtre, installez le
runtime WebView2 : cherchez « WebView2 Runtime » sur le site de
Microsoft, installez-le, puis relancez l'application.

## Premiers pas

- Première connexion : nom d'utilisateur **admin**, mot de passe
  **Admin1234!**. L'application vous demandera de changer ce mot de
  passe tout de suite : choisissez le vôtre (8 caractères minimum).
- Ensuite, allez dans **Comptes** pour créer les comptes de vos
  employés (médecin, réception, caisse) : chacun aura son mot de passe
  temporaire, à changer à sa première connexion.
- Allez dans **Réglages** pour mettre le nom, l'adresse et le téléphone
  de votre clinique : ils apparaîtront sur les ordonnances et les factures.
- Pour retrouver les données de la démo (2 patientes, 1 consultation,
  1 ordonnance, 9 755 FCFA) : **Réglages → Données de démo → Charger
  les données de démo**. L'application démarre vide par défaut : rien
  n'est chargé sans ce clic, et le chargement ne se fait qu'une seule fois.

## Où sont les données (important)

Toutes les données sont dans le dossier du programme :

- `data/` : la base de données (`clinique.db`) et les documents.
  **Ne supprimez jamais ce dossier** : c'est tout le travail de la
  clinique.
- `backups/` et `Sauvegardes/` : les copies de sauvegarde. Une sauvegarde
  est faite automatiquement à chaque fermeture de l'application. Rien
  n'y est jamais effacé. Depuis la v1.0.5, chaque sauvegarde est un
  dossier normal daté (ex. `sauvegarde-2026-12-01_23-45/clinique.db`)
  : on peut l'ouvrir comme un dossier ordinaire ; les anciens zip
  restent utilisables.
- Si vous branchez une clé USB, une copie de sauvegarde y est faite
  aussi, automatiquement.

## Comment mettre à jour

Quand une nouvelle version arrive, on vous donne un nouvel installateur.

1. **Fermez l'application** (fermez sa fenêtre).
2. Lancez le nouvel installateur : il remplace **seulement le
   programme**, jamais les données. Vos dossiers `data/`, `backups/` et
   `Sauvegardes/` sont conservés automatiquement.
3. Relancez l'application depuis l'icône du bureau : la base est mise à
   jour toute seule au démarrage si besoin.

(Si vous utilisez la méthode zip : remplacez tout le dossier du
programme par le nouveau, **SAUF** les dossiers `data/`, `backups/` et
`Sauvegardes/` : copiez-les d'abord de côté, puis remettez-les à leur
place.)

## Si la base est abîmée

Si l'ordinateur tombe en panne ou si la base ne s'ouvre plus, ne
paniquez pas : au démarrage, l'application restaure toute seule la
dernière sauvegarde du dossier `Sauvegardes/`. Vous pouvez aussi
restaurer une sauvegarde depuis **Réglages → Sauvegardes** (une copie
de sécurité est faite avant chaque restauration).

## En cas de problème

- La fenêtre de l'application ne s'ouvre pas ? Si WebView2 est absent
  (vieux Windows 10), l'application s'ouvre dans le navigateur à la
  place — allez à l'adresse `http://127.0.0.1:8000` si besoin. Pour
  retrouver la fenêtre, installez le runtime WebView2 (voir plus haut),
  puis relancez.
- L'application ne démarre pas ? Vérifiez qu'une autre copie n'est pas
  déjà en cours (une seule fenêtre à la fois) et relancez.
- Mot de passe oublié ? C'est l'administrateur qui donne un nouveau mot
  de passe temporaire (page **Comptes** → **Réinitialiser**).
