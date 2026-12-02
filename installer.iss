; Installateur Windows — Gestion de Clinique v1.0.5
;
; v1.0.5 : bouton « Supprimer » dans toutes les parties (admin seulement,
; confirmation en deux étapes qui montre exactement ce qui sera supprimé,
; suppression en cascade même avec un historique, chaque suppression
; notée dans le journal) ; sauvegardes automatiques en DOSSIER normal
; daté (plus de zip) ; page de connexion recadrée (champs alignés,
; ressources locales) ; palettes de couleurs prêtes dans Réglages
; (Bleu médical, Vert santé, Violet élégant, Terracotta) + couleurs
; personnalisées, belles en clair et en sombre.
; v1.0.4 : les données de démo se chargent toutes seules au premier
; lancement (l'appli s'ouvre AVEC les données dedans, comme la démo),
; jeu de démo élargi pour que chaque partie ait des données, bouton
; « Vider les données de démo » dans Réglages, menu identique à la
; démo (24 entrées), Tailwind/htmx/police Sora servis en local (plus
; besoin d'internet pour l'affichage), message clair quand la session
; expire sur la page de mot de passe.
; Le dossier d'installation est le MÊME que v1.0.1, v1.0.2 et v1.0.3
; (%LOCALAPPDATA%\GestionClinique) : la mise à jour garde les
; données existantes (data\, backups\, Sauvegardes\).
; Compilé par GitHub Actions avec Inno Setup 6 (ISCC.exe), après le
; build PyInstaller (gestion-clinique.spec). Le programme est copié
; depuis dist\GestionClinique (dossier complet produit par PyInstaller).
;
; Installation classique, comme VS Code ou n'importe quel logiciel
; Windows : assistant, icône sur le bureau, raccourci dans le menu
; Démarrer, désinstallation propre depuis les Paramètres Windows.
; Aucun droit administrateur n'est demandé : l'application s'installe
; dans le dossier personnel de l'utilisateur
; (%LOCALAPPDATA%\GestionClinique), ce qui convient aux PC de
; secrétaires de clinique.
;
; Les données (data\, backups\, Sauvegardes\) sont créées PAR
; L'APPLICATION au premier lancement, à côté de l'exécutable. Elles ne
; font pas partie de l'installateur et ne sont jamais effacées : ni par
; une mise à jour (le nouvel installateur remplace seulement le
; programme), ni par la désinstallation (les fichiers créés après
; l'installation restent sur place).

#define MyAppName "Gestion de Clinique"
#define MyAppVersion "1.0.5"
#define MyAppExeName "GestionClinique.exe"

[Setup]
AppId={{7CF4D1D5-9F66-49CA-9028-2BBB1BD8FA45}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
; Pas d'icône personnalisée : aucune icône .ico dans le projet.
DefaultDirName={localappdata}\GestionClinique
DefaultGroupName={#MyAppName}
; Installation sans droit administrateur.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=.
OutputBaseFilename=Gestion-Clinique-Setup-v{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#MyAppName}
; L'assistant est en français (voir la section [Languages] ci-dessous).

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "dist\GestionClinique\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; Icône sur le bureau.
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
; Raccourcis dans le menu Démarrer.
Name: "{autoprograms}\{#MyAppName}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autoprograms}\{#MyAppName}\Désinstaller {#MyAppName}"; Filename: "{uninstallexe}"

[Run]
; Proposer de lancer l'application à la fin de l'installation.
Filename: "{app}\{#MyAppExeName}"; Description: "Lancer {#MyAppName}"; Flags: nowait postinstall skipifsilent
