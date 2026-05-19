# cd /Users/anshlehri/Desktop/personal/floramind_data_pipeline
# .venv/bin/python - <<'PY'
import os, sys
from dotenv import load_dotenv

ROOT='/Users/anshlehri/Desktop/personal/floramind_data_pipeline'
sys.path.insert(0, ROOT)
sys.path.insert(0, ROOT + '/care')

from care.fetch_care import trefle_search, trefle_fetch_detail, trefle_fetch_species_detail, map_trefle_fields

load_dotenv(os.path.join(ROOT, '.env'))
token = os.getenv('TREFLE_API_KEY') or os.getenv('TREFLE_TOKEN')
print('token_present=', bool(token))
if not token:
    raise SystemExit("No TREFLE key found")

names = [
    "Lavandula angustifolia",
    "Helianthus annuus",
    "Monstera deliciosa",
    "Ficus lyrata",
    "Aloe vera",
]

for name in names:
    m = trefle_search(name, token)
    if not m:
        print(f"{name}: no match")
        continue
    print(m)
    tid = m.get('id') or m.get('slug')
    sid = m.get('main_species_id') or (m.get('main_species') or {}).get('id')
    detail = trefle_fetch_detail(tid, token) if tid is not None else None
    mapped, _, _ = map_trefle_fields(detail) if detail else ({}, {}, False)
    if (not mapped) and sid is not None:
        sdetail = trefle_fetch_species_detail(sid, token)
        mapped, _, _ = map_trefle_fields(sdetail) if sdetail else ({}, {}, False)
    print(f"{name}: id/slug={tid}, main_species_id={sid}, light_min={mapped.get('light_min')}, light_max={mapped.get('light_max')}, mapped_keys={sorted(mapped.keys())}")
