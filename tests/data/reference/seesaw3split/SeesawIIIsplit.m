Off[General::spell]

Model`Name = "SeesawIIIsplit";
Model`NameLaTeX = "Type-III seesaw, three one-generation triplets";
Model`Authors = "HEPmate test (hand-written)";
Model`Date = "2026-11-15";

(* Workaround test for the SARAH bug in the RGE of a Majorana mass of an SU(2)
   multiplet with several generations (beta(MSig) written with indices [i2,i2]).
   The three generations of Sigma are written as three one-generation fields
   Sig1, Sig2, Sig3. Same physics as SeesawIIIauto with
   YSig[i,k] = YSk[i], MSig[k,k] = MSk, MSig[k,l] = MSkl. *)

(*-------------------------------------------*)
(*   Particle content                        *)
(*-------------------------------------------*)

Gauge[[1]] = {B,   U[1], hypercharge, g1, False};
Gauge[[2]] = {WB, SU[2], left,        g2, True};
Gauge[[3]] = {G,  SU[3], color,       g3, False};

FermionFields[[1]] = {q, 3, {uL, dL},     1/6, 2,  3};
FermionFields[[2]] = {l, 3, {vL, eL},    -1/2, 2,  1};
FermionFields[[3]] = {d, 3, conj[dR],     1/3, 1, -3};
FermionFields[[4]] = {u, 3, conj[uR],    -2/3, 1, -3};
FermionFields[[5]] = {e, 3, conj[eR],       1, 1,  1};

(* Three fermion triplets, Y = 0, one generation each *)
FermionFields[[6]] = {Sig1, 1, {{T10/Sqrt[2], T1p}, {T1m, -T10/Sqrt[2]}}, 0, 3, 1};
FermionFields[[7]] = {Sig2, 1, {{T20/Sqrt[2], T2p}, {T2m, -T20/Sqrt[2]}}, 0, 3, 1};
FermionFields[[8]] = {Sig3, 1, {{T30/Sqrt[2], T3p}, {T3m, -T30/Sqrt[2]}}, 0, 3, 1};

ScalarFields[[1]] = {H, 1, {Hp, H0},  1/2, 2, 1};


(*----------------------------------------------*)
(*   DEFINITION                                 *)
(*----------------------------------------------*)

NameOfStates = {GaugeES, EWSB};

DEFINITION[GaugeES][LagrangianInput] = {
    {LagHC,   {AddHC -> True}},
    {LagNoHC, {AddHC -> False}}
};

LagNoHC = ( - mu2 conj[H].H - 1/2 \[Lambda] conj[H].H.conj[H].H );

LagHC = -( Yd conj[H].d.q + Ye conj[H].e.l + Yu u.q.H
           + YS1 l.Sig1.H + YS2 l.Sig2.H + YS3 l.Sig3.H
           + 1/2 MS1 Sig1.Sig1 + 1/2 MS2 Sig2.Sig2 + 1/2 MS3 Sig3.Sig3
           + MS12 Sig1.Sig2 + MS13 Sig1.Sig3 + MS23 Sig2.Sig3 );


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
    {{{eL, T1m, T2m, T3m}, {conj[eR], T1p, T2p, T3p}}, {{EL, Ve}, {ER, Ue}}},
    {{vL, T10, T20, T30}, {VL, UV}}
};

DEFINITION[EWSB][DiracSpinors] = {
  Fd -> {DL, conj[DR]},
  Fe -> {EL, conj[ER]},
  Fu -> {UL, conj[UR]},
  Fv -> {VL, conj[VL]}
};

DEFINITION[GaugeES][DiracSpinors] = {
  Fd1 -> {dL, 0},
  Fd2 -> {0, dR},
  Fu1 -> {uL, 0},
  Fu2 -> {0, uR},
  Fe1 -> {eL, 0},
  Fe2 -> {0, eR}
};
