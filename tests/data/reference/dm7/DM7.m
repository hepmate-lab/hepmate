Off[General::spell]

Model`Name = "DM7";
Model`NameLaTeX ="Dark matter with a 7-plet";
Model`Authors = "A. Vicente";
Model`Date = "2015-02-27";


(*-------------------------------------------*)
(*   Particle Content*)
(*-------------------------------------------*)

(* Gauge Groups *)

Gauge[[1]]={B,   U[1], hypercharge, g1,False};
Gauge[[2]]={WB, SU[2], left,        g2,True};
Gauge[[3]]={G,  SU[3], color,       g3,False};


(* Matter Fields *)

FermionFields[[1]] = {q, 3, {uL, dL},     1/6, 2,  3};  
FermionFields[[2]] = {l, 3, {vL, eL},    -1/2, 2,  1};
FermionFields[[3]] = {d, 3, conj[dR],     1/3, 1, -3};
FermionFields[[4]] = {u, 3, conj[uR],    -2/3, 1, -3};
FermionFields[[5]] = {e, 3, conj[eR],       1, 1,  1};
FermionFields[[6]] = {n, 3, conj[vR],       0, 1,  1};

sep1 = Table[0, {2}, {2}, {2}, {2}, {2}, {2}];
Do[
   nnnnn2 = Count[{lef1,lef1b,lef1c,lef1d,lef1e,lef1f}, 2];
   If[nnnnn2 == 0, elemsep = \[ImaginaryI] phi3];
   If[nnnnn2 == 1, elemsep = \[ImaginaryI] phi2/Sqrt[6]];
   If[nnnnn2 == 2, elemsep = \[ImaginaryI] phi1/Sqrt[15]];
   If[nnnnn2 == 3, elemsep = -\[ImaginaryI] phi0/Sqrt[20]];
   If[nnnnn2 == 4, elemsep = -\[ImaginaryI] phiM1/Sqrt[15]];
   If[nnnnn2 == 5, elemsep = \[ImaginaryI] phiM2/Sqrt[6]];
   If[nnnnn2 == 6, elemsep = -\[ImaginaryI] phiM3];
   sep1[[lef1,lef1b,lef1c,lef1d,lef1e,lef1f]] = elemsep;
, {lef1,1,2},{lef1b,1,2},{lef1c,1,2},{lef1d,1,2},{lef1e,1,2},{lef1f,1,2}];

phiM1 = conj[phi1];
phiM2 = conj[phi2];
phiM3 = conj[phi3];

ScalarFields[[1]] =  {H, 1, {Hp, H0},     1/2, 2,  1};
ScalarFields[[2]] =  {phi, 1, sep1,    0, 7,  1};
        
(*----------------------------------------------*)
(*   DEFINITION                                 *)
(*----------------------------------------------*)

NameOfStates={GaugeES, EWSB};

(* ----- Before EWSB ----- *)

DEFINITION[GaugeES][LagrangianInput]= {
	{LagYuk, {AddHC->True}},
	{LagMaj, {AddHC->True}},
	{Lag2,{AddHC->False}},
	{Lag4,{AddHC->False}},
	{LagMix,{AddHC->False}}
};

LagYuk =  -(
Yd conj[H].d.q 
+ Ye conj[H].e.l 
+ Yu H.u.q 
+ Yv H.n.l
);

LagMaj =  - Mv/2 n.n ;

Lag2 = -(
-mH2 conj[H].H 
+ m\[CurlyPhi]2/2 conj[phi].phi 
);

cont7777A = epsTensor[lef1,lef2] epsTensor[lef1b,lef2b] epsTensor[lef1c,lef2c] epsTensor[lef1d,lef2d] epsTensor[lef1e,lef2e] epsTensor[lef1f,lef2f] epsTensor[lef3,lef4] epsTensor[lef3b,lef4b] epsTensor[lef3c,lef4c] epsTensor[lef3d,lef4d] epsTensor[lef3e,lef4e] epsTensor[lef3f,lef4f];
cont7777B = epsTensor[lef1,lef2] epsTensor[lef1b,lef2b] epsTensor[lef1c,lef2c] epsTensor[lef1d,lef2d] epsTensor[lef1e,lef2e] epsTensor[lef3f,lef2f] epsTensor[lef3,lef4] epsTensor[lef3b,lef4b] epsTensor[lef3c,lef4c] epsTensor[lef3d,lef4d] epsTensor[lef3e,lef4e] epsTensor[lef1f,lef4f];

Lag4 = -(
1/4 \[Lambda]H conj[H].H.conj[H].H 
+ 1/24 \[Lambda]\[CurlyPhi]1 phi.phi.phi.phi cont7777A
+ 1/24 \[Lambda]\[CurlyPhi]2 phi.phi.phi.phi cont7777B
);

LagMix = -(
\[Lambda]H\[CurlyPhi]/2 conj[H].H.phi.phi 
);

(* Gauge Sector *)

DEFINITION[EWSB][GaugeSector] =
{ 
  {{VB,VWB[3]},{VP,VZ},ZZ},
  {{VWB[1],VWB[2]},{VWp,conj[VWp]},ZW}
};            
          	

(* ----- VEVs ---- *)

DEFINITION[EWSB][VEVs]= 
  {    {H0, {v, 1/Sqrt[2]}, {Ah, \[ImaginaryI]/Sqrt[2]},{HR, 1/Sqrt[2]}},
       {phi0, {0, 0}, {phiI, 0},{phiR, 1}}
  };
 

DEFINITION[EWSB][MatterSector]= {
     {{{dL}, {conj[dR]}}, {{DL,Vd}, {DR,Ud}}},
     {{{uL}, {conj[uR]}}, {{UL,Vu}, {UR,Uu}}},
     {{{eL}, {conj[eR]}}, {{EL,Ve}, {ER,Ue}}},
     {{vL,conj[vR]}, {VL, Vv}},
     {{HR, phiR}, {hh, ZH}},
     {{conj[Hp],conj[phi1]},{Hpm,ZP}}
};  


(*------------------------------------------------------*)
(* Dirac-Spinors *)
(*------------------------------------------------------*)

DEFINITION[EWSB][DiracSpinors]={
 Fd ->{  DL, conj[DR]},
 Fe ->{  EL, conj[ER]},
 Fu ->{  UL, conj[UR]},
 Fv ->{  VL, conj[VL]}
};

DEFINITION[EWSB][GaugeES]={
 Fd1 ->{  FdL, 0},
 Fd2 ->{  0, FdR},
 Fu1 ->{  Fu1, 0},
 Fu2 ->{  0, Fu2},
 Fe1 ->{  Fe1, 0},
 Fe2 ->{  0, Fe2}};



