#!/usr/bin/env python3
"""CAP-Authenticité V7 — recherche facultative et analyse IA expérimentale locale."""
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import math
import importlib.util
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

ROOT = Path(__file__).resolve().parent
PORT = 8765
MAX_BODY = 8_000_000
_SEARCH_LOCK = Lock()
_AI_LOCK = Lock()

class ServiceError(Exception):
    pass

MODEL_DIR = ROOT / "modeles" / "camemberta"
MODEL_NAME = "ALMAnaCH CamemBERTa (Inria, expérimental)"
AI_THRESHOLD = .90
_MODEL = None

def config():
    web_provider = os.getenv("CAP_WEB_PROVIDER", "")
    available = {"tavily": bool(os.getenv("TAVILY_API_KEY")), "exa": bool(os.getenv("EXA_API_KEY")), "searxng": True}
    ai_ready = (MODEL_DIR / "model.safetensors").is_file() and (MODEL_DIR / "config.json").is_file() and (MODEL_DIR / "tokenizer.json").is_file() and all(importlib.util.find_spec(m) is not None for m in ("torch", "transformers", "sentencepiece"))
    return {"ai": ai_ready, "web": available.get(web_provider, False), "webProvider": web_provider if available.get(web_provider, False) else "", "aiModel": MODEL_NAME, "xlm":model_present(MODEL_XLM), "semantic":model_present(MODEL_SEM), "academic":True, "extract":web_provider=="tavily" and available.get("tavily",False)}

def request_json(url, payload=None, headers=None, timeout=35):
    req = urllib.request.Request(
        url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None,
        headers={"Accept": "application/json", **({"Content-Type": "application/json"} if payload is not None else {}), **(headers or {})},
    )
    try:
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs): return None
        handlers = [NoRedirect()]
        if urllib.parse.urlparse(url).hostname == "127.0.0.1": handlers.append(urllib.request.ProxyHandler({}))
        with urllib.request.build_opener(*handlers).open(req, timeout=timeout) as response:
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

def word_spans(text):
    return list(re.finditer(r"[^\W_]+(?:[’'\-][^\W_]+)*", text, re.UNICODE))

def ai_windows(text, tokenizer):
    words = word_spans(text)
    if len(words) < 70:
        raise ServiceError("Le modèle expérimental exige au moins 70 mots en français.")
    # Windows of about 140 words; distribute the remainder to avoid tiny last windows.
    count = max(1, math.ceil(len(words) / 140))
    size = math.ceil(len(words) / count)
    def split(lo, hi):
        start = words[lo].start(); end = words[hi-1].end()
        block = text[start:end]
        if len(tokenizer.encode(block, add_special_tokens=True, truncation=False)) <= 512:
            yield (start, end, hi-lo, block)
        elif hi-lo > 1:
            mid = (lo+hi)//2
            yield from split(lo, mid); yield from split(mid, hi)
        else:
            raise ServiceError("Un mot est trop long pour le modèle ; analyse non effectuée.")
    for lo in range(0, len(words), size):
        yield from split(lo, min(len(words),lo+size))

def get_model():
    global _MODEL
    if _MODEL is None:
        _EXPERT_MODELS.clear()
        # Only approved local files. No inference API, network or remote repository code.
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        import torch
        from transformers import AutoTokenizer, AutoModelForSequenceClassification
        tokenizer = AutoTokenizer.from_pretrained(str(MODEL_DIR), local_files_only=True, trust_remote_code=False)
        model = AutoModelForSequenceClassification.from_pretrained(str(MODEL_DIR), local_files_only=True, trust_remote_code=False, use_safetensors=True)
        if model.config.num_labels != 2 or model.config.id2label != {0: "HUMAN", 1: "CHATGPT"}:
            raise ServiceError("Classes du modèle non reconnues ; aucun résultat affiché.")
        model.eval()
        _MODEL = torch, tokenizer, model
    return _MODEL

def ai_detect(text):
    if not config()["ai"]:
        raise ServiceError("Modèle IA local non installé : utilisez INSTALLER-IA.cmd et relancez CAP.")
    if not isinstance(text, str) or not 1 <= len(text) <= 480_000:
        raise ServiceError("Longueur du texte non prise en charge.")
    if not _AI_LOCK.acquire(blocking=False):
        raise ServiceError("Une autre analyse IA est déjà en cours.")
    try:
        torch, tokenizer, model = get_model()
        ranges = []; total = flagged = 0; blocks = 0
        for start,end,n,block in ai_windows(text, tokenizer):
            tensors = tokenizer(block, return_tensors="pt", truncation=False)
            with torch.inference_mode():
                score = torch.softmax(model(**tensors).logits, dim=-1)[0,1].item()
            if not math.isfinite(score) or not 0 <= score <= 1:
                raise ServiceError("Score non valide ; analyse interrompue.")
            blocks += 1; total += n
            if score >= AI_THRESHOLD:
                flagged += n
                # Offset units MUST be UTF-16 for JavaScript, including emoji.
                a = len(text[:start].encode("utf-16-le"))//2
                b = len(text[:end].encode("utf-16-le"))//2
                ranges.append({"start":a,"end":b,"score":round(score,4)})
        return {"share":flagged/total,"ranges":ranges,"modelVersion":MODEL_NAME,"words":total,"blocks":blocks,"threshold":AI_THRESHOLD}
    except (ImportError, OSError, RuntimeError) as err:
        raise ServiceError("Le modèle local ne peut pas être chargé ou calculé. Vérifiez l’installation et la mémoire disponible.") from None
    finally:
        _AI_LOCK.release()

def plain_snippet(value):
    if not isinstance(value, str):
        return ""
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", value)).split())[:2500]

def search_results(provider, query):
    quoted = '"' + query.replace('"','') + '"'
    if provider == "tavily":
        data = request_json("https://api.tavily.com/search", {"query":quoted,"search_depth":"basic","auto_parameters":False,"exact_match":True,"max_results":5,"include_answer":False,"include_raw_content":False,"include_images":False}, {"Authorization":"Bearer "+os.environ["TAVILY_API_KEY"]})
        if not isinstance(data,dict) or not isinstance(data.get("results"),list): raise ServiceError("Réponse Tavily non valide.")
        return [(i.get("url"),i.get("title"),[i.get("content")]) for i in data["results"][:5] if isinstance(i,dict)]
    if provider == "exa":
        data = request_json("https://api.exa.ai/search", {"query":quoted,"type":"lite","numResults":5,"contents":{"highlights":True}}, {"x-api-key":os.environ["EXA_API_KEY"]})
        if not isinstance(data,dict) or not isinstance(data.get("results"),list): raise ServiceError("Réponse Exa non valide.")
        return [(i.get("url"),i.get("title"),(i.get("highlights") or [])[:5]) for i in data["results"][:5] if isinstance(i,dict)]
    if provider == "searxng":
        params = urllib.parse.urlencode({"q":quoted,"format":"json","language":"fr","categories":"general"})
        data = request_json("http://127.0.0.1:8080/search?"+params)
        if not isinstance(data,dict) or not isinstance(data.get("results"),list): raise ServiceError("Réponse SearXNG non valide (vérifiez format JSON).")
        if not data["results"] and data.get("unresponsive_engines"): raise ServiceError("Moteurs SearXNG indisponibles ou bloqués.")
        return [(i.get("url"),i.get("title"),[i.get("content")]) for i in data["results"][:5] if isinstance(i,dict)]
    raise ServiceError("Aucun moteur gratuit configuré.")

def web_search(queries):
    provider = config()["webProvider"]
    if not provider: raise ServiceError("Aucun moteur gratuit configuré. Relancez CAP et choisissez un moteur.")
    if not isinstance(queries,list) or not 1<=len(queries)<=4 or any(not isinstance(q,str) or not q.strip() or len(q)>220 for q in queries):
        raise ServiceError("Il faut entre 1 et 4 requêtes de 220 caractères au maximum.")
    if not _SEARCH_LOCK.acquire(blocking=False): raise ServiceError("Une recherche est déjà en cours.")
    try:
        found={}; completed=0; warning=""
        for query in queries:
            try:
                items=search_results(provider,query)
            except ServiceError as e:
                if not completed: raise
                warning=str(e); break
            completed+=1
            for url,title,chunks in items:
                if not isinstance(url,str) or len(url)>2500 or urllib.parse.urlparse(url).scheme not in ("http","https"): continue
                if not isinstance(chunks,list): continue
                chunks=[plain_snippet(x) for x in chunks]; chunks=[x for x in chunks if x]
                if not chunks: continue
                entry=found.setdefault(url,{"url":url,"name":plain_snippet(title)[:200] or url,"chunks":[]})
                for chunk in chunks:
                    if chunk not in entry["chunks"]:entry["chunks"].append(chunk)
            if completed<len(queries):time.sleep(1.1)
        return {"provider":provider,"completed":completed,"warning":warning,"sources":[{"url":x["url"],"name":x["name"],"text":"\n[Extrait distinct]\n".join(x["chunks"])} for x in found.values()]}
    finally:_SEARCH_LOCK.release()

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

# V7: additional local models and bounded online source retrieval.
MODEL_XLM = ROOT / "modeles" / "xlmr"
MODEL_SEM = ROOT / "modeles" / "minilm"
_EXPERT_MODELS = {}
_SEM_LOCK = Lock()

def model_present(folder):
    return all((folder/n).is_file() for n in ('model.safetensors','config.json','tokenizer.json')) and all(importlib.util.find_spec(m) is not None for m in ('torch','transformers','sentencepiece'))

def get_extra_model(kind):
    global _MODEL
    if kind in _EXPERT_MODELS:return _EXPERT_MODELS[kind]
    _MODEL=None;_EXPERT_MODELS.clear()
    folder = MODEL_XLM if kind=='xlm' else MODEL_SEM
    if not model_present(folder):raise ServiceError('Modèle optionnel absent. Lancez INSTALLER-MODELES-V7.cmd.')
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1')
    import torch
    from transformers import AutoTokenizer, AutoModel, AutoModelForSequenceClassification
    tok=AutoTokenizer.from_pretrained(str(folder),local_files_only=True,trust_remote_code=False)
    model=(AutoModelForSequenceClassification if kind=='xlm' else AutoModel).from_pretrained(str(folder),local_files_only=True,trust_remote_code=False,use_safetensors=True)
    if kind=='xlm' and (model.config.num_labels!=2 or model.config.id2label!={0:'HUMAN',1:'CHATGPT'}):raise ServiceError('Classes XLM-R non reconnues.')
    model.eval();_EXPERT_MODELS[kind]=(torch,tok,model);return _EXPERT_MODELS[kind]

def ai_xlm(text):
    if not isinstance(text,str) or not 1<=len(text)<=480000:raise ServiceError('Longueur de texte non prise en charge.')
    if not _AI_LOCK.acquire(blocking=False):raise ServiceError('Un calcul IA est déjà en cours.')
    try:
        torch,tok,model=get_extra_model('xlm');ranges=[];total=flagged=blocks=0
        for start,end,n,block in ai_windows(text,tok):
            tensors=tok(block,return_tensors='pt',truncation=False)
            with torch.inference_mode():score=torch.softmax(model(**tensors).logits,dim=-1)[0,1].item()
            if not math.isfinite(score) or not 0<=score<=1:raise ServiceError('Score non valide.')
            blocks+=1;total+=n
            if score>=AI_THRESHOLD:
                flagged+=n;ranges.append({'start':utf16_index(text,start),'end':utf16_index(text,end),'score':round(score,4)})
        return {'share':flagged/total,'ranges':ranges,'modelVersion':'ALMAnaCH XLM-R (FR/EN, recherche)','words':total,'blocks':blocks,'threshold':AI_THRESHOLD}
    except (ImportError,OSError,RuntimeError):raise ServiceError('Calcul XLM-R indisponible : vérifiez installation et RAM.') from None
    finally:_AI_LOCK.release()

def utf16_index(s,i):return len(s[:i].encode('utf-16-le'))//2

def sem_blocks(text, tok, limit):
    """Disjoint word windows, balanced; never silently truncate model input."""
    words=word_spans(text);out=[]
    def add(lo,hi):
        if len(out)>=limit or hi-lo<5:return
        start,end=words[lo].start(),words[hi-1].end(); ss=text[start:end]
        if len(tok.encode(ss,add_special_tokens=True,truncation=False))<=128:
            out.append((start,end,hi-lo,ss))
        elif hi-lo>=10:
            mid=(lo+hi)//2;add(lo,mid);add(mid,hi)
    count=max(1,math.ceil(len(words)/32));step=max(1,math.ceil(len(words)/count))
    for lo in range(0,len(words),step):
        if len(out)>=limit:break
        add(lo,min(len(words),lo+step))
    return out,len(words)

def sem_embed(torch,tok,model,texts):
    vecs=[]
    for i in range(0,len(texts),16):
        batch=tok(texts[i:i+16],padding=True,truncation=False,return_tensors='pt')
        with torch.inference_mode():
            hidden=model(**batch).last_hidden_state;mask=batch['attention_mask'].unsqueeze(-1).type_as(hidden)
            v=(hidden*mask).sum(dim=1)/mask.sum(dim=1).clamp(min=1e-9)
            vecs.append(torch.nn.functional.normalize(v,p=2,dim=1).cpu())
    return torch.cat(vecs,dim=0)

def semantic_compare(data):
    text=data.get('text');sources=data.get('sources');threshold=data.get('threshold',.82)
    if not isinstance(text,str) or not 1<=len(text)<=480000 or not isinstance(sources,list) or not 1<=len(sources)<=30 or not isinstance(threshold,(int,float)) or not .70<=threshold<=.95:raise ServiceError('Paramètres sémantiques non valides.')
    if any(not isinstance(s,str) or len(s)>400000 for s in sources) or sum(map(len,sources))>1_500_000:raise ServiceError('Corpus trop important. Comparez par chapitre.')
    if not _SEM_LOCK.acquire(blocking=False):raise ServiceError('Comparaison sémantique déjà en cours.')
    # Only one neural operation at a time; reduce RAM pressure.
    if not _AI_LOCK.acquire(blocking=False):_SEM_LOCK.release();raise ServiceError('Un calcul IA est déjà en cours.')
    try:
        torch,tok,model=get_extra_model('semantic');doc,doc_words=sem_blocks(text,tok,800);sb=[];source_total_words=0
        per_source=max(1,1200//len(sources))
        for si,s in enumerate(sources):
            blocks,wordcount=sem_blocks(s,tok,per_source);source_total_words+=wordcount
            sb.extend((si,*b) for b in blocks)
        if not doc or not sb:raise ServiceError('Il faut des passages suffisamment longs dans les documents.')
        dv=sem_embed(torch,tok,model,[b[3] for b in doc]);sv=sem_embed(torch,tok,model,[b[4] for b in sb]);sim=dv@sv.T;values,indices=sim.max(dim=1)
        matches=[]
        for i,(score,idx) in enumerate(zip(values.tolist(),indices.tolist())):
            if not math.isfinite(score):raise ServiceError('Résultat sémantique non valide.')
            if score>=threshold:
                a,b,n,excerpt=doc[i];si,c,d,m,se=sb[idx]
                matches.append({'start':utf16_index(text,a),'end':utf16_index(text,b),'sourceId':si,'sourceStart':utf16_index(sources[si],c),'sourceEnd':utf16_index(sources[si],d),'score':round(min(1,score),4),'words':n})
        return {'matches':matches,'threshold':threshold,'documentBlocks':len(doc),'documentWords':doc_words,'documentAnalyzedWords':sum(b[2] for b in doc),'sourceAnalyzedWords':sum(b[3] for b in sb),'sourceWords':source_total_words,'sourceBlocks':len(sb),'model':'MiniLM multilingue – 50 langues (similarité sémantique)'}
    except (ImportError,OSError,RuntimeError):raise ServiceError('Calcul MiniLM indisponible : vérifiez installation et RAM.') from None
    finally:_AI_LOCK.release();_SEM_LOCK.release()

# Search query and URL limits; the server only contacts fixed HTTPS APIs, never arbitrary URLs directly.
def valid_queries(queries,n):
    if not isinstance(queries,list) or not 1<=len(queries)<=n or any(not isinstance(q,str) or not q.strip() or len(q)>220 for q in queries):raise ServiceError(f'1 à {n} extraits de 220 caractères maximum.')
    return queries

def valid_source_url(url):
    if not isinstance(url,str) or len(url)>2500:return False
    try:
        u=urllib.parse.urlparse(url);return u.scheme in ('https','http') and bool(u.hostname) and not u.username and not u.password
    except ValueError:return False

def academic_items(provider,q):
    if provider=='crossref':
        p=urllib.parse.urlencode({'query.bibliographic':q,'rows':5,'select':'DOI,title,abstract,URL,author,published'})
        j=request_json('https://api.crossref.org/works?'+p,headers={'User-Agent':'CAP-Authenticite/7 (personal scholarly search)'})
        if not isinstance(j,dict) or not isinstance((j.get('message') or {}).get('items'),list):raise ServiceError('Réponse Crossref invalide.')
        out=[]
        for x in j['message']['items'][:5]:
            titles=x.get('title') or [];title=titles[0] if titles else ''
            url=x.get('URL') or ('https://doi.org/'+str(x.get('DOI') or ''))
            out.append((url,title,[plain_snippet(x.get('abstract'))],{'type':'Résumé Crossref','doi':x.get('DOI','')}))
        return out
    params=urllib.parse.urlencode({'q':'text:"'+q.replace('"','').replace('\\',' ')+'"','fl':'title_s,abstract_s,uri_s,doiId_s','rows':5,'wt':'json'})
    j=request_json('https://api.archives-ouvertes.fr/search/?'+params)
    if not isinstance(j,dict) or not isinstance((j.get('response') or {}).get('docs'),list):raise ServiceError('Réponse HAL invalide.')
    out=[]
    for x in j['response']['docs'][:5]:
        title=x.get('title_s') or [];title=title[0] if isinstance(title,list) and title else str(title)
        abstract=x.get('abstract_s') or [];abstract=abstract if isinstance(abstract,list) else [abstract]
        out.append((x.get('uri_s'),title,abstract,{'type':'Résumé HAL','doi':x.get('doiId_s','')}))
    return out

def expert_search(data):
    mode=data.get('mode');queries=valid_queries(data.get('queries'),24 if mode=='web' else 6)
    provider=config()['webProvider'] if mode=='web' else mode
    if provider not in ('tavily','exa','searxng','hal','crossref'):raise ServiceError('Sélectionnez un moteur gratuit au démarrage ou un index académique.')
    if not _SEARCH_LOCK.acquire(blocking=False):raise ServiceError('Recherche déjà en cours.')
    try:
        results={};completed=0;warning=''
        for q in queries:
            try:
                items=[(*i,{'type':'Extrait web'}) for i in search_results(provider,q)] if mode=='web' else academic_items(provider,q)
            except ServiceError as e:
                if not completed:raise
                warning=str(e);break
            completed+=1
            for url,title,chunks,meta in items:
                if not valid_source_url(url):continue
                if url not in results and len(results)>=60:continue
                item=results.setdefault(url,{'url':url,'name':plain_snippet(title)[:250] or url,'type':meta['type'],'doi':str(meta.get('doi','')),'chunks':[]})
                for c in chunks:
                    p=plain_snippet(c)
                    if p and p not in item['chunks'] and len(item['chunks'])<6:item['chunks'].append(p)
            if completed<len(queries):time.sleep(1.05)
        return {'provider':provider,'completed':completed,'requested':len(queries),'warning':warning,'results':[{**{k:v for k,v in x.items() if k!='chunks'},'text':'\n[Extrait distinct]\n'.join(x['chunks'])} for x in results.values()]}
    finally:_SEARCH_LOCK.release()

def expert_extract(urls):
    if config()['webProvider']!='tavily':raise ServiceError('Extraction de pages : activez le compte gratuit Tavily.')
    if not isinstance(urls,list) or not 1<=len(urls)<=10 or any(not valid_source_url(u) for u in urls):raise ServiceError('Choisissez 1 à 10 URLs publiques.')
    if not _SEARCH_LOCK.acquire(blocking=False):raise ServiceError('Recherche déjà en cours.')
    try:
        j=request_json('https://api.tavily.com/extract',{'urls':urls,'extract_depth':'basic','include_images':False,'format':'text'}, {'Authorization':'Bearer '+os.environ['TAVILY_API_KEY']},timeout=90)
        if not isinstance(j,dict) or not isinstance(j.get('results'),list):raise ServiceError('Réponse d’extraction invalide.')
        out=[]
        for x in j['results']:
            url=x.get('url');raw=x.get('raw_content')
            if url not in urls or not isinstance(raw,str) or not raw.strip():continue
            out.append({'url':url,'text':raw[:60000],'type':'Contenu extrait (limite 60 000 caractères)','truncated':len(raw)>60000})
        return {'results':out,'requested':len(urls),'failed':len(urls)-len(out)}
    finally:_SEARCH_LOCK.release()

def doi_lookup(doi):
    if not isinstance(doi,str) or len(doi)>180 or not re.fullmatch(r'10\.\d{4,9}/[^\s]+',doi,re.I):raise ServiceError('DOI invalide.')
    j=request_json('https://api.crossref.org/works/'+urllib.parse.quote(doi,safe=''),headers={'User-Agent':'CAP-Authenticite/7 (personal DOI check)'})
    m=j.get('message') if isinstance(j,dict) else None
    if not isinstance(m,dict) or str(m.get('DOI','')).casefold()!=doi.casefold():raise ServiceError('Aucune correspondance exacte confirmée.')
    title=(m.get('title') or [''])[0];authors=', '.join(' '.join(str(a.get(k,'')) for k in ('given','family')).strip() for a in (m.get('author') or [])[:8]);return {'doi':m['DOI'],'title':str(title),'authors':authors,'url':'https://doi.org/'+str(m['DOI']),'published':(m.get('published') or {}).get('date-parts',[])}

class App(BaseHTTPRequestHandler):
    server_version = "CAP-Authenticite/7"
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
        if self.path not in ("/api/ai", "/api/search", "/api/grammar", "/api/ai-xlm", "/api/semantic", "/api/expert-search", "/api/extract", "/api/doi"):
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
            result = {"/api/ai":lambda:ai_detect(data.get("text")),"/api/ai-xlm":lambda:ai_xlm(data.get("text")),"/api/grammar":lambda:grammar_check(data.get("text")),"/api/search":lambda:web_search(data.get("queries")),"/api/semantic":lambda:semantic_compare(data),"/api/expert-search":lambda:expert_search(data),"/api/extract":lambda:expert_extract(data.get("urls")),"/api/doi":lambda:doi_lookup(data.get("doi"))}[self.path]()
            self.send_data(200, result)
        except (ServiceError, ValueError) as e:
            self.send_data(400, {"error": str(e) if isinstance(e, ServiceError) else "Requête JSON invalide."})
        except Exception:
            self.send_data(502, {"error":"Réponse inattendue du service. Aucun résultat n'a été calculé."})

if __name__ == "__main__":
    print(f"CAP-Authenticité écoute uniquement sur http://127.0.0.1:{PORT}")
    print("Modèle IA local installé :", "oui" if config()["ai"] else "non")
    print("Recherche gratuite configurée :", "oui" if config()["web"] else "non")
    print("Appuyez sur Ctrl+C pour arrêter.")
    ThreadingHTTPServer(("127.0.0.1", PORT), App).serve_forever()
