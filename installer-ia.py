#!/usr/bin/env python3
"""One-time model setup with explicit opt-in; no user document is involved."""
from pathlib import Path
import os, sys, shutil, subprocess, json
ROOT=Path(__file__).resolve().parent
REPO='almanach/camemberta-chatgptdetect-noisy'
REV='0978fca'

def main():
    print('Installation du modèle de recherche ALMAnaCH (Inria), usage expérimental personnel seulement.')
    print('Téléchargement de Python/PyTorch/Transformers et du modèle : plusieurs Go peuvent être nécessaires. Aucune carte bancaire, aucun service IA cloud.')
    print('Le modèle français date de 2023 ; performances hors de son corpus non garanties. Pas de preuve de fraude.')
    print('Source : https://huggingface.co/'+REPO)
    if input('Accepter le téléchargement et installer ? [o/N] ').strip().lower()!='o':return 0
    if shutil.disk_usage(ROOT).free<5*1024**3:print('Prévoyez au moins 5 Go libres.');return 1
    env=ROOT/'.venv'; exe=env/'Scripts'/'python.exe' if os.name=='nt' else env/'bin'/'python'
    subprocess.check_call([sys.executable,'-m','venv',str(env)])
    subprocess.check_call([str(exe),'-m','pip','install','--upgrade','pip'])
    subprocess.check_call([str(exe),'-m','pip','install','--index-url','https://download.pytorch.org/whl/cpu','torch'])
    subprocess.check_call([str(exe),'-m','pip','install','transformers>=4.48,<5','sentencepiece','protobuf','safetensors'])
    subprocess.check_call([str(exe),str(ROOT/'telecharger-modele.py')])
    print('Installation terminée. Lancez DEMARRER-CAP.cmd.');return 0
if __name__=='__main__':
    try:sys.exit(main())
    except (subprocess.CalledProcessError, OSError):print('Installation incomplète. Vérifiez Internet, Python 64 bits et l’espace disque, puis relancez.');sys.exit(1)
