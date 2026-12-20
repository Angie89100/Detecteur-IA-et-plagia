#!/usr/bin/env python3
import os, sys, getpass, warnings, importlib.util, threading, webbrowser, subprocess, shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def secret(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter('error',getpass.GetPassWarning)
        try:return getpass.getpass(prompt).strip()
        except getpass.GetPassWarning: print('Saisie masquée indisponible ; relancez dans une console Windows.');return ''

def main():
    for key in ('CAP_WEB_PROVIDER','TAVILY_API_KEY','EXA_API_KEY'):os.environ.pop(key,None)
    spec=importlib.util.spec_from_file_location('cap',ROOT/'serveur-cap-authenticite.py'); cap=importlib.util.module_from_spec(spec);spec.loader.exec_module(cap)
    print('\nCAP-AUTHENTICITÉ V7 EXPERT — MODE GRATUIT\n')
    print('1. Tavily : compte gratuit, 1 000 crédits par mois, sans carte bancaire.\n2. Exa : compte Starter gratuit, crédits mensuels, sans carte bancaire.\n3. SearXNG : sans compte, si déjà installé localement sur le port 8080.\n4. Sans clé Web : analyse locale, HAL et Crossref disponibles sur demande.\n')
    choice=input('Choisissez 1, 2, 3 ou 4 [4] : ').strip() or '4'
    if choice in ('1','2'):
        name,env,url=('tavily','TAVILY_API_KEY','https://app.tavily.com/') if choice=='1' else ('exa','EXA_API_KEY','https://dashboard.exa.ai/')
        print('Créez un compte GRATUIT, sans carte bancaire : '+url)
        print('N’utilisez pas de clé rattachée à une offre payante. CAP ne peut pas vérifier votre abonnement.')
        if input('Ouvrir cette page ? [o/N] ').strip().lower()=='o':webbrowser.open(url)
        key=secret('Collez votre clé gratuite (saisie masquée, Entrée = hors ligne) : ')
        if key and input('Confirmez-vous que cette clé est uniquement liée à une offre gratuite sans moyen de paiement ? [o/N] ').strip().lower()=='o':
            os.environ[env]=key;os.environ['CAP_WEB_PROVIDER']=name
    elif choice=='3':os.environ['CAP_WEB_PROVIDER']='searxng'
    if cap.config()['web'] and input('Vérifier le moteur sur une requête publique (1 recherche, sans document) ? [o/N] ').strip().lower()=='o':
        try:
            result=cap.web_search(['Développement durable Nations unies objectifs']);print('Recherche test réussie :',len(result['sources']),'source(s).')
        except cap.ServiceError as e:
            print('Test impossible :',e);os.environ.pop('CAP_WEB_PROVIDER',None)
    print('IA locale expérimentale :', 'installée, chargement au premier calcul' if cap.config()['ai'] else 'non installée (INSTALLER-IA.cmd)')
    print('Web :',cap.config()['webProvider'] or 'sans moteur Web ; HAL/Crossref disponibles')
    print('XLM-R :', 'installé' if cap.config()['xlm'] else 'non installé')
    print('MiniLM sémantique :', 'installé' if cap.config()['semantic'] else 'non installé')
    lt_proc=None
    # Optional: launch an installed stand-alone LanguageTool server, never a cloud service.
    lt_root=ROOT/'LanguageTool'
    jars=list(lt_root.glob('**/languagetool-server.jar')) if lt_root.is_dir() else []
    if jars and shutil.which('java'):
        jar=jars[0]
        if input('Démarrer aussi LanguageTool installé localement ? [o/N] ').strip().lower()=='o':
            lt_proc=subprocess.Popen(['java','-cp',str(jar),'org.languagetool.server.HTTPServer','--port','8081'],cwd=jar.parent)
    address='http://127.0.0.1:8765/'
    try:
        httpd=cap.ThreadingHTTPServer(('127.0.0.1',cap.PORT),cap.App)
    except OSError:
        if lt_proc:lt_proc.terminate()
        print('Port 8765 occupé. Fermez CAP-Authenticité précédent (Ctrl+C), puis relancez.');return 1
    print('Ouvrez '+address+' — gardez cette fenêtre ouverte. Ctrl+C pour arrêter.')
    threading.Timer(.35,lambda:webbrowser.open(address)).start()
    try:httpd.serve_forever()
    except KeyboardInterrupt:print('\nServeur arrêté.')
    finally:
        httpd.server_close()
        if lt_proc:lt_proc.terminate()
        for key in ('CAP_WEB_PROVIDER','TAVILY_API_KEY','EXA_API_KEY'):os.environ.pop(key,None)
    return 0

if __name__=='__main__':
    try:sys.exit(main())
    except (KeyboardInterrupt,EOFError):sys.exit(1)
