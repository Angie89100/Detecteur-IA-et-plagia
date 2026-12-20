from pathlib import Path
import os, importlib.util
os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
from huggingface_hub import snapshot_download
root=Path(__file__).resolve().parent
snapshot_download(repo_id='almanach/camemberta-chatgptdetect-noisy',revision='0978fca',local_dir=root/'modeles'/'camemberta',token=False,allow_patterns=['config.json','model.safetensors','tokenizer.json','tokenizer_config.json','spm.model','special_tokens_map.json','added_tokens.json','README.md'])
spec=importlib.util.spec_from_file_location('cap',root/'serveur-cap-authenticite.py');cap=importlib.util.module_from_spec(spec);spec.loader.exec_module(cap)
assert cap.config()['ai'], 'Fichiers du modèle incomplets.'
cap.get_model()
print('Modèle chargé localement, classes HUMAN et CHATGPT vérifiées.')
