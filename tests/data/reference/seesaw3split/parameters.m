ParameterDefinitions = {

  (* New parameters: Sigma_k masses and Yukawas *)

  {MS1,   { Real -> True, Description -> "Sigma1 Majorana mass", LaTeX -> "M_1",    LesHouches -> {MSIG,1}, OutputName -> MS1 }},
  {MS2,   { Real -> True, Description -> "Sigma2 Majorana mass", LaTeX -> "M_2",    LesHouches -> {MSIG,2}, OutputName -> MS2 }},
  {MS3,   { Real -> True, Description -> "Sigma3 Majorana mass", LaTeX -> "M_3",    LesHouches -> {MSIG,3}, OutputName -> MS3 }},
  {MS12,  { Real -> True, Description -> "Sigma1-Sigma2 mass",   LaTeX -> "M_{12}", LesHouches -> {MSIG,12}, OutputName -> MS12 }},
  {MS13,  { Real -> True, Description -> "Sigma1-Sigma3 mass",   LaTeX -> "M_{13}", LesHouches -> {MSIG,13}, OutputName -> MS13 }},
  {MS23,  { Real -> True, Description -> "Sigma2-Sigma3 mass",   LaTeX -> "M_{23}", LesHouches -> {MSIG,23}, OutputName -> MS23 }},

  {YS1,   { Description -> "Sigma1 Yukawa", LaTeX -> "Y_1", LesHouches -> Y1SIG, OutputName -> YS1 }},
  {YS2,   { Description -> "Sigma2 Yukawa", LaTeX -> "Y_2", LesHouches -> Y2SIG, OutputName -> YS2 }},
  {YS3,   { Description -> "Sigma3 Yukawa", LaTeX -> "Y_3", LesHouches -> Y3SIG, OutputName -> YS3 }},

  {UV,   { Description -> "Neutrino-Mixing-Matrix",
           LaTeX -> "U^V",
           LesHouches -> UVMIX,
           OutputName -> UV }},

  (* SM parameters *)

  {g1,        { Description -> "Hypercharge-Coupling"}},
  {g2,        { Description -> "Left-Coupling"}},
  {g3,        { Description -> "Strong-Coupling"}},
  {AlphaS,    { Description -> "Alpha Strong"}},
  {e,         { Description -> "electric charge"}},

  {Gf,        { Description -> "Fermi's constant"}},
  {aEWinv,    { Description -> "inverse weak coupling constant at mZ"}},

  {Yu,        { Description -> "Up-Yukawa-Coupling",
                DependenceNum -> Sqrt[2]/v* {{Mass[Fu,1],0,0},
                                             {0, Mass[Fu,2],0},
                                             {0, 0, Mass[Fu,3]}}}},

  {Yd,        { Description -> "Down-Yukawa-Coupling",
                DependenceNum -> Sqrt[2]/v* {{Mass[Fd,1],0,0},
                                             {0, Mass[Fd,2],0},
                                             {0, 0, Mass[Fd,3]}}}},

  {Ye,        { Description -> "Lepton-Yukawa-Coupling",
                DependenceNum -> Sqrt[2]/v* {{Mass[Fe,1],0,0},
                                             {0, Mass[Fe,2],0},
                                             {0, 0, Mass[Fe,3]}}}},

  {mu2,       { Description -> "SM Mu Parameter",
                OutputName -> m2SM }},

  {\[Lambda], { Description -> "SM Higgs Selfcouplings",
                DependenceNum -> Mass[hh]^2/(v^2)}},

  {v,         { Description -> "EW-VEV",
                DependenceNum -> Sqrt[4*Mass[VWp]^2/(g2^2)],
                DependenceSPheno -> None }},

  {mH2,       { Description -> "SM Higgs Mass Parameter"}},

  {ThetaW,    { Description -> "Weinberg-Angle",
                DependenceNum -> ArcSin[Sqrt[1 - Mass[VWp]^2/Mass[VZ]^2]] }},

  {ZZ,        { Description -> "Photon-Z Mixing Matrix"}},
  {ZW,        { Description -> "W Mixing Matrix",
                Dependence -> 1/Sqrt[2] {{1, 1},
                                         {\[ImaginaryI], -\[ImaginaryI]}} }},

  {Vu,        { Description -> "Left-Up-Mixing-Matrix"}},
  {Vd,        { Description -> "Left-Down-Mixing-Matrix"}},
  {Uu,        { Description -> "Right-Up-Mixing-Matrix"}},
  {Ud,        { Description -> "Right-Down-Mixing-Matrix"}},
  {Ve,        { Description -> "Left-Lepton-Mixing-Matrix"}},
  {Ue,        { Description -> "Right-Lepton-Mixing-Matrix"}}

};
