#!/usr/bin/env bash
# Downloads the four real test photos from Wikimedia Commons (1280 px versions).
# They are not committed: see README.md for their licences and authors.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
UA="VeriClaimTest/1.0 (local test script)"
BASE=https://upload.wikimedia.org/wikipedia/commons/thumb

fetch() { # local-name commons-path
  if [[ -s "$1" ]]; then echo "have $1"; return; fi
  curl -sfL -A "$UA" -o "$1" "$BASE/$2" && echo "got  $1"
}

fetch collision-altima.jpg "c/cd/Altima-Accident.jpg/1280px-Altima-Accident.jpg"
fetch deer-front-rav4.jpg "3/3d/2017_Toyota_Rav4_XLE_Hybrid_AWD-I_%2836942379162%29.jpg/1280px-2017_Toyota_Rav4_XLE_Hybrid_AWD-I_%2836942379162%29.jpg"
fetch mirror-bmw.jpg "6/63/2010-03-08_Shattered_side_mirror_on_BMW.jpg/1280px-2010-03-08_Shattered_side_mirror_on_BMW.jpg"
fetch undamaged-camry.jpg "2/2d/2017_Toyota_Camry_Atara_S_sedan_20260622-145713.jpg/1280px-2017_Toyota_Camry_Atara_S_sedan_20260622-145713.jpg"
