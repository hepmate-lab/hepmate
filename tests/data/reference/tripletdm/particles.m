ParticleDefinitions[GaugeES] = {
  {Sig0,  { Description -> "Neutral triplet fermion (gauge eigenstate)",  LaTeX -> "\\Sigma^0", OutputName -> "Sig0" }},
  {Sigp,  { Description -> "Positive triplet fermion (gauge eigenstate)", LaTeX -> "\\Sigma^+", OutputName -> "Sigp" }},
  {Sigm,  { Description -> "Negative triplet fermion (gauge eigenstate)", LaTeX -> "\\Sigma^-", OutputName -> "Sigm" }},
  {H0,    { PDG -> {0}, Width -> 0, Mass -> Automatic, FeynArtsNr -> 1, LaTeX -> "H^0", OutputName -> "H0" }},
  {Hp,    { PDG -> {0}, Width -> 0, Mass -> Automatic, FeynArtsNr -> 2, LaTeX -> "H^+", OutputName -> "Hp" }},
  {VB,    { Description -> "B-Boson"}},
  {VG,    { Description -> "Gluon"}},
  {VWB,   { Description -> "W-Bosons"}},
  {gB,    { Description -> "B-Boson Ghost"}},
  {gG,    { Description -> "Gluon Ghost" }},
  {gWB,   { Description -> "W-Boson Ghost"}}
};

ParticleDefinitions[EWSB] = {
  {hh,    { Description -> "Higgs", PDG -> {25}, PDG.IX -> {101000001} }},
  {Ah,    { Description -> "Pseudo-Scalar Higgs", PDG -> {0}, PDG.IX -> {0}, Mass -> {0}, Width -> {0} }},
  {Hp,    { Description -> "Charged Higgs", PDG -> {0}, PDG.IX -> {0}, Width -> {0}, Mass -> {0},
            ElectricCharge -> 1, LaTeX -> {"H^+","H^-"}, OutputName -> {"Hp","Hm"} }},
  {VP,    { Description -> "Photon"}},
  {VZ,    { Description -> "Z-Boson", Goldstone -> Ah }},
  {VG,    { Description -> "Gluon" }},
  {VWp,   { Description -> "W+ - Boson", Goldstone -> Hp }},
  {gP,    { Description -> "Photon Ghost"}},
  {gWp,   { Description -> "Positive W+ - Boson Ghost"}},
  {gWpC,  { Description -> "Negative W+ - Boson Ghost" }},
  {gZ,    { Description -> "Z-Boson Ghost" }},
  {gG,    { Description -> "Gluon Ghost" }},
  {Fd,    { Description -> "Down-Quarks"}},
  {Fu,    { Description -> "Up-Quarks"}},
  {Fe,    { Description -> "Leptons" }},
  {Fv,    { Description -> "Neutrinos" }},

  {FSig,  { Description -> "Charged triplet fermion",
            PDG -> {9000024}, Mass -> Automatic, Width -> Automatic,
            ElectricCharge -> -1, FeynArtsNr -> 101,
            LaTeX -> "\\Sigma^-", OutputName -> "SigC" }},
  {Chi,   { Description -> "Neutral triplet fermion",
            PDG -> {9000022}, Mass -> Automatic, Width -> Automatic,
            ElectricCharge -> 0, FeynArtsNr -> 102,
            LaTeX -> "\\Sigma^0", OutputName -> "SigN" }}
};

WeylFermionAndIndermediate = {
  {H,     { PDG -> {0}, Width -> 0, Mass -> Automatic, LaTeX -> "H", OutputName -> "" }},
  {Sig,   { LaTeX -> "\\Sigma" }},
  {dR,    { LaTeX -> "d_R" }},
  {eR,    { LaTeX -> "e_R" }},
  {l,     { LaTeX -> "l" }},
  {uR,    { LaTeX -> "u_R" }},
  {q,     { LaTeX -> "q" }},
  {eL,    { LaTeX -> "e_L" }},
  {dL,    { LaTeX -> "d_L" }},
  {uL,    { LaTeX -> "u_L" }},
  {vL,    { LaTeX -> "\\nu_L" }},
  {DR,    { LaTeX -> "D_R" }},
  {ER,    { LaTeX -> "E_R" }},
  {UR,    { LaTeX -> "U_R" }},
  {EL,    { LaTeX -> "E_L" }},
  {DL,    { LaTeX -> "D_L" }},
  {UL,    { LaTeX -> "U_L" }}
};
