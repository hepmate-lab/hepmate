#!/usr/bin/env bash
# Round 3 of the battery of textbook models (examples/): for each model, hepmate all with the stages that are useful
# for it (dark matter, Higgs searches, Z' searches, the EFT chain), after dev/battery.sh has shown that SARAH and
# SPheno work. Run it from the clone, next to the work folder:
#     cd ~/Claude/HEPmate-agente/hepmate && bash dev/battery_stages.sh             # all the models
#     bash dev/battery_stages.sh vll leptoquark_s1                                 # only these
# Each model is copied to ../models/ (an earlier copy is replaced); hepmate all reuses the steps already done with
# the same inputs. The outputs go to ../exchange/battery/: <model>.all.json/.log and stages.txt (return codes).
set -u
cd "$(dirname "$0")/.."
declare -A STAGES=(
  [singlet_dm]="micromegas,higgstools"
  [inert_doublet]="micromegas,higgstools"
  [thdm_type1]="higgstools"
  [thdm_type2]="higgstools"
  [seesaw_type2]="higgstools"
  [bl_zprime]="zprime,higgstools"
  [vll]="matchete,dsixtools,flavio"
  [leptoquark_s1]="matchete,dsixtools,flavio,smelli"
  [zee]="higgstools"
)
ALL="singlet_dm inert_doublet thdm_type1 thdm_type2 seesaw_type2 bl_zprime vll leptoquark_s1 zee"
MODELS="${*:-$ALL}"
OUT=../exchange/battery
mkdir -p "$OUT" ../models
printf "%-14s %4s  %-40s %s\n" model rc stages started > "$OUT/stages.txt"
for m in $MODELS; do
  if [ ! -f "examples/$m.yaml" ] || [ -z "${STAGES[$m]:-}" ]; then
    printf "%-14s %4s  %s\n" "$m" "?" "no examples/$m.yaml or no stages" >> "$OUT/stages.txt"
    continue
  fi
  start=$(date +%H:%M:%S)
  cp "examples/$m.yaml" "../models/$m.yaml"
  extra=()
  case ",${STAGES[$m]}," in *,smelli,*) extra+=(--smelli) ;; esac
  python3 -m hepmate all "../models/$m.yaml" --only "sarah,spheno,${STAGES[$m]}" "${extra[@]}" --keep-going \
      --json --lang en > "$OUT/$m.all.json" 2> "$OUT/$m.all.log"
  printf "%-14s %4s  %-40s %s\n" "$m" "$?" "${STAGES[$m]}" "$start" >> "$OUT/stages.txt"
done
echo "finished $(date +%H:%M:%S)" >> "$OUT/stages.txt"
cat "$OUT/stages.txt"
