#!/usr/bin/env python3
"""Assistant local de connexion CAP-Authenticité. Bibliothèque standard Python 3.10+."""
import getpass
import importlib.util
import os
from pathlib import Path
import sys
import threading
import warnings
import webbrowser

ROOT = Path(__file__).resolve().parent
ENV_KEYS = ("COPYLEAKS_EMAIL", "COPYLEAKS_API_KEY", "BRAVE_SEARCH_API_KEY")
BRAVE_HELP = "https://api-dashboard.search.brave.com/documentation/quickstart"
COPYLEAKS_HELP = "https://docs.copyleaks.com/get-started/quickstart/"

def load_server():
    spec = importlib.util.spec_from_file_location("cap_serveur_local", ROOT / "serveur-cap-authenticite.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def ask_yes(prompt, default=False):
    while True:
        answer = input(prompt + (" [O/n] " if default else " [o/N] ")).strip().casefold()
        if not answer:
            return default
        if answer in {"o", "oui", "y", "yes"}:
            return True
        if answer in {"n", "non", "no"}:
            return False
        print("Répondez o ou n.")

def ask_secret(label):
    # Refuse the fallback that would echo a key in a non-interactive terminal.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(label).strip()
        except getpass.GetPassWarning:
            print("Impossible de masquer la saisie dans ce terminal. Lancez le fichier .cmd dans Windows.")
            return ""

def verify_copyleaks(server):
    """Authenticate and read wallet only; no document and no paid AI scan."""
    token = server.copyleaks_token()
    result = server.request_json(
        "https://api.copyleaks.com/v2/writer-detector/credits",
        headers={"Authorization": "Bearer " + token},
    )
    credits = result.get("credits") if isinstance(result, dict) else None
    if isinstance(credits, bool) or not isinstance(credits, (int, float)) or credits < 0:
        raise server.ServiceError("Solde de crédits absent ou non reconnu.")
    return credits

def verify_brave(server):
    """Exactly one public non-personal search; called only after confirmation."""
    result = server.web_search(["développement durable objectifs ONU"])
    if not isinstance(result, dict) or result.get("completed") != 1:
        raise server.ServiceError("La recherche de test n'a pas été confirmée.")
    return len(result.get("sources") or [])

def clear_copyleaks(server):
    os.environ.pop("COPYLEAKS_EMAIL", None)
    os.environ.pop("COPYLEAKS_API_KEY", None)
    server._TOKEN.update(value="", until=0.0)

def configure_copyleaks(server):
    initial = server.config()["ai"]
    if not ask_yes("Activer le détecteur IA Copyleaks ?", initial):
        clear_copyleaks(server)
        print("Copyleaks : désactivé.")
        return
    if not initial or ask_yes("Remplacer les identifiants déjà présents dans cette session ?"):
        clear_copyleaks(server)
        print("Obtenez une clé API depuis votre compte Copyleaks : " + COPYLEAKS_HELP)
        email = input("Adresse e-mail du compte Copyleaks (Entrée pour ignorer) : ").strip()
        if not email:
            print("Copyleaks : non configuré.")
            return
        key = ask_secret("Clé API Copyleaks (saisie masquée ; Entrée pour ignorer) : ")
        if not key:
            print("Copyleaks : non configuré.")
            return
        os.environ["COPYLEAKS_EMAIL"] = email
        os.environ["COPYLEAKS_API_KEY"] = key
    try:
        credits = verify_copyleaks(server)
        print(f"Copyleaks : authentification et lecture du solde réussies ({credits:g} crédit(s) disponible(s)).")
        if credits < 1:
            print("Aucun crédit pour une analyse réelle. Activez les crédits auprès du fournisseur, puis relancez cet assistant.")
            clear_copyleaks(server)
        else:
            print("Aucun document envoyé pour ce contrôle. Un scan réel consommera des crédits selon votre offre.")
    except server.ServiceError as err:
        print("Copyleaks : contrôle impossible — " + str(err))
        print("Le détecteur est désactivé pour cette session ; vérifiez votre compte puis relancez l'assistant.")
        clear_copyleaks(server)

def configure_brave(server):
    initial = server.config()["web"]
    if not ask_yes("Activer la recherche Internet Brave Search ?", initial):
        os.environ.pop("BRAVE_SEARCH_API_KEY", None)
        print("Brave Search : désactivé.")
        return
    if not initial or ask_yes("Remplacer la clé déjà présente dans cette session ?"):
        os.environ.pop("BRAVE_SEARCH_API_KEY", None)
        print("Obtenez une clé API depuis votre compte Brave Search : " + BRAVE_HELP)
        key = ask_secret("Clé API Brave Search (saisie masquée ; Entrée pour ignorer) : ")
        if not key:
            print("Brave Search : non configuré.")
            return
        os.environ["BRAVE_SEARCH_API_KEY"] = key
    if ask_yes("Faire UNE recherche publique de test (consomme une requête de votre offre) ?"):
        try:
            number = verify_brave(server)
            print(f"Brave Search : requête réussie, {number} extrait(s) de source reçu(s).")
        except server.ServiceError as err:
            print("Brave Search : test impossible — " + str(err))
            print("La recherche est désactivée pour cette session ; vérifiez la clé puis relancez.")
            os.environ.pop("BRAVE_SEARCH_API_KEY", None)
    else:
        print("Brave Search : clé fournie, connexion non vérifiée. Le premier clic sur Recherche automatique lancera les requêtes de votre document.")

def main():
    if sys.version_info < (3, 10):
        print("Installez Python 3.10 ou plus récent depuis https://www.python.org/downloads/windows/")
        return 1
    if not (ROOT / "CAP-Authenticite.html").is_file() or not (ROOT / "serveur-cap-authenticite.py").is_file():
        print("Extrayez tous les fichiers du pack ZIP dans le même dossier.")
        return 1
    server = load_server()
    print("\n" + "=" * 62)
    print(" CAP-AUTHENTICITÉ — ASSISTANT DE CONNEXION LOCAL")
    print("=" * 62)
    print("Les clés seront saisies sans affichage et conservées uniquement")
    print("dans ce processus. Elles ne seront ni écrites dans un fichier,")
    print("ni envoyées au navigateur. Aucun abonnement n'est créé ici.\n")
    try:
        configure_brave(server)
        print()
        configure_copyleaks(server)
        print("\n--- ÉTAT DE LA CONFIGURATION ---")
        print("Recherche Internet : " + ("clé activée" if server.config()["web"] else "non activée"))
        print("Détection IA externe : " + ("clé activée" if server.config()["ai"] else "non activée"))
        print("Analyse locale : disponible")
        address = f"http://127.0.0.1:{server.PORT}/"
        try:
            httpd = server.ThreadingHTTPServer(("127.0.0.1", server.PORT), server.App)
        except OSError:
            print(f"Le port {server.PORT} est occupé. Fermez l'ancienne fenêtre du serveur CAP-Authenticité, puis relancez ce fichier.")
            return 1
        print("\nOuvrez cette adresse dans votre navigateur : " + address)
        print("Laissez cette fenêtre ouverte pendant l'utilisation.")
        print("Pour arrêter : Ctrl+C. Vos clés ne sont pas sauvegardées.")
        print("Sauf accord explicite dans CAP-Authenticité, aucun document n'est soumis à un service externe.")
        threading.Timer(0.35, lambda: webbrowser.open(address)).start()
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nServeur arrêté.")
        finally:
            httpd.server_close()
        return 0
    except (KeyboardInterrupt, EOFError):
        print("\nConfiguration annulée.")
        return 1
    finally:
        for name in ENV_KEYS:
            os.environ.pop(name, None)
        server._TOKEN.update(value="", until=0.0)

if __name__ == "__main__":
    raise SystemExit(main())
