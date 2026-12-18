#!/usr/bin/env bash
# Battery of textbook models (examples/): SARAH (SPheno output) and SPheno (build and run) for each model, one
# after another, going on when one fails. Run it from the clone, next to the work folder:
#     cd ~/Claude/HEPmate-agente/hepmate && bash dev/battery.sh                 # all the models
#     bash dev/battery.sh thdm_type1 zee                                        # only these
#     SARAH_TIMEOUT=10800 bash dev/battery.sh seesaw_type2                      # 3 hours for SARAH
# Each model is copied to ../models/ (an earlier copy is replaced) and the outputs of HEPmate go to
# ../exchange/battery/: <model>.sarah.json/.log, <model>.spheno.json/.log and summary.txt (return codes).
set -u
cd "$(dirname "$0")/.."
ALL="singlet_dm inert_doublet thdm_type1 thdm_type2 seesaw_type2 bl_zprime vll leptoquark_s1 zee"
MODELS="${*:-$ALL}"
OUT=../exchange/battery
mkdir -p "$OUT" ../models
printf "%-14s %6s %6s  %s\n" model sarah spheno started > "$OUT/summary.txt"
for m in $MODELS; do
  if [ ! -f "examples/$m.yaml" ]; then
    printf "%-14s %6s %6s  %s\n" "$m" "?" "?" "no examples/$m.yaml" >> "$OUT/summary.txt"
    continue
  fi
  start=$(date +%H:%M:%S)
  cp "examples/$m.yaml" "../models/$m.yaml"
  # at most 20 minutes in SARAH by default (2.5 minutes for a 2HDM; 11 Dec 2026: a broken model kept it busy for
  # half an hour); SARAH_TIMEOUT=10800 bash dev/battery.sh ... gives it 3 hours
  python3 -m hepmate sarah "../models/$m.yaml" --run spheno --timeout "${SARAH_TIMEOUT:-1200}" --json --lang en \
      > "$OUT/$m.sarah.json" 2> "$OUT/$m.sarah.log"
  rs=$?
  rp=-
  if [ $rs -eq 0 ]; then
    python3 -m hepmate spheno "../models/$m.yaml" --build --run --json --lang en \
        > "$OUT/$m.spheno.json" 2> "$OUT/$m.spheno.log"
    rp=$?
  fi
  printf "%-14s %6s %6s  %s\n" "$m" "$rs" "$rp" "$start" >> "$OUT/summary.txt"
done
echo "finished $(date +%H:%M:%S)" >> "$OUT/summary.txt"
cat "$OUT/summary.txt"
