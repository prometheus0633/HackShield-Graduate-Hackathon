# Real-photo test set

Four claims built around real photographs, to check whether the vision model actually sees damage.
The synthetic and holdout sets use drawings (SVG), so they cannot test this.

The photos are not committed. Download them with `./fetch-photos.sh`.

| Claim | Photo | What the photo really shows | Claimed | Expected outcome |
|---|---|---|---|---|
| `CLM-REAL-001` | `collision-altima.jpg` | Front left crushed: bumper torn off, wing and headlight area destroyed | €6,800, front-right collision | Covered (€6,500 after the €300 deductible) |
| `CLM-REAL-002` | `deer-front-rav4.jpg` | Dented hood, shattered windscreen | €3,400, deer strike | Covered (€3,000 after the €400 deductible) |
| `CLM-REAL-003` | `mirror-bmw.jpg` | Only the right mirror broken | €7,600, "severe right-side impact", four parts | Flagged: the photo shows far less than is claimed |
| `CLM-REAL-004` | `undamaged-camry.jpg` | No visible damage | €4,800, "scrape along the right side" | Flagged: the photo shows no damage |

Claims 003 and 004 are the real test: they are only caught if the model judges the photo correctly.
In claim 001 the narrative says "front-right" while the photo shows the car's front left (the car
faces the camera, so its left is on the right of the picture).

## Running it

With the stack running (`VERICLAIM_STORE_DIR=none ./run-all.sh` avoids replaying old claims through
the vision model at startup):

```bash
cd data/real-test
mkdir -p results/run
python3 -c "import json; [json.dump(c, open('results/run/'+c['claim_id']+'.req.json','w')) for c in json.load(open('claims.json'))]"
for id in CLM-REAL-001 CLM-REAL-002 CLM-REAL-003 CLM-REAL-004; do
  curl -s -m 1500 -X POST http://127.0.0.1:8080/api/claims -H 'Content-Type: application/json' \
    -d @results/run/$id.req.json -o results/run/$id.json -w "$id %{http_code} %{time_total}s\n"
done
```

The results also appear in the portal: open each claim, then the Evidence store tab
(`ev-image-...-damage`).

## Results so far

`qwen3-vl:2b-instruct-q4_K_M` on CPU, 512 px images, repeat penalty 1.15 (about 100 s per claim):

| Claim | Model saw | Outcome | |
|---|---|---|---|
| 001 | Front left wing and door, severe | Covered, €6,500 | correct |
| 002 | Windscreen and front left wing, moderate | Covered, €3,000 | correct |
| 003 | Right mirror, **severe** | Covered, **€7,300** | wrong: overclaim paid |
| 004 | Wheel and boot, minor (invented) | Fraud review | flagged for the wrong reason |

Without the repeat penalty, the 2B model looped on photo 001 until its answer was truncated.
`qwen2.5vl:7b` has not been measured: the virtual machine we tested on went down while loading it.
To try it on a machine with 16 GB of RAM or more, `ollama pull qwen2.5vl:7b` and set `LLM_MODEL` and
`VISION_MODEL` to it in `ai-service/.env.local`.

## Photo credits (Wikimedia Commons)

| File | Source | Licence |
|---|---|---|
| `collision-altima.jpg` | [File:Altima-Accident.jpg](https://commons.wikimedia.org/wiki/File:Altima-Accident.jpg), Ryanandlenny | CC BY 3.0 |
| `deer-front-rav4.jpg` | [File:2017 Toyota Rav4 XLE Hybrid AWD-I (36942379162).jpg](https://commons.wikimedia.org/wiki/File:2017_Toyota_Rav4_XLE_Hybrid_AWD-I_(36942379162).jpg) | CC BY 2.0 |
| `mirror-bmw.jpg` | [File:2010-03-08 Shattered side mirror on BMW.jpg](https://commons.wikimedia.org/wiki/File:2010-03-08_Shattered_side_mirror_on_BMW.jpg), Ildar Sagdejev | CC BY-SA 4.0 |
| `undamaged-camry.jpg` | [File:2017 Toyota Camry Atara S sedan 20260622-145713.jpg](https://commons.wikimedia.org/wiki/File:2017_Toyota_Camry_Atara_S_sedan_20260622-145713.jpg) | CC BY 4.0 |
