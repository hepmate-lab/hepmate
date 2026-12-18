
(* ###############            EWSB       ################# *) 

ParticleDefinitions[EWSB] = { 

{Ah,{ 
     Description -> "Pseudo-Scalar Higgs", 
     FeynArtsNr -> 2, 
     LaTeX -> "A", 
     Mass -> {0, 0, LesHouches}, 
     OutputName -> "Ah", 
     PDG -> {0, 0, 53}   (* adjusted number of PDGs to number of generations  *), 
     ElectricCharge -> 0, 
     Width -> {0, 0, 0}}}, 

{Fd,{ 
     Description -> "Down-Quarks", 
     FeynArtsNr -> 4, 
     LaTeX -> "d", 
     Mass -> {0.0035, 0.104, 4.2, LesHouches, LesHouches}, 
     OutputName -> "d", 
     PDG -> {1, 3, 5, 7, 56}   (* adjusted number of PDGs to number of generations  *), 
     ElectricCharge -> -1/3, 
     Width -> {0, 0, 0, 0, 0}}}, 

{Fe,{ 
     Description -> "Leptons", 
     FeynArtsNr -> 2, 
     LaTeX -> "e", 
     Mass -> {0.000511, 0.105, 1.776, LesHouches, LesHouches}, 
     OutputName -> "e", 
     PDG -> {11, 13, 15, 17, 58}   (* adjusted number of PDGs to number of generations  *), 
     ElectricCharge -> -1, 
     Width -> {0, 0, 0, 0, 0}}}, 

{Fu,{ 
     Description -> "Up-Quarks", 
     FeynArtsNr -> 3, 
     LaTeX -> "u", 
     Mass -> {0.0015, 1.27, 171.2, LesHouches, LesHouches}, 
     OutputName -> "u", 
     PDG -> {2, 4, 6, 8, 60}   (* adjusted number of PDGs to number of generations  *), 
     ElectricCharge -> 2/3, 
     Width -> {0, 0, 1.51, 0, 0}}}, 

{Fv,{ 
     Description -> "Neutrinos", 
     FeynArtsNr -> 1, 
     LaTeX -> "\\nu", 
     Mass -> LesHouches,  (* computed for all 7 states: 3 massless + 2 Dirac pairs ~ mL *)
     OutputName -> "nu", 
     PDG -> {12, 14, 16, 18, 20, 63, 64}   (* adjusted number of PDGs to number of generations  *), 
     ElectricCharge -> 0, 
     Width -> {0, 0, 0, 0, 0, 0, 0}}}, 

{gG,{ 
     Description -> "Gluon Ghost", 
     FeynArtsNr -> 5, 
     LaTeX -> "\\eta^G", 
     Mass -> 0, 
     OutputName -> "gG", 
     PDG -> {0}, 
     ElectricCharge -> 0, 
     Width -> 0}}, 

{gP,{ 
     Description -> "Photon Ghost", 
     FeynArtsNr -> 1, 
     LaTeX -> "\\eta^{\\gamma}", 
     Mass -> 0, 
     OutputName -> "gA", 
     PDG -> {0}   (* adjusted number of PDGs to number of generations  *), 
     ElectricCharge -> 0, 
     Width -> 0}}, 

{gZ,{ 
     Description -> "Z-Boson Ghost", 
     FeynArtsNr -> 2, 
     LaTeX -> "\\eta^Z", 
     Mass -> Mass[VZ], 
     OutputName -> "gZ", 
     PDG -> {0}   (* adjusted number of PDGs to number of generations  *), 
     ElectricCharge -> 0, 
     Width -> Automatic}}, 

{gZp,{ 
     Description -> "Z'-Ghost", 
     FeynArtsNr -> 10, 
     LaTeX -> "\\eta^{Z'}", 
     Mass -> Automatic, 
     OutputName -> "gZp", 
     PDG -> {0}   (* adjusted number of PDGs to number of generations  *), 
     ElectricCharge -> 0, 
     Width -> 0}}, 

{hh,{ 
     Description -> "Higgs", 
     FeynArtsNr -> 1, 
     LaTeX -> "h", 
     Mass -> LesHouches, 
     OutputName -> "h", 
     PDG -> {25, 35, 67}   (* adjusted number of PDGs to number of generations  *), 
     ElectricCharge -> 0, 
     Width -> Automatic}}, 

{VG,{ 
     Description -> "Gluon", 
     FeynArtsNr -> 5, 
     LaTeX -> "g", 
     Mass -> 0, 
     OutputName -> "g", 
     PDG -> {21}, 
     ElectricCharge -> 0, 
     Width -> 0}}, 

{VP,{ 
     Description -> "Photon", 
     FeynArtsNr -> 1, 
     LaTeX -> "\\gamma", 
     Mass -> 0, 
     OutputName -> "A", 
     PDG -> {22}, 
     ElectricCharge -> 0, 
     Width -> 0}}, 

{VWp,{ 
     Description -> "W+ - Boson", 
     Goldstone -> Hpm[{1}], 
     FeynArtsNr -> 3, 
     LaTeX -> {"W^+","W^-"}, 
     Mass -> Dependence, 
     MassDependence -> Sqrt[Mass[VZ]^2/2 + Sqrt[-((Pi*Mass[VZ]^2)/(Sqrt[2]*aEWinv*Gf)) + Mass[VZ]^4/4]], 
     OutputName -> {"Wp","Wm"}, 
     PDG -> {24}, 
     ElectricCharge -> 1, 
     Width -> 2.141}}, 

{gWp,  { Description -> "Positive W+ - Boson Ghost"}}, 
{gWpC, { Description -> "Negative W+ - Boson Ghost" }},

{VWpp, { Description -> "W+ - Boson prime",
	       PDG -> {224},
	       PDG.IX ->{220000601},
	       Width -> External, 
	       Mass -> LesHouches, 
	       FeynArtsNr -> 11,
	       ElectricCharge -> 1,
	       Goldstone -> Hpm[{2}], 
	       LaTeX -> {"{W^\\prime}^+","{W^\\prime}^-"},
	       OutputName -> {"Wpp","Wmp"} }},

{gWpp, { Description -> "Positive W-Boson prime Ghost", 
		PDG -> 0,
		PDG.IX -> 0,
		Mass -> Mass[VWpp],
		FeynArtsNr -> 4,
		ElectricCharge -> 1,
		LaTeX -> "{\\eta^\\prime}+",
		OutputName -> "gWpp" }},
{gWppC, { Description -> "Negative W-Boson prime Ghost",
		PDG -> 0,
		PDG.IX -> 0,
		Mass -> Mass[VWpp],
		FeynArtsNr -> 3,
		ElectricCharge -> -1,
		LaTeX -> "{\\eta^\\prime}-",
		OutputName -> "gWpm" }},  

{VZ,{ 
     Description -> "Z-Boson", 
     Goldstone -> Ah[{1}], 
     FeynArtsNr -> 2, 
     LaTeX -> "Z", 
     Mass -> 91.1876, 
     OutputName -> "Z", 
     PDG -> {23}, 
     ElectricCharge -> 0, 
     Width -> 2.4952}}, 

{VZp,{ 
     Description -> "Z'-Boson", 
     Goldstone -> Ah[{2}], 
     FeynArtsNr -> 10, 
     LaTeX -> "{Z'}", 
     Mass -> LesHouches, 
     OutputName -> "Zp", 
     PDG -> {31}, 
     ElectricCharge -> 0, 
     Width -> Automatic}}, 

{Hpm,{ 
     Description -> "Charged Higgs", 
     FeynArtsNr -> 17   (* auto generated FeynArts number *), 
     LaTeX -> "{H}^{\\pm}"   (* auto generated LaTeX name *), 
     Mass ->  {0, 0, LesHouches}, 
     OutputName -> "hpm"   (* auto generated Output name *), 
     PDG -> {0, 0, 81}   (* auto generated PDGs  *), 
     ElectricCharge -> -1, 
     Width -> Automatic}} 
}; 



(* ###############            GaugeES       ################# *) 

ParticleDefinitions[GaugeES] = { 

{gB,{ 
     Description -> "B-Boson Ghost", 
     FeynArtsNr -> 1, 
     LaTeX -> "\\eta^B", 
     Mass -> 0, 
     OutputName -> "gB", 
     PDG -> {0}, 
     Width -> 0}}, 

{gG,{ 
     Description -> "Gluon Ghost", 
     FeynArtsNr -> 5, 
     LaTeX -> "\\eta^G", 
     Mass -> 0, 
     OutputName -> "gG", 
     PDG -> {0}, 
     ElectricCharge -> 0, 
     Width -> 0}}, 

{gWB,{ 
     Description -> "W-Boson Ghost", 
     FeynArtsNr -> 2, 
     LaTeX -> "\\eta^W", 
     Mass -> 0, 
     OutputName -> "gW", 
     PDG -> {0}   (* adjusted number of PDGs to number of generations  *), 
     Width -> 0}}, 

{H0,{ 
     FeynArtsNr -> 1, 
     LaTeX -> "H^0", 
     Mass -> Automatic, 
     OutputName -> "H0", 
     PDG -> {0}, 
     Width -> 0}}, 

{Hp,{ 
     Description -> "Charged Higgs (gauge eigenstate)",  (* "Charged Higgs" identifies the EWSB state Hpm *)
     FeynArtsNr -> 3, 
     LaTeX -> {"H^+","H^-"}, 
     Mass -> {0}, 
     OutputName -> {"Hp","Hm"}, 
     PDG -> {0}, 
     ElectricCharge -> -1, 
     Width -> {0}}}, 

{VB,{ 
     Description -> "B-Boson", 
     FeynArtsNr -> 1, 
     LaTeX -> "B", 
     Mass -> 0, 
     OutputName -> "B", 
     PDG -> {0}, 
     Width -> 0}}, 

{VG,{ 
     Description -> "Gluon", 
     FeynArtsNr -> 5, 
     LaTeX -> "g", 
     Mass -> 0, 
     OutputName -> "g", 
     PDG -> {21}, 
     ElectricCharge -> 0, 
     Width -> 0}}, 

{VWB,{ 
     Description -> "W-Bosons", 
     FeynArtsNr -> 2, 
     LaTeX -> "W", 
     Mass -> 0, 
     OutputName -> "W", 
     PDG -> {0, 24, 25}   (* adjusted number of PDGs to number of generations  *), 
     Width -> 0}}, 

{dL,{ 
     FeynArtsNr -> 6   (* auto generated FeynArts number *), 
     LaTeX -> "d_L"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "dl"   (* auto generated Output name *), 
     PDG -> {29, 30, 31}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{dL4,{ 
     FeynArtsNr -> 8   (* auto generated FeynArts number *), 
     LaTeX -> "D_L"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "dl4"   (* auto generated Output name *), 
     PDG -> {34, 35}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{dR,{ 
     FeynArtsNr -> 10   (* auto generated FeynArts number *), 
     LaTeX -> "d_R"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "dr"   (* auto generated Output name *), 
     PDG -> {39, 40, 41}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{dR4,{ 
     FeynArtsNr -> 12   (* auto generated FeynArts number *), 
     LaTeX -> "D_R"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "dr4"   (* auto generated Output name *), 
     PDG -> {44, 45}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{eL,{ 
     FeynArtsNr -> 14   (* auto generated FeynArts number *), 
     LaTeX -> "e_L"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "el"   (* auto generated Output name *), 
     PDG -> {49, 50, 51}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{eL4,{ 
     FeynArtsNr -> 16   (* auto generated FeynArts number *), 
     LaTeX -> "E_L"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "el4"   (* auto generated Output name *), 
     PDG -> {54, 55}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{eR,{ 
     FeynArtsNr -> 18   (* auto generated FeynArts number *), 
     LaTeX -> "e_R"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "er"   (* auto generated Output name *), 
     PDG -> {59, 60, 61}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{eR4,{ 
     FeynArtsNr -> 20   (* auto generated FeynArts number *), 
     LaTeX -> "E_R"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "er4"   (* auto generated Output name *), 
     PDG -> {64, 65}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{gWX,{ 
     FeynArtsNr -> 22   (* auto generated FeynArts number *), 
     LaTeX -> "\\eta_{WX}"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "gwx"   (* auto generated Output name *), 
     PDG -> {0}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{Hx0,{ 
     FeynArtsNr -> 24   (* auto generated FeynArts number *), 
     LaTeX -> "{\\phi}^{\\prime 0}"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "hx0"   (* auto generated Output name *), 
     PDG -> {67}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{Hxp,{ 
     FeynArtsNr -> 26   (* auto generated FeynArts number *), 
     LaTeX -> "{\\phi}^{\\prime +}"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "hxp"   (* auto generated Output name *), 
     PDG -> {69}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{Phid0,{ 
     FeynArtsNr -> 28   (* auto generated FeynArts number *), 
     LaTeX -> "{{\\phi}_{d}}^0"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "phid0"   (* auto generated Output name *), 
     PDG -> {71}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{Phidm,{ 
     FeynArtsNr -> 30   (* auto generated FeynArts number *), 
     LaTeX -> "{\\phi}_{d}^-"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "phidm"   (* auto generated Output name *), 
     PDG -> {73}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{Phiu0,{ 
     FeynArtsNr -> 32   (* auto generated FeynArts number *), 
     LaTeX -> "{{\\phi}_{u}}^0"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "phiu0"   (* auto generated Output name *), 
     PDG -> {75}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{Phiup,{ 
     FeynArtsNr -> 34   (* auto generated FeynArts number *), 
     LaTeX -> "{\\phi}_{u}^+"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "phiup"   (* auto generated Output name *), 
     PDG -> {77}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{uL,{ 
     FeynArtsNr -> 36   (* auto generated FeynArts number *), 
     LaTeX -> "u_L"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "ul"   (* auto generated Output name *), 
     PDG -> {81, 82, 83}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{uL4,{ 
     FeynArtsNr -> 38   (* auto generated FeynArts number *), 
     LaTeX -> "U_L"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "ul4"   (* auto generated Output name *), 
     PDG -> {86, 87}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{uR,{ 
     FeynArtsNr -> 40   (* auto generated FeynArts number *), 
     LaTeX -> "u_R"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "ur"   (* auto generated Output name *), 
     PDG -> {91, 92, 93}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{uR4,{ 
     FeynArtsNr -> 42   (* auto generated FeynArts number *), 
     LaTeX -> "U_R"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "ur4"   (* auto generated Output name *), 
     PDG -> {96, 97}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{vL,{ 
     FeynArtsNr -> 44   (* auto generated FeynArts number *), 
     LaTeX -> "\\nu_{L}"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "vl"   (* auto generated Output name *), 
     PDG -> {101, 102, 103}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{vL4,{ 
     FeynArtsNr -> 46   (* auto generated FeynArts number *), 
     LaTeX -> "N_{L}"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "vl4"   (* auto generated Output name *), 
     PDG -> {106, 107}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{vR4,{ 
     FeynArtsNr -> 48   (* auto generated FeynArts number *), 
     LaTeX -> "N_{R}"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "vr4"   (* auto generated Output name *), 
     PDG -> {110, 111}   (* auto generated PDGs  *), 
     Width -> Automatic}}, 

{VWX,{ 
     FeynArtsNr -> 50   (* auto generated FeynArts number *), 
     LaTeX -> "WX"   (* auto generated LaTeX name *), 
     Mass -> LesHouches, 
     OutputName -> "vwx"   (* auto generated Output name *), 
     PDG -> {115, 116, 117}   (* auto generated PDGs  *), 
     Width -> Automatic}} 
}; 



(* ###############            Weyl Spinors and intermediate states       ################# *) 

WeylFermionAndIndermediate = { 

{dL,{ 
     LaTeX -> "d_L"}}, 

{uL,{ 
     LaTeX -> "u_L"}}, 

{eL,{ 
     LaTeX -> "e_L"}}, 

{vL,{ 
     LaTeX -> "\\nu_L"}}, 

{dR,{ 
     LaTeX -> "d_R"}}, 

{uR,{ 
     LaTeX -> "u_R"}}, 

{eR,{ 
     LaTeX -> "e_R"}}, 

{DL,{ 
     LaTeX -> "D_L"}}, 

{DR,{ 
     LaTeX -> "D_R"}}, 

{UL,{ 
     LaTeX -> "U_L"}}, 

{UR,{ 
     LaTeX -> "U_R"}}, 

{EL,{ 
     LaTeX -> "E_L"}}, 

{ER,{ 
     LaTeX -> "E_R"}}, 

{H,{ 
     LaTeX -> "H"}}, 

{q,{ 
     LaTeX -> "q"}}, 

{eL4,{ 
     LaTeX -> "E_L"   (* auto generated LaTeX name *)}}, 

{vL4,{ 
     LaTeX -> "N_L"   (* auto generated LaTeX name *)}}, 

{eR4,{ 
     LaTeX -> "E_R"   (* auto generated LaTeX name *)}}, 

{vR4,{ 
     LaTeX -> "N_R"   (* auto generated LaTeX name *)}}, 

{dL4,{ 
     LaTeX -> "D_L"   (* auto generated LaTeX name *)}}, 

{uL4,{ 
     LaTeX -> "U_L"   (* auto generated LaTeX name *)}}, 

{dR4,{ 
     LaTeX -> "D_R"   (* auto generated LaTeX name *)}}, 

{uR4,{ 
     LaTeX -> "U_R"   (* auto generated LaTeX name *)}}, 

{VL,{ 
     LaTeX -> "V_L"   (* auto generated LaTeX name *)}}, 

{sigmaH,{ 
     LaTeX -> "{\\sigma}_{h}"   (* auto generated LaTeX name *)}}, 

{phiH,{ 
     LaTeX -> "{\\phi}_{h}"   (* auto generated LaTeX name *)}}, 

{sigmax,{ 
     LaTeX -> "{\\sigma}_{x}"   (* auto generated LaTeX name *)}}, 

{phix,{ 
     LaTeX -> "{\\phi}_{x}"   (* auto generated LaTeX name *)}}, 

{sigmad,{ 
     LaTeX -> "{\\sigma}_{d}"   (* auto generated LaTeX name *)}}, 

{phid,{ 
     LaTeX -> "{\\phi}_{d}"   (* auto generated LaTeX name *)}}, 

{sigmau,{ 
     LaTeX -> "{\\sigma}_{u}"   (* auto generated LaTeX name *)}}, 

{phiu,{ 
     LaTeX -> "{\\phi}_{u}"   (* auto generated LaTeX name *)}}, 

{d,{ 
     LaTeX -> "d"   (* auto generated LaTeX name *)}}, 

{e,{ 
     LaTeX -> "e"   (* auto generated LaTeX name *)}}, 

{Hx,{ 
     LaTeX -> "\\phi^\\prime"   (* auto generated LaTeX name *)}}, 

{l,{ 
     LaTeX -> "l"   (* auto generated LaTeX name *)}}, 

{lL,{ 
     LaTeX -> "l_L"   (* auto generated LaTeX name *)}}, 

{lR,{ 
     LaTeX -> "l_R"   (* auto generated LaTeX name *)}}, 

{Phi,{ 
     LaTeX -> "\\Phi"   (* auto generated LaTeX name *)}}, 

{qL,{ 
     LaTeX -> "q_L"   (* auto generated LaTeX name *)}}, 

{qR,{ 
     LaTeX -> "q_R"   (* auto generated LaTeX name *)}}, 

{u,{ 
     LaTeX -> "u"   (* auto generated LaTeX name *)}}, 

{VB,{ 
     LaTeX -> "B"   (* auto generated LaTeX name *)}}, 

{VG,{ 
     LaTeX -> "G"   (* auto generated LaTeX name *)}}, 

{VWB,{ 
     LaTeX -> "WB"   (* auto generated LaTeX name *)}}, 

{VWX,{ 
     LaTeX -> "WX"   (* auto generated LaTeX name *)}} 
}; 




