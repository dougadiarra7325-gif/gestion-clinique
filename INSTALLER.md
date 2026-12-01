# Gestion de Clinique — Installation (Windows)

## Méthode recommandée : l'installateur (comme VS Code)

Le fichier `Gestion-Clinique-Setup-v1.0.1.exe` est un vrai
installateur Windows : assistant d'installation, icône sur le bureau,
raccourci dans le menu Démarrer, désinstallation propre depuis les
Paramètres Windows.

1. Téléchargez `Gestion-Clinique-Setup-v1.0.1.exe` depuis la page de
   téléchargement (GitHub, section Releases).
2. Double-cliquez dessus. Si Windows affiche « Windows a protégé votre
   ordinateur » (SmartScreen, parce que l'installateur n'est pas signé),
   cliquez sur « Informations complémentaires », puis « Exécuter
   quand même ».
3. Suivez l'assistant : « Suivant, Suivant, Installer ». L'installation
   ne demande **aucun droit administrateur** : le programme s'installe
   dans votre dossier personnel (`%LOCALAPPDATA%\GestionClinique`),
   ce qui convient aux PC de secrétaires de clinique.
4. À la fin, cochez « Lancer Gestion de Clinique » : une fenêtre noire
   s'ouvre (c'est normal : c'est le serveur) et le navigateur s'ouvre
   tout seul sur l'application.
5. Pour lancer ensuite, double-cliquez sur l'icône **Gestion de
   Clinique** sur le bureau (ou dans le menu Démarrer).
6. Pour arrêter l'application, revenez dans la fenêtre noire et appuyez
   sur **Ctrl+C** (une sauvegarde est faite automatiquement à la
   fermeture). Ne fermez pas la fenêtre noire avec la croix : la
   sauvegarde de fermeture ne se ferait pas.

Pour désinstaller : Paramètres Windows → Applications → Gestion de
Clinique → Désinstaller. Vos données ne sont pas effacées (voir plus
bas).

## Méthode alternative : le zip

Le fichier `Gestion-Clinique-v1.0.1-windows.zip` contient le logiciel
complet, sans installateur.

1. Dézippez le fichier (clic droit → « Extraire tout ») dans un
   dossier, par exemple `C:\GestionClinique`.
2. Double-cliquez sur **GestionClinique.exe** : la fenêtre noire
   s'ouvre et le navigateur s'ouvre tout seul sur l'application.
3. Pour arrêter : **Ctrl+C** dans la fenêtre noire (sauvegarde
   automatique à la fermeture).

Astuce : pour lancer en un clic depuis le bureau, faites un clic droit
sur `GestionClinique.exe` → « Envoyer vers » → « Bureau (créer un
raccourci) ».

## Pourquoi l'application s'ouvre dans le navigateur ?

C'est normal, et ce n'est pas un site web : le logiciel tourne
**sur votre ordinateur, sans internet**. Le navigateur n'est que la
fenêtre qui affiche l'application — comme une application classique,
mais affichée dans le navigateur au lieu d'une fenêtre à part. Vos
données restent sur votre ordinateur, personne d'autre ne peut y
accéder, et l'application fonctionne même sans connexion internet.
L'installateur, lui, est bien un installateur Windows classique :
il installe le programme sur votre PC, avec son icône sur le bureau.

## Premiers pas

- Première connexion : nom d'utilisateur **admin**, mot de passe
  **Admin1234!**. L'application vous demandera de changer ce mot de
  passe tout de suite : choisissez le vôtre (8 caractères minimum).
- Ensuite, allez dans **Comptes** pour créer les comptes de vos
  employés (médecin, réception, caisse) : chacun aura son mot de passe
  temporaire, à changer à sa première connexion.
- Allez dans **Réglages** pour mettre le nom, l'adresse et le téléphone
  de votre clinique : ils apparaîtront sur les ordonnances et les factures.

## Où sont les données (important)

Toutes les données sont dans le dossier du programme :

- `data/` : la base de données (`clinique.db`) et les documents.
  **Ne supprimez jamais ce dossier** : c'est tout le travail de la
  clinique.
- `backups/` et `Sauvegardes/` : les copies de sauvegarde. Une sauvegarde
  est faite automatiquement à chaque fermeture de l'application. Rien
  n'y est jamais effacé.
- Si vous branchez une clé USB, une copie de sauvegarde y est faite
  aussi, automatiquement.

## Comment mettre à jour

Quand une nouvelle version arrive, on vous donne un nouvel installateur.

1. **Fermez l'application** (Ctrl+C dans la fenêtre noire).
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

- Le navigateur ne s'ouvre pas tout seul ? Ouvrez-le et allez à
  l'adresse `http://127.0.0.1:8000`.
- L'application ne démarre pas ? Vérifiez qu'une autre copie n'est pas
  déjà en cours (une seule fenêtre noire à la fois) et relancez.
- Mot de passe oublié ? C'est l'administrateur qui donne un nouveau mot
  de passe temporaire (page **Comptes** → **Réinitialiser**).
