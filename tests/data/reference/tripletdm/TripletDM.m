Off[General::spell]

Model`Name = "TripletDM";
Model`NameLaTeX = "SM + one Majorana SU(2) triplet (minimal DM)";
Model`Authors = "HEPmate test (hand-written)";
Model`Date = "2026-11-15";

(* Test: loop masses of a Majorana triplet that does NOT mix with the leptons.
   Expected: m(Sigma+-) - m(Sigma0) ~ 166 MeV. One generation, no Yukawas. *)

Gauge[[1]] = {B,   U[1], hypercharge, g1, False};
Gauge[[2]] = {WB, SU[2], left,        g2, True};
Gauge[[3]] = {G,  SU[3], color,       g3, False};

FermionFields[[1]] = {q, 3, {uL, dL},     1/6, 2,  3};
FermionFields[[2]] = {l, 3, {vL, eL},    -1/2, 2,  1};
FermionFields[[3]] = {d, 3, conj[dR],     1/3, 1, -3};
FermionFields[[4]] = {u, 3, conj[uR],    -2/3, 1, -3};
FermionFields[[5]] = {e, 3, conj[eR],       1, 1,  1};
FermionFields[[6]] = {Sig, 1, {{Sig0/Sqrt[2], Sigp}, {Sigm, -Sig0/Sqrt[2]}}, 0, 3, 1};

ScalarFields[[1]] = {H, 1, {Hp, H0},  1/2, 2, 1};

NameOfStates = {GaugeES, EWSB};

DEFINITION[GaugeES][LagrangianInput] = {
    {LagHC,   {AddHC -> True}},
    {LagNoHC, {AddHC -> False}}
};

LagNoHC = ( - mu2 conj[H].H - 1/2 \[Lambda] conj[H].H.conj[H].H );

LagHC = -( Yd conj[H].d.q + Ye conj[H].e.l + Yu u.q.H
           + 1/2 MSig Sig.Sig );

DEFINITION[EWSB][GaugeSector] =
{
  {{VB, VWB[3]}, {VP, VZ}, ZZ},
  {{VWB[1], VWB[2]}, {VWp, conj[VWp]}, ZW}
};

DEFINITION[EWSB][VEVs] = {
  {H0, {v, 1/Sqrt[2]}, {Ah, \[ImaginaryI]/Sqrt[2]}, {hh, 1/Sqrt[2]}}
};

DEFINITION[EWSB][MatterSector] = {
    {{{dL}, {conj[dR]}}, {{DL, Vd}, {DR, Ud}}},
    {{{uL}, {conj[uR]}}, {{UL, Vu}, {UR, Uu}}},
    {{{eL}, {conj[eR]}}, {{EL, Ve}, {ER, Ue}}}
};

(* No mixing matrices for Sigma: the Weyl fields are the mass states *)
DEFINITION[EWSB][DiracSpinors] = {
  Fd   -> {DL, conj[DR]},
  Fe   -> {EL, conj[ER]},
  Fu   -> {UL, conj[UR]},
  Fv   -> {vL, 0},
  FSig -> {Sigm, conj[Sigp]},
  Chi  -> {Sig0, conj[Sig0]}
};

DEFINITION[GaugeES][DiracSpinors] = {
  Fd1 -> {dL, 0},
  Fd2 -> {0, dR},
  Fu1 -> {uL, 0},
  Fu2 -> {0, uR},
  Fe1 -> {eL, 0},
  Fe2 -> {0, eR}
};
