@echo off
REM Lancement local — Gestion de Clinique (Windows)
cd /d %~dp0
if not exist .venv python -m venv .venv
.venv\Scripts\pip install -q -r requirements.txt
.venv\Scripts\python -m app
