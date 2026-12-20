#!/usr/bin/env python3
"""Installation séparée et facultative des modèles locaux."""
from pathlib import Path
import os, sys, shutil, subprocess
ROOT=Path(__file__).resolve().parent
def main():
    print("\nCAP-AUTHENTICITÉ V7 — modèles facultatifs\n")
    print("1. CamemBERTa (français, modèle expérimental de recherche)\n2. XLM-R (français/anglais, modèle expérimental de recherche)\n3. MiniLM (comparaison du sens, multilingue)\n4. Les trois")
    choice=input("Choix [1/2/3/4] : ").strip()
    if choice not in ("1","2","3","4"):return 0
    print("Téléchargement de dépendances et poids depuis PyPI, PyTorch et Hugging Face. Aucun texte utilisateur n’est transmis.")
    print("Prévoir plusieurs Go, connexion Internet, Python 64 bits 3.10–3.13 (3.12 conseillé), mémoire vive de préférence 8 à 16 Go.")
    print("Les détecteurs ALMAnaCH sont des modèles de recherche expérimentaux, réservés à l’usage personnel selon leurs conditions. Ils ne couvrent pas universellement les IA récentes.")
    if input("Accepter le téléchargement ? [o/N] ").strip().lower()!="o":return 0
    if shutil.disk_usage(ROOT).free< (8 if choice=="4" else 5)*1024**3:print("Espace disque insuffisant.");return 1
    env=ROOT/".venv";exe=env/"Scripts"/"python.exe" if os.name=="nt" else env/"bin"/"python"
    if not exe.exists():subprocess.check_call([sys.executable,"-m","venv",str(env)])
    subprocess.check_call([str(exe),"-m","pip","install","--upgrade","pip"])
    subprocess.check_call([str(exe),"-m","pip","install","--index-url","https://download.pytorch.org/whl/cpu","torch"])
    subprocess.check_call([str(exe),"-m","pip","install","transformers>=4.48,<5","sentencepiece","protobuf","safetensors"])
    for kind in (["camemberta","xlm","semantic"] if choice=="4" else [{"1":"camemberta","2":"xlm","3":"semantic"}[choice]]):
        subprocess.check_call([str(exe),str(ROOT/"telecharger-modeles-v7.py"),kind])
    print("Installation terminée. Lancez DEMARRER-CAP.cmd.");return 0
if __name__=="__main__":
    try:sys.exit(main())
    except (OSError,subprocess.CalledProcessError,KeyboardInterrupt):print("Installation interrompue. Vérifiez la connexion, la version de Python et l’espace disque, puis relancez.");sys.exit(1)
