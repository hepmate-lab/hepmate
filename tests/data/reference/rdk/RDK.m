
Off[General::spell]

Model`Name = "RDK";
Model`NameLaTeX ="RDK";
Model`Authors = "A.Vicente";
Model`Date = "2015-04-11";

(* 2016-04-11 : Added second scalar doublet (Hx) *)
(* 2016-04-14 : Added option 'selfdual' to choose a self-dual Phi or not *)
(* 2016-07-21 : SU(2) groups exchanged, adapted to paper conventions *)

(*-------------------------------------------*)
(*   Particle Content*)
(*-------------------------------------------*)

(* Gauge Groups *)

Gauge[[1]]={B,    U[1], hypercharge, gp,False};
Gauge[[2]]={WX,  SU[2], dark,        gH1,True};
Gauge[[3]]={G,   SU[3], color,       g3,False};
Gauge[[4]]={WB,  SU[2], left,        gH2,True};


(* Matter Fields *)

FermionFields[[1]] = {q, 3, {uL, dL},     1/6, 1,  3, 2};  
FermionFields[[2]] = {l, 3, {vL, eL},    -1/2, 1,  1, 2};
FermionFields[[3]] = {d, 3, conj[dR],     1/3, 1, -3, 1};
FermionFields[[4]] = {u, 3, conj[uR],    -2/3, 1, -3, 1};
FermionFields[[5]] = {e, 3, conj[eR],       1, 1,  1, 1};

FermionFields[[6]] = {lL, 2, {vL4, eL4},    -1/2, 2,  1, 1};
FermionFields[[7]] = {lR, 2, {-eR4, vR4},     1/2, 2,  1, 1};
FermionFields[[8]] = {qL, 2, {uL4, dL4},     1/6, 2,  3, 1};
FermionFields[[9]] = {qR, 2, {-dR4, uR4},    -1/6, 2, -3, 1};

ScalarFields[[1]] =  {H, 1, {Hp, H0},     1/2, 1,  1, 2};
If[selfdual,
ScalarFields[[2]] =  {Phi, 1, {{Phi0, Phip},{-conj[Phip], conj[Phi0]}}/Sqrt[2],     0, 2,  1, -2};
   ,
ScalarFields[[2]] =  {Phi, 1, {{Phid0, Phiup},{Phidm, Phiu0}},     0, 2,  1, -2};
   ];
ScalarFields[[3]] =  {Hx, 1, {Hxp, Hx0},     1/2, 2,  1, 1};

        
(*----------------------------------------------*)
(*   DEFINITION                                 *)
(*----------------------------------------------*)

NameOfStates={GaugeES, EWSB};

(* ----- Before EWSB ----- *)

DEFINITION[GaugeES][LagrangianInput]= {
	{LagScalar, {AddHC->False}},
	{LagScalarHC, {AddHC->True}},
	{LagYukSM,{AddHC->True}},
	{LagMixingPhi,{AddHC->True}},
	{LagYukHx,{AddHC->True}},
	{LagMassVL,{AddHC->True}}
};

If[selfdual,
LagScalar = -mH2 conj[H].H -mHx2 conj[Hx].Hx -mPhi21 Phi.conj[Phi] - 1/2 \[Lambda]1 conj[H].H.conj[H].H - 1/2 \[Lambda]2 conj[Hx].Hx.conj[Hx].Hx -1/2 \[Lambda]3 Phi.conj[Phi].Phi.conj[Phi] - \[Lambda]4 conj[H].H.conj[Hx].Hx - \[Lambda]5 conj[H].H.conj[Phi].Phi - \[Lambda]6 conj[Hx].Hx.conj[Phi].Phi;
LagScalarHC = -\[Mu]1 conj[Hx].Phi.H;
LagMixingPhi = -(lamQ Phi.qR.q + lamL Phi.lR.l);
,
LagScalar = -mH2 conj[H].H -mHx2 conj[Hx].Hx -mPhi21 Phi.conj[Phi] - 1/2 \[Lambda]1 conj[H].H.conj[H].H - 1/2 \[Lambda]2 conj[Hx].Hx.conj[Hx].Hx -1/2 \[Lambda]3 Phi.conj[Phi].Phi.conj[Phi] - \[Lambda]4 conj[H].H.conj[Hx].Hx - \[Lambda]5 conj[H].H.conj[Phi].Phi - \[Lambda]6 conj[Hx].Hx.conj[Phi].Phi -1/2 \[Lambda]7 Phi.conj[Phi].conj[Phi].Phi;
LagScalarHC = -\[Mu]1 conj[Hx].Phi.H -\[Mu]2 conj[Hx].conj[Phi].H - 1/2 mPhi22 Phi.Phi  - \[Lambda]8 Phi.Phi.Phi.conj[Phi] - \[Lambda]9 Phi.Phi.Phi.Phi - \[Lambda]10 conj[H].H.Phi.Phi - \[Lambda]11 conj[Hx].Hx.Phi.Phi;
LagMixingPhi = -(lamQ Phi.qR.q + lamQp conj[Phi].qR.q + lamL Phi.lR.l + lamLp conj[Phi].lR.l);
];
LagMassVL = -(mQ qL.qR + mL lL.lR);
LagYukSM =  -(Yd conj[H].q.d + Ye conj[H].l.e + Yu H.q.u);
LagYukHx = -(Ydt conj[Hx].qL.d + Yet conj[Hx].lL.e + Yut Hx.qL.u);


(* Gauge Sector *)

DEFINITION[EWSB][GaugeSector] =
{ 
  {{VWX[3],VWB[3],VB},{VP,VZ,VZp},ZZ},
  {{VWX[1],VWX[2],VWB[1],VWB[2]},{VWp,conj[VWp],VWpp,conj[VWpp]},ZW}
};
 	

(* ----- VEVs ---- *)

If[selfdual,
 
   (* Definitions for self-dual Phi *)

   DEFINITION[EWSB][VEVs]= 
    {    {H0, {v, 1/Sqrt[2]}, {sigmaH, \[ImaginaryI]/Sqrt[2]},{phiH, 1/Sqrt[2]}},
         {Hx0, {vx, 1/Sqrt[2]}, {sigmax, \[ImaginaryI]/Sqrt[2]},{phix, 1/Sqrt[2]}},
         {Phi0, {vP, 1/Sqrt[2]}, {sigmaPhi, \[ImaginaryI]/Sqrt[2]},{phiPhi, 1/Sqrt[2]}}
    };

   DEFINITION[EWSB][MatterSector]=   
     {
      {{phiH,phix,phiPhi},{hh,ZH}},
      {{sigmaH,sigmax,sigmaPhi},{Ah,ZA}},
      {{conj[Hp],conj[Hxp],conj[Phip]},{Hpm,ZP}},
      {{{dL,dL4}, {conj[dR],dR4}}, {{DL,Vd}, {DR,Ud}}},
      {{{uL,uL4}, {conj[uR],uR4}}, {{UL,Vu}, {UR,Uu}}},
      {{{eL,eL4}, {conj[eR],eR4}}, {{EL,Ve}, {ER,Ue}}},
      {{vL,vL4,vR4},{VL,UV}}
     };  
,

   (* Definitions for general Phi *)

   DEFINITION[EWSB][VEVs]= 
    {    {H0, {v, 1/Sqrt[2]}, {sigmaH, \[ImaginaryI]/Sqrt[2]},{phiH, 1/Sqrt[2]}},
         {Hx0, {vx, 1/Sqrt[2]}, {sigmax, \[ImaginaryI]/Sqrt[2]},{phix, 1/Sqrt[2]}},
         {Phid0, {vd, 1/Sqrt[2]}, {sigmad, \[ImaginaryI]/Sqrt[2]},{phid, 1/Sqrt[2]}},
         {Phiu0, {vu, 1/Sqrt[2]}, {sigmau, \[ImaginaryI]/Sqrt[2]},{phiu, 1/Sqrt[2]}}
    };

   DEFINITION[EWSB][MatterSector]=   
     {
      {{phiH,phix,phid,phiu},{hh,ZH}},
      {{sigmaH,sigmax,sigmad,sigmau},{Ah,ZA}},
      {{conj[Hp],conj[Hxp],conj[Phiup],Phidm},{Hpm,ZP}},
      {{{dL,dL4}, {conj[dR],dR4}}, {{DL,Vd}, {DR,Ud}}},
      {{{uL,uL4}, {conj[uR],uR4}}, {{UL,Vu}, {UR,Uu}}},
      {{{eL,eL4}, {conj[eR],eR4}}, {{EL,Ve}, {ER,Ue}}},
      {{vL,vL4,vR4},{VL,UV}}
     };
];


(*------------------------------------------------------*)
(* Dirac-Spinors *)
(*------------------------------------------------------*)

DEFINITION[EWSB][DiracSpinors]={
 Fd ->{  DL, conj[DR]},
 Fe ->{  EL, conj[ER]},
 Fu ->{  UL, conj[UR]},
 Fv ->{  VL, conj[VL]}};

DEFINITION[EWSB][GaugeES]={
 Fd1 ->{  FdL, 0},
 Fd2 ->{  0, FdR},
 Fu1 ->{  Fu1, 0},
 Fu2 ->{  0, Fu2},
 Fe1 ->{  Fe1, 0},
 Fe2 ->{  0, Fe2}};
