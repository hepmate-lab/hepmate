OnlyLowEnergySPheno = True;

(* The effective SU(2)_L coupling g2 = gH1 gH2/Sqrt[gH1^2+gH2^2] is not a parameter of the
   Lagrangian, but SARAH's SM routines (e.g. DeltaVB) need a Fortran variable for the parameter
   with Description "Left-Coupling". Declare it as an additional SPheno variable; its value is
   set below from gH1 and gH2. *)
AdditionalVariablesSPheno = {g2};

If[selfdual,

MINPAR={
  {1,Lambda1Input},
  {2,Lambda2Input},
  {3,Lambda3Input},
  {4,Lambda4Input},
  {5,Lambda5Input},
  {6,Lambda6Input},
  {12,Mu1Input},
  {15,TanBetaInput},
  {16,gH2Input},
  {17,MZpMass}
};

ParametersToSolveTadpoles = {mH2, mHx2, mPhi21};

BoundaryLowScaleInput={
 {gH2, gH2Input},
 {vP, 2*MZpMass/Sqrt[gH1^2+gH2Input^2]},
 {lamQ, LHInput[lamQ]},
 {lamL, LHInput[lamL]},
 {mQ, LHInput[mQ]},
 {mL, LHInput[mL]},
 {Yut, LHInput[Yut]},
 {Ydt, LHInput[Ydt]},
 {Yet, LHInput[Yet]},
 {\[Lambda]1, Lambda1Input},
 {\[Lambda]2, Lambda2Input},
 {\[Lambda]3, Lambda3Input},
 {\[Lambda]4, Lambda4Input},
 {\[Lambda]5, Lambda5Input},
 {\[Lambda]6, Lambda6Input},
 {\[Mu]1 , Mu1Input}
};


(* Matching to the SM at M_Z (current SARAH). Without this block SARAH uses the default
   {{v,vSM},{Ye,YeSM},{Yd,YdSM},{Yu,YuSM},{g1,g1SM},{g2,g2SM},{g3,g3SM}}, which refers to g1
   (absent here: the hypercharge coupling is gp) and would overwrite v with vSM.
   SM Yukawas: as in DarkBS, fixed from the SM fermion masses through H (v = vSM Sin[beta]),
   neglecting the mixing with the vector-like fermions. Yut, Ydt, Yet remain inputs.
   Everything that depends on vSM, g1SM, g2SM or g3SM must be here: those variables are not
   available in the routine that applies BoundaryLowScaleInput. The heavy VEVs must NOT be here:
   SARAH solves the VEV matching conditions for vSM and the angles (TanBeta), and an extra VEV
   equation makes that system unsolvable ("Part 1 of {} does not exist").
   g2 (additional SPheno variable, see top) is defined from gH1 and gH2, not matched to g2SM;
   the gH1 given here makes both equal. *)
DEFINITION[MatchingConditions]={
 {v, vSM*Sin[ArcTan[TanBetaInput]]},
 {vx, vSM*Cos[ArcTan[TanBetaInput]]},
 {gp, g1SM},
 {gH1, g2SM*gH2Input/Sqrt[gH2Input^2-g2SM^2]},
 {gH2, gH2Input},
 {g2, gH1*gH2/Sqrt[gH1^2+gH2^2]},
 {g3, g3SM},
 {Yu, YuSM/Sin[ArcTan[TanBetaInput]]},
 {Yd, YdSM/Sin[ArcTan[TanBetaInput]]},
 {Ye, YeSM/Sin[ArcTan[TanBetaInput]]}
};

,

MINPAR={
  {1,Lambda1Input},
  {2,Lambda2Input},
  {3,Lambda3Input},
  {4,Lambda4Input},
  {5,Lambda5Input},
  {6,Lambda6Input},
  {7,Lambda7Input},
  {8,Lambda8Input},
  {9,Lambda9Input},
  {10,Lambda10Input},
  {11,Lambda11Input},
  {12,Mu2Input},
  {13,mPhi22Input},
  {14,TanAlphaInput},
  {15,TanBetaInput},
  {16,gH2Input},
  {17,MZpMass}
};

ParametersToSolveTadpoles = {\[Mu]1, mH2, mHx2, mPhi21};

BoundaryLowScaleInput={
 {gH2, gH2Input},
 {vu, 2*MZpMass/Sqrt[gH1^2+gH2Input^2]*Sin[ArcTan[TanAlphaInput]]},
 {vd, 2*MZpMass/Sqrt[gH1^2+gH2Input^2]*Cos[ArcTan[TanAlphaInput]]},
 {lamQ, LHInput[lamQ]},
 {lamL, LHInput[lamL]}, 
 {lamQp, LHInput[lamQp]},
 {lamLp, LHInput[lamLp]},
 {mQ, LHInput[mQ]},
 {mL, LHInput[mL]},
 {Yut, LHInput[Yut]},
 {Ydt, LHInput[Ydt]},
 {Yet, LHInput[Yet]},
 {\[Lambda]1, Lambda1Input},
 {\[Lambda]2, Lambda2Input},
 {\[Lambda]3, Lambda3Input},
 {\[Lambda]4, Lambda4Input},
 {\[Lambda]5, Lambda5Input},
 {\[Lambda]6, Lambda6Input},
 {\[Lambda]7, Lambda7Input},
 {\[Lambda]8, Lambda8Input},
 {\[Lambda]9, Lambda9Input},
 {\[Lambda]10, Lambda10Input},
 {\[Lambda]11, Lambda11Input},
 {\[Mu]2 , Mu2Input},
 {mPhi22, mPhi22Input}
};


(* Matching to the SM at M_Z (current SARAH). Without this block SARAH uses the default
   {{v,vSM},{Ye,YeSM},{Yd,YdSM},{Yu,YuSM},{g1,g1SM},{g2,g2SM},{g3,g3SM}}, which refers to g1
   (absent here: the hypercharge coupling is gp) and would overwrite v with vSM.
   SM Yukawas: as in DarkBS, fixed from the SM fermion masses through H (v = vSM Sin[beta]),
   neglecting the mixing with the vector-like fermions. Yut, Ydt, Yet remain inputs.
   Everything that depends on vSM, g1SM, g2SM or g3SM must be here: those variables are not
   available in the routine that applies BoundaryLowScaleInput. The heavy VEVs must NOT be here:
   SARAH solves the VEV matching conditions for vSM and the angles (TanBeta), and an extra VEV
   equation makes that system unsolvable ("Part 1 of {} does not exist").
   g2 (additional SPheno variable, see top) is defined from gH1 and gH2, not matched to g2SM;
   the gH1 given here makes both equal. *)
DEFINITION[MatchingConditions]={
 {v, vSM*Sin[ArcTan[TanBetaInput]]},
 {vx, vSM*Cos[ArcTan[TanBetaInput]]},
 {gp, g1SM},
 {gH1, g2SM*gH2Input/Sqrt[gH2Input^2-g2SM^2]},
 {gH2, gH2Input},
 {g2, gH1*gH2/Sqrt[gH1^2+gH2^2]},
 {g3, g3SM},
 {Yu, YuSM/Sin[ArcTan[TanBetaInput]]},
 {Yd, YdSM/Sin[ArcTan[TanBetaInput]]},
 {Ye, YeSM/Sin[ArcTan[TanBetaInput]]}
};

];

ListDecayParticles = {Fu, Fe, Fd, Fv, hh, Ah, Hpm, VZp, VWpp};
ListDecayParticles3B = {{Fu,"Fu.f90"},{Fe,"Fe.f90"},{Fd,"Fd.f90"}};
