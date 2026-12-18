ParticleDefinitions[GaugeES] = {

  (* Triplet components (gauge eigenstates) *)

  {T10, { Description -> "Neutral triplet fermion 1",  LaTeX -> "\\Sigma_1^0", OutputName -> "T10" }},
  {T1p, { Description -> "Positive triplet fermion 1", LaTeX -> "\\Sigma_1^+", OutputName -> "T1p" }},
  {T1m, { Description -> "Negative triplet fermion 1", LaTeX -> "\\Sigma_1^-", OutputName -> "T1m" }},
  {T20, { Description -> "Neutral triplet fermion 2",  LaTeX -> "\\Sigma_2^0", OutputName -> "T20" }},
  {T2p, { Description -> "Positive triplet fermion 2", LaTeX -> "\\Sigma_2^+", OutputName -> "T2p" }},
  {T2m, { Description -> "Negative triplet fermion 2", LaTeX -> "\\Sigma_2^-", OutputName -> "T2m" }},
  {T30, { Description -> "Neutral triplet fermion 3",  LaTeX -> "\\Sigma_3^0", OutputName -> "T30" }},
  {T3p, { Description -> "Positive triplet fermion 3", LaTeX -> "\\Sigma_3^+", OutputName -> "T3p" }},
  {T3m, { Description -> "Negative triplet fermion 3", LaTeX -> "\\Sigma_3^-", OutputName -> "T3m" }},

  (* SM *)

  {H0,    { PDG -> {0},
            Width -> 0,
            Mass -> Automatic,
            FeynArtsNr -> 1,
            LaTeX -> "H^0",
            OutputName -> "H0" }},

  {Hp,    { PDG -> {0},
            Width -> 0,
            Mass -> Automatic,
            FeynArtsNr -> 2,
            LaTeX -> "H^+",
            OutputName -> "Hp" }},

  {VB,    { Description -> "B-Boson"}},
  {VG,    { Description -> "Gluon"}},
  {VWB,   { Description -> "W-Bosons"}},
  {gB,    { Description -> "B-Boson Ghost"}},
  {gG,    { Description -> "Gluon Ghost" }},
  {gWB,   { Description -> "W-Boson Ghost"}}
};


ParticleDefinitions[EWSB] = {

  (* Reserved SARAH descriptions: they identify the special particles *)

  {hh,    { Description -> "Higgs",
            PDG -> {25},
            PDG.IX -> {101000001} }},

  {Ah,    { Description -> "Pseudo-Scalar Higgs",
            PDG -> {0},
            PDG.IX -> {0},
            Mass -> {0},
            Width -> {0} }},

  {Hp,    { Description -> "Charged Higgs",
            PDG -> {0},
            PDG.IX -> {0},
            Width -> {0},
            Mass -> {0},
            ElectricCharge -> 1,
            LaTeX -> {"H^+","H^-"},
            OutputName -> {"Hp","Hm"} }},

  {VP,    { Description -> "Photon"}},
  {VZ,    { Description -> "Z-Boson",
            Goldstone -> Ah }},
  {VG,    { Description -> "Gluon" }},
  {VWp,   { Description -> "W+ - Boson",
            Goldstone -> Hp }},
  {gP,    { Description -> "Photon Ghost"}},
  {gWp,   { Description -> "Positive W+ - Boson Ghost"}},
  {gWpC,  { Description -> "Negative W+ - Boson Ghost" }},
  {gZ,    { Description -> "Z-Boson Ghost" }},
  {gG,    { Description -> "Gluon Ghost" }},

  {Fd,    { Description -> "Down-Quarks"}},
  {Fu,    { Description -> "Up-Quarks"}},

  (* Charged leptons mixed with Sigma^-: 3 + 3 Dirac states *)
  {Fe,    { Description -> "Leptons",
            PDG -> {11, 13, 15, 8000011, 8000013, 8000015},
            ElectricCharge -> -1 }},

  (* Neutrinos mixed with Sigma^0: 3 + 3 Majorana states *)
  {Fv,    { Description -> "Neutrinos",
            PDG -> {12, 14, 16, 8000012, 8000014, 8000016},
            ElectricCharge -> 0 }}
};


WeylFermionAndIndermediate = {

  {H,     { PDG -> {0},
            Width -> 0,
            Mass -> Automatic,
            LaTeX -> "H",
            OutputName -> "" }},

  {Sig1,  { LaTeX -> "\\Sigma_1" }},
  {Sig2,  { LaTeX -> "\\Sigma_2" }},
  {Sig3,  { LaTeX -> "\\Sigma_3" }},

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
  {UL,    { LaTeX -> "U_L" }},
  {VL,    { LaTeX -> "\\nu" }}
};
