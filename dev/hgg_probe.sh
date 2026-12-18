#!/bin/bash
# Probe of the known limitation spheno.hgg (16 Dec 2026): in the Scotogenic example SPheno's effective hgg coupling
# (HiggsCouplingsBosons, 25 21 21) is 1.023 although eta has no colour. This script collects, without changing any
# program:
#   1. the code that SARAH wrote for SPheno where the effective couplings and the gg/gamma gamma widths are computed
#      (grep of the generated module and of SPheno's own sources, and copies of the files that set them);
#   2. two SPheno runs at the base point of examples/scotogenic.yaml: SPHENOINPUT 521 as HEPmate sets it, and 521 = 0
#      (no higher orders in the gg and gamma gamma widths), the hypothesis to test;
#   3. a third run with the eta couplings to the Higgs set to zero (lambda3 = lambda4 = lambda5 = 0), so that only SM
#      particles are left in the loops of h -> gg and h -> gamma gamma.
# Everything goes to <work folder>/exchange/hgg_probe/. The normal SPheno result of the model is redone at the end.
#
# Usage: bash dev/hgg_probe.sh /home/avelino/Claude/HEPmate-agente
set -u
W=${1:?give the work folder, e.g. /home/avelino/Claude/HEPmate-agente}
M=ScotogenicHM
SPEC="$W/hepmate/examples/scotogenic.yaml"
OUT="$W/exchange/hgg_probe"
mkdir -p "$OUT"
cd "$W/hepmate" || exit 1

GEN="$W/tools/SPheno/$M"                                  # the generated code as SPheno compiled it
[ -d "$GEN" ] || GEN="$W/tools/SARAH/Output/$M/EWSB/SPheno"
echo "generated code: $GEN"
PAT='rHB_S_VG|rHB_S_VP|ratioGG|ratioPP|CoupHiggsToGluon|CoupHiggsToPhoton|HigherOrderDiboson|NLOqcd|gNLO|Diphoton|Digluon|HiggsCouplingsBosons|521'
grep -n -i -E "$PAT" "$GEN"/*.f90 > "$OUT/grep_generated.txt" 2>&1
grep -n -i -E "$PAT" "$W"/tools/SPheno/src/*.f90 "$W"/tools/SPheno/src/*.F90 > "$OUT/grep_spheno_src.txt" 2>/dev/null
for f in $(grep -l -i -E 'rHB_S_VG|ratioGG|CoupHiggsToGluon|HigherOrderDiboson' "$GEN"/*.f90 2>/dev/null); do
    cp "$f" "$OUT/"
done
for f in $(grep -l -i -E 'Function CoupHiggsToGluon|HigherOrderDiboson' "$W"/tools/SPheno/src/*.f90 "$W"/tools/SPheno/src/*.F90 2>/dev/null); do
    cp "$f" "$OUT/spheno_src_$(basename "$f")"
done
grep -n -E "^ *52[01] " "$W/results/$M/spheno/LesHouches.in.$M"* > "$OUT/input_520_521.txt" 2>/dev/null

run() {   # $1 = label, then hepmate spheno options
    local label=$1; shift
    python -m hepmate spheno "$SPEC" --run "$@" > "$OUT/run_$label.log" 2>&1
    echo "run $label: return code $?"
    cp "$W/results/$M/spheno/SPheno.spc.$M" "$OUT/spc_$label" 2>/dev/null
    ls "$W/results/$M/spheno"/LesHouches.in* >/dev/null 2>&1 && cp "$W/results/$M/spheno"/LesHouches.in* "$OUT/" 2>/dev/null
    for f in "$W/results/$M/spheno"/LesHouches.in*; do [ -f "$f" ] && cp "$f" "$OUT/input_$label"; done
    cp "$W/results/$M/spheno/hb5/effC.dat" "$OUT/effC_$label.dat" 2>/dev/null
}
run default
run 521_0 --set SPHENOINPUT.521=0
run no_eta --set MINPAR.3=0 --set MINPAR.4=0 --set MINPAR.5=0
python -m hepmate spheno "$SPEC" --run > /dev/null 2>&1     # the normal result again
echo "done: $OUT"
ls -l "$OUT"
