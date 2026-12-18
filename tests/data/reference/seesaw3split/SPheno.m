OnlyLowEnergySPheno = True;

MINPAR = {
   {1, LambdaIN},
   {2, MS1Input},  {3, MS2Input},  {4, MS3Input},
   {5, MS12Input}, {6, MS13Input}, {7, MS23Input}
};

ParametersToSolveTadpoles = {mu2};

BoundaryLowScaleInput = {
  {\[Lambda], LambdaIN},
  {MS1, MS1Input}, {MS2, MS2Input}, {MS3, MS3Input},
  {MS12, MS12Input}, {MS13, MS13Input}, {MS23, MS23Input},
  {YS1, LHInput[YS1]},
  {YS2, LHInput[YS2]},
  {YS3, LHInput[YS3]}
};

DEFINITION[MatchingConditions] = {
  {v,  vSM},
  {Ye, YeSM},
  {Yd, YdSM},
  {Yu, YuSM},
  {g1, g1SM},
  {g2, g2SM},
  {g3, g3SM}
};


ListDecayParticles = {Fu, Fe, Fd, Fv, hh};
ListDecayParticles3B = {{Fu, "Fu.f90"}, {Fe, "Fe.f90"}, {Fd, "Fd.f90"}};

DefaultInputValues = {LambdaIN -> 0.27};
