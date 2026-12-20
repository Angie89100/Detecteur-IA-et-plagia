from pathlib import Path
import os,sys,importlib.util
os.environ["HF_HUB_DISABLE_TELEMETRY"]="1"
from huggingface_hub import snapshot_download
root=Path(__file__).resolve().parent
models={
 "camemberta":("almanach/camemberta-chatgptdetect-noisy","0978fca","camemberta"),
 "xlm":("almanach/xlmr-chatgptdetect-noisy","e7bc810","xlmr"),
 "semantic":("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2","e8f8c21","minilm")
}
kind=sys.argv[1]
repo,rev,folder=models[kind]
snapshot_download(repo_id=repo,revision=rev,local_dir=root/"modeles"/folder,token=False,allow_patterns=["config.json","model.safetensors","tokenizer.json","tokenizer_config.json","spm.model","sentencepiece.bpe.model","special_tokens_map.json","added_tokens.json","README.md","LICENSE*"])
spec=importlib.util.spec_from_file_location("cap",root/"serveur-cap-authenticite.py");cap=importlib.util.module_from_spec(spec);spec.loader.exec_module(cap)
if kind=="camemberta":cap.get_model()
else:cap.get_extra_model(kind)
print("Modèle vérifié par chargement local :",repo)
