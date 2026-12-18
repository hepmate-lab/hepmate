Off[General::spell]

Model`Name = "533";
Model`NameLaTeX ="Radiative model for neutrino masses including a 533 interaction";
Model`Authors = "A. Vicente, D. Wegman";
Model`Date = "2016-03-01";

(*-------------------------------------------*)
(*   Particle Content*)
(*-------------------------------------------*)

(* Gauge Groups *)

Gauge[[1]]={B,   U[1], hypercharge, g1,False};
Gauge[[2]]={WB, SU[2], left,        g2,True};
Gauge[[3]]={G,  SU[3], color,       g3,False};


(* Matter Fields *)

FermionFields[[1]] = {q, 3, {uL, dL},    1/6, 2,  3};  
FermionFields[[2]] = {l, 3, {vL,  eL},  -1/2, 2,  1};
FermionFields[[3]] = {d, 3, conj[dR],    1/3, 1, -3};
FermionFields[[4]] = {u, 3, conj[uR],   -2/3, 1, -3};
FermionFields[[5]] = {e, 3, conj[eR],      1, 1,  1};
FermionFields[[6]] = {SigmaL, 3, {{sigmaLpp/Sqrt[2],sigmaLppp},{sigmaLp,-sigmaLpp/Sqrt[2]}},  2, 3, 1};
FermionFields[[7]] = {SigmaR, 3, {{sigmaRmm/Sqrt[2],sigmaRm},{sigmaRmmm,-sigmaRmm/Sqrt[2]}}, -2, 3, 1};

(* 5-plet *)
quint = Table[0, {2}, {2}, {2}, {2}];
Do[nnnnn2 = Count[{lef1, lef1b, lef1c, lef1d}, 2];
  If[nnnnn2 == 0, elem5plet = I chipp];
  If[nnnnn2 == 1, elem5plet = I chip/2];
  If[nnnnn2 == 2, elem5plet = -I chi0/Sqrt[6]];
  If[nnnnn2 == 3, elem5plet = I chim/2];
  If[nnnnn2 == 4, elem5plet = I chimm];
  quint[[lef1, lef1b, lef1c, lef1d]] = elem5plet;, {lef1,1,2}, {lef1b,1,2}, {lef1c,1,2}, {lef1d,1,2}];

FermionFields[[8]] = {Chi, 1, quint,  0, 5,  1}; 

ScalarFields[[1]] = {H,    1, {Hp, H0},   1/2, 2, 1};
ScalarFields[[2]] = {Phi,  1, {phippp, phipp},   5/2, 2, 1};
ScalarFields[[3]] = {DeltaS, 1, {{deltapp/Sqrt[2],deltappp},{deltap,-deltapp/Sqrt[2]}},  2, 3, 1};        


(*----------------------------------------------*)
(*   DEFINITION                                 *)
(*----------------------------------------------*)

NameOfStates={GaugeES,EWSB};

(* ----- Before EWSB ----- *)

DEFINITION[GaugeES][Additional]= {
	{LagHC, {AddHC->True}},
	{LagNoHC,{ AddHC->False}}
};

(* SU2 contractions *)
cont533 = Delta[lef1,lef3] Delta[lef2b,lef3b] epsTensor[lef3c,lef1b] epsTensor[lef2, lef3d];

LagNoHC = - Vpot2 - Vpot4;
LagHC = LagYSM + LagYBSM + LagYBSMp + LagMass - Vpot3;

LagYSM =  Yd conj[H].d.q + Ye conj[H].e.l + Yu u.q.H;
LagYBSM = y SigmaR.Phi.l + Y SigmaR.DeltaS.Chi cont533;
LagYBSMp = yp conj[SigmaL].Phi.l + Yp conj[SigmaL].DeltaS.Chi cont533;
LagMass = M\[CapitalSigma] SigmaL.SigmaR + M\[Chi]/2 Chi.Chi;

Vpot2 = mH2 conj[H].H + m\[CapitalPhi]2 conj[Phi].Phi + m\[CapitalDelta]2 conj[DeltaS].DeltaS;
Vpot3 = \[Mu] conj[Phi].DeltaS.H;
Vpot4 = 1/2 \[Lambda]H conj[H].H.conj[H].H + 1/2 \[Lambda]\[CapitalPhi] conj[Phi].Phi.conj[Phi].Phi + 1/2 \[Lambda]\[CapitalDelta] conj[DeltaS].DeltaS.conj[DeltaS].DeltaS + \[Lambda]H\[CapitalPhi] conj[H].H.conj[Phi].Phi + \[Lambda]H\[CapitalPhi]p conj[H].Phi.conj[Phi].H + \[Lambda]H\[CapitalDelta] conj[H].H.conj[DeltaS].DeltaS + \[Lambda]\[CapitalPhi]\[CapitalDelta] conj[Phi].Phi.conj[DeltaS].DeltaS;


(* Gauge Sector *)

DEFINITION[EWSB][GaugeSector] =
{ 
  {{VB,VWB[3]},{VP,VZ},ZZ},
  {{VWB[1],VWB[2]},{VWp,conj[VWp]},ZW}
};
      

(* ----- VEVs ---- *)

DEFINITION[EWSB][VEVs]= 
{    {H0, {v, 1/Sqrt[2]}, {Ah, \[ImaginaryI]/Sqrt[2]},{hh, 1/Sqrt[2]}}     };


DEFINITION[EWSB][MatterSector]=   
    {{{phipp,deltapp},{Hpp,ZPP}},
     {{phippp,deltappp},{Hppp,ZPPP}},
     {{{sigmaLppp}, {sigmaRmmm}}, {{SL3,VS3}, {SR3,US3}}},
     {{{sigmaLpp}, {sigmaRmm}}, {{SL2,VS2}, {SR2,US2}}},
     {{{sigmaLp}, {sigmaRm}}, {{SL1,VS1}, {SR1,US1}}},
     {{vL}, {VL, Vv}},
     {{{dL}, {conj[dR]}}, {{DL,Vd}, {DR,Ud}}},
     {{{uL}, {conj[uR]}}, {{UL,Vu}, {UR,Uu}}},
     {{{eL}, {conj[eR]}}, {{EL,Ve}, {ER,Ue}}}}; 


(*------------------------------------------------------*)
(* Dirac-Spinors *)
(*------------------------------------------------------*)

DEFINITION[EWSB][DiracSpinors]={
 Fd  ->{ DL, conj[DR]},
 Fe  ->{ EL, conj[ER]},
 Fu  ->{ UL, conj[UR]},
 Fv  ->{ VL, conj[VL]},
 FS3 ->{ SL3, conj[SR3]},
 FS2 ->{ SL2, conj[SR2]},
 FS1 ->{ SL1, conj[SR1]},
 FC2 ->{ chipp, conj[chimm]},
 FC1 ->{ chip,  conj[chim]},
 FC0 ->{ chi0,  conj[chi0]}};

DEFINITION[EWSB][GaugeES]={
 Fd1 ->{  FdL, 0},
 Fd2 ->{  0, FdR},
 Fu1 ->{  Fu1, 0},
 Fu2 ->{  0, Fu2},
 Fe1 ->{  Fe1, 0},
 Fe2 ->{  0, Fe2}};



