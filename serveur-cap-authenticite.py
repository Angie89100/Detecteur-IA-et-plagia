#!/usr/bin/env python3
"""CAP-Authenticité v2 — optional local API bridge, Python 3.10+ standard library only."""
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

ROOT = Path(__file__).resolve().parent
PORT = 8765
MAX_BODY = 600_000
_TOKEN = {"value": "", "until": 0.0}
_TOKEN_LOCK = Lock()
_SEARCH_LOCK = Lock()
_AI_LOCK = Lock()

class ServiceError(Exception):
    pass

def config():
    return {
        "ai": bool(os.getenv("COPYLEAKS_EMAIL") and os.getenv("COPYLEAKS_API_KEY")),
        "web": bool(os.getenv("BRAVE_SEARCH_API_KEY")),
    }

def request_json(url, payload=None, headers=None, timeout=35):
    req = urllib.request.Request(
        url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None,
        headers={"Accept": "application/json", **({"Content-Type": "application/json"} if payload is not None else {}), **(headers or {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024:
                raise ServiceError("Réponse externe trop volumineuse.")
            return json.loads(raw)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            message = "Authentification ou autorisation refusée ; vérifiez la clé et votre compte."
        elif e.code == 429:
            message = "Limite du prestataire atteinte ; réessayez plus tard."
        elif e.code == 402:
            message = "Crédits insuffisants ou offre non activée."
        else:
            message = f"Le prestataire a renvoyé le code HTTP {e.code}."
        raise ServiceError(message) from None
    except (urllib.error.URLError, TimeoutError, ValueError):
        raise ServiceError("Le prestataire est inaccessible ou sa réponse est invalide.") from None

def copyleaks_token():
    with _TOKEN_LOCK:
        if _TOKEN["value"] and _TOKEN["until"] > time.monotonic():
            return _TOKEN["value"]
        data = request_json(
            "https://id.copyleaks.com/v3/account/login/api",
            {"email": os.getenv("COPYLEAKS_EMAIL"), "key": os.getenv("COPYLEAKS_API_KEY")},
        )
        token = data.get("access_token") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token:
            raise ServiceError("Aucun jeton d'accès Copyleaks reçu.")
        _TOKEN.update(value=token, until=time.monotonic() + 3600)
        return token

def ai_detect(text):
    if not config()["ai"]:
        raise ServiceError("Copyleaks n'est pas configuré.")
    if not isinstance(text, str) or not (255 <= len(text) <= 100_000):
        raise ServiceError("Le texte doit contenir 255 à 100 000 caractères.")
    if not _AI_LOCK.acquire(blocking=False):
        raise ServiceError("Une autre analyse IA est déjà en cours.")
    try:
        token = copyleaks_token()
        scan_id = uuid.uuid4().hex
        result = request_json(
            f"https://api.copyleaks.com/v2/writer-detector/{scan_id}/check",
            {"text": text, "sandbox": False, "language": "fr", "explain": True},
            {"Authorization": f"Bearer {token}"},
            timeout=90,
        )
        if not isinstance(result, dict):
            raise ServiceError("Réponse Copyleaks inattendue.")
        summary = result.get("summary", {})
        share = summary.get("ai") if isinstance(summary, dict) else None
        if isinstance(share, bool) or not isinstance(share, (int, float)) or not 0 <= share <= 1:
            raise ServiceError("Aucun score IA valide renvoyé ; aucun chiffre inventé.")
        ranges = []
        # The provider describes these as character offsets. Browser rendering validates bounds.
        # For typical French/BMP texts Python and JavaScript indices agree; omit ranges if
        # non-BMP characters make the offset unit ambiguous, rather than mislabeling text.
        if all(ord(c) <= 0xffff for c in text):
            for section in result.get("results") or []:
                if not isinstance(section, dict) or section.get("classification") != 2:
                    continue
                for match in section.get("matches") or []:
                    if not isinstance(match, dict):
                        continue
                    chars = (match.get("text") or {}).get("chars") or {}
                    starts, lengths = chars.get("starts", []), chars.get("lengths", [])
                    for start, length in zip(starts, lengths):
                        if type(start) is int and type(length) is int and 0 <= start < start + length <= len(text):
                            ranges.append({"start": start, "end": start + length})
        return {"share": share, "ranges": ranges[:10000], "modelVersion": str(result.get("modelVersion") or "")}
    finally:
        _AI_LOCK.release()

def plain_snippet(value):
    if not isinstance(value, str):
        return ""
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", value)).split())[:2500]

def web_search(queries):
    if not config()["web"]:
        raise ServiceError("Brave Search n'est pas configuré.")
    if not isinstance(queries, list) or not 1 <= len(queries) <= 4 or any(not isinstance(q, str) or not q.strip() or len(q) > 220 for q in queries):
        raise ServiceError("Il faut entre 1 et 4 requêtes de 220 caractères au maximum.")
    if not _SEARCH_LOCK.acquire(blocking=False):
        raise ServiceError("Une autre recherche est déjà en cours.")
    try:
        found = {}
        completed = 0
        for query in queries:
            params = urllib.parse.urlencode({"q": '"' + query.replace('"', '') + '"', "count": 5, "country": "FR", "search_lang": "fr", "text_decorations": "false"})
            try:
                result = request_json("https://api.search.brave.com/res/v1/web/search?" + params, headers={"X-Subscription-Token": os.environ["BRAVE_SEARCH_API_KEY"]})
            except ServiceError:
                if completed == 0:
                    raise
                break
            if not isinstance(result, dict):
                if completed == 0:
                    raise ServiceError("Réponse de recherche non valide.")
                break
            completed += 1
            for item in (result.get("web") or {}).get("results", [])[:5]:
                if not isinstance(item, dict):
                    continue
                url = item.get("url")
                if not isinstance(url, str) or len(url)>2500 or urllib.parse.urlparse(url).scheme not in ("http", "https"):
                    continue
                chunks = [plain_snippet(item.get("description"))] + [plain_snippet(x) for x in (item.get("extra_snippets") or [])[:5]]
                chunks = [x for x in chunks if x]
                if not chunks:
                    continue
                entry = found.setdefault(url, {"url": url, "name": plain_snippet(item.get("title"))[:200] or url, "chunks": []})
                for chunk in chunks:
                    if chunk not in entry["chunks"]:
                        entry["chunks"].append(chunk)
            if completed < len(queries):
                time.sleep(1.1) # avoid bursting requests against limited plans
        return {"completed": completed, "sources": [{"url": x["url"], "name": x["name"], "text": "\n[Extrait distinct]\n".join(x["chunks"])} for x in found.values()]}
    finally:
        _SEARCH_LOCK.release()

def grammar_check(text):
    """Use only the user's separately installed local LanguageTool server."""
    if not isinstance(text, str) or not 1 <= len(text) <= 15000:
        raise ServiceError("Le bloc de correction doit contenir 1 à 15 000 caractères.")
    body = urllib.parse.urlencode({"language": "fr", "text": text}).encode("utf-8")
    req = urllib.request.Request("http://127.0.0.1:8081/v2/check", data=body,
        headers={"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"})
    try:
        # Never route a document through a proxy or allow a TLS redirect to an external site.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(req, timeout=60) as response:
            raw = response.read(4 * 1024 * 1024 + 1)
            if len(raw) > 4 * 1024 * 1024:
                raise ServiceError("Réponse LanguageTool trop volumineuse.")
            result = json.loads(raw)
    except (urllib.error.URLError, TimeoutError, ValueError):
        raise ServiceError("LanguageTool local indisponible sur 127.0.0.1:8081. Consultez le guide d'installation.") from None
    if not isinstance(result, dict) or not isinstance(result.get("matches"), list):
        raise ServiceError("Réponse LanguageTool sans liste de corrections.")
    edits = []
    units = len(text.encode("utf-16-le")) // 2
    for m in result["matches"]:
        if not isinstance(m, dict):
            continue
        offset, length = m.get("offset"), m.get("length")
        vals = [r.get("value") for r in (m.get("replacements") or []) if isinstance(r, dict) and isinstance(r.get("value"), str)]
        if type(offset) is int and type(length) is int and 0 <= offset <= offset + length <= units and vals:
            edits.append({"start": offset, "end": offset+length, "after": vals[0], "why": str(m.get("message") or "Suggestion linguistique"), "alternatives": vals[:5]})
    return {"edits": edits[:5000]}

class App(BaseHTTPRequestHandler):
    server_version = "CAP-Authenticite/2"
    def log_message(self, fmt, *args):
        # Do not log request content, query fragments, provider credentials or responses.
        pass
    def authorized_host(self):
        return self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
    def send_data(self, code, body, content_type="application/json; charset=utf-8"):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if not self.authorized_host():
            self.send_data(403, {"error":"Accès local uniquement."})
        elif self.path in ("/", "/CAP-Authenticite.html"):
            try:
                self.send_data(200, (ROOT / "CAP-Authenticite.html").read_bytes(), "text/html; charset=utf-8")
            except FileNotFoundError:
                self.send_data(404, {"error":"Fichier HTML manquant dans le dossier du serveur."})
        elif self.path == "/api/status":
            self.send_data(200, config())
        else:
            self.send_data(404, {"error":"Ressource introuvable."})
    def do_POST(self):
        origin = self.headers.get("Origin")
        if not self.authorized_host() or origin not in (None, f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}") or self.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):
            self.send_data(403, {"error":"Requête externe refusée."})
            return
        if self.path not in ("/api/ai", "/api/search", "/api/grammar"):
            self.send_data(404, {"error":"Ressource introuvable."})
            return
        try:
            if self.headers.get("Content-Type","").split(";")[0].strip().lower() != "application/json":
                raise ServiceError("Contenu JSON requis.")
            length = int(self.headers.get("Content-Length","0"))
            if not 0 < length <= MAX_BODY:
                raise ServiceError("Requête trop volumineuse ou vide.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ServiceError("Format JSON invalide.")
            result = ai_detect(data.get("text")) if self.path == "/api/ai" else grammar_check(data.get("text")) if self.path == "/api/grammar" else web_search(data.get("queries"))
            self.send_data(200, result)
        except (ServiceError, ValueError) as e:
            self.send_data(400, {"error": str(e) if isinstance(e, ServiceError) else "Requête JSON invalide."})
        except Exception:
            self.send_data(502, {"error":"Réponse inattendue du service. Aucun résultat n'a été calculé."})

if __name__ == "__main__":
    print(f"CAP-Authenticité écoute uniquement sur http://127.0.0.1:{PORT}")
    print("Copyleaks configuré :", "oui" if config()["ai"] else "non")
    print("Brave Search configuré :", "oui" if config()["web"] else "non")
    print("Appuyez sur Ctrl+C pour arrêter.")
    ThreadingHTTPServer(("127.0.0.1", PORT), App).serve_forever()
