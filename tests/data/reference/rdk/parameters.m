
ParameterDefinitions = { 

{AlphaS,    {Description -> "Alpha Strong"}},	
{e,         { Description -> "electric charge"}}, 
{Gf,        { Description -> "Fermi's constant"}},
{aEWinv,    { Description -> "inverse weak coupling constant at mZ"}},


{ThetaW,    { Description -> "Weinberg-Angle",
              DependenceNum -> ArcSin[Sqrt[1 - Mass[VWp]^2/Mass[VZ]^2]]}},
{g2,{ 
     Description -> "Left-Coupling", 
     Dependence -> None,  (* not in the Lagrangian; SPheno variable via AdditionalVariablesSPheno *)
     DependenceNum -> e*Csc[ThetaW], 
     DependenceOptional -> e*Csc[ThetaW], 
     DependenceSPheno -> gH1*gH2/Sqrt[gH1^2+gH2^2], 
     Real -> True, 
     LesHouches -> {gauge, 2}, 
     LaTeX -> "g_2", 
     OutputName -> g2}},

{g3,{ 
     Description -> "Strong-Coupling", 
     Dependence -> None, 
     DependenceNum -> 2*Sqrt[AlphaS]*Sqrt[Pi], 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> True, 
     LesHouches -> {gauge, 3}, 
     LaTeX -> "g_3", 
     OutputName -> g3}}, 

{lamL,{ 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> LAML, 
     LaTeX -> "\\lambda_L", 
     OutputName -> lamL}}, 

{lamQ,{ 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> LAMQ, 
     LaTeX -> "\\lambda_Q", 
     OutputName -> lamQ}}, 

{lamLp,{ 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> LAMLP, 
     LaTeX -> "\\lambda_L^\\prime", 
     OutputName -> lamLp}}, 

{lamQp,{ 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> LAMQP, 
     LaTeX -> "\\lambda_Q^\\prime", 
     OutputName -> lamQp}}, 

{mH2,{ 
     Description -> "SM Higgs Mass Parameter", 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> {SM, 3}, 
     LaTeX -> "m_H^2", 
     OutputName -> mH2}}, 

{Ud,{ 
     Description -> "Right-Down-Mixing-Matrix", 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> UDRMIX, 
     LaTeX -> "U^d_R", 
     OutputName -> ZDR}}, 

{Ue,{ 
     Description -> "Right-Lepton-Mixing-Matrix", 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> UERMIX, 
     LaTeX -> "U^e_R", 
     OutputName -> ZER}}, 

{Uu,{ 
     Description -> "Right-Up-Mixing-Matrix", 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> UURMIX, 
     LaTeX -> "U^u_R", 
     OutputName -> ZUR}}, 

{UV,{ 
     Description -> "Neutrino-Mixing-Matrix", 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> UVMIX, 
     LaTeX -> "U^V", 
     OutputName -> UV}}, 

{v,{ 
     Description -> "EW-VEV", 
     Dependence -> None, 
     DependenceNum -> 2*Mass[VWp]*Sqrt[gH1^2+gH2^2]/(gH1*gH2), 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> True, 
     LesHouches -> {HMIX, 3}, 
     LaTeX -> "v_{\\phi}", 
     OutputName -> v}}, 

{Vd,{ 
     Description -> "Left-Down-Mixing-Matrix", 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> UDLMIX, 
     LaTeX -> "U^d_L", 
     OutputName -> ZDL}}, 

{Ve,{ 
     Description -> "Left-Lepton-Mixing-Matrix", 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> UELMIX, 
     LaTeX -> "U^e_L", 
     OutputName -> ZEL}}, 

{Vu,{ 
     Description -> "Left-Up-Mixing-Matrix", 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> UULMIX, 
     LaTeX -> "U^u_L", 
     OutputName -> ZUL}}, 

{Yd,{ 
     Description -> "Down-Yukawa-Coupling", 
     Dependence -> None, 
     DependenceNum -> {{(Sqrt[2]*Mass[Fd, 1])/v, 0, 0}, {0, (Sqrt[2]*Mass[Fd, 2])/v, 0}, {0, 0, (Sqrt[2]*Mass[Fd, 3])/v}}, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> Yd, 
     LaTeX -> "Y_d", 
     OutputName -> Yd}}, 

{Ye,{ 
     Description -> "Lepton-Yukawa-Coupling", 
     Dependence -> None, 
     DependenceNum -> {{(Sqrt[2]*Mass[Fe, 1])/v, 0, 0}, {0, (Sqrt[2]*Mass[Fe, 2])/v, 0}, {0, 0, (Sqrt[2]*Mass[Fe, 3])/v}}, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> Ye, 
     LaTeX -> "Y_e", 
     OutputName -> Ye}}, 

{Yu,{ 
     Description -> "Up-Yukawa-Coupling", 
     Dependence -> None, 
     DependenceNum -> {{(Sqrt[2]*Mass[Fu, 1])/v, 0, 0}, {0, (Sqrt[2]*Mass[Fu, 2])/v, 0}, {0, 0, (Sqrt[2]*Mass[Fu, 3])/v}}, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> Yu, 
     LaTeX -> "Y_u", 
     OutputName -> Yu}}, 

{ZA,{ 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> True, 
     LesHouches -> PSEUDOSCALARMIX, 
     LaTeX -> "Z^A", 
     OutputName -> ZA}}, 

{ZH,{ 
     Description->"Scalar-Mixing-Matrix",
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> True, 
     LesHouches -> SCALARMIX, 
     LaTeX -> "Z^H", 
     OutputName -> ZH}}, 

{ZW,{ 
     Description -> "Extended W Mixing Matrix", 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LaTeX -> "ZW"  (* auto generated LaTeX name *), 
     OutputName -> zw  (* auto generated Output name *)}}, 

{ZZ,{ 
     Description -> "Extended Photon-Z Mixing Matrix", 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LaTeX -> "ZZ"  (* auto generated LaTeX name *), 
     OutputName -> zz  (* auto generated Output name *)}}, 

{gp,{ 
     Description -> "Hypercharge-Coupling",
     Real -> True, 
     LesHouches -> {RDK,1}  (* auto generated Les Houches entry *), 
     LaTeX -> "g^\\prime"  (* auto generated LaTeX name *), 
     OutputName -> gp  (* auto generated Output name *)}}, 

{gH2,{ 
     Real -> True, 
     LesHouches -> {RDK,2}  (* auto generated Les Houches entry *), 
     LaTeX -> "g_{2}"  (* auto generated LaTeX name *), 
     OutputName -> gh2  (* auto generated Output name *)}}, 

{gH1,{ 
     Real -> True, 
     LesHouches -> {RDK,3}  (* auto generated Les Houches entry *), 
     LaTeX -> "g_{1}"  (* auto generated LaTeX name *), 
     OutputName -> gh1  (* auto generated Output name *)}}, 

{mPhi21,{ 
     LesHouches -> {RDK,4}  (* auto generated Les Houches entry *), 
     LaTeX -> "{m}_{\\Phi}^{2}"  (* auto generated LaTeX name *), 
     OutputName -> mphi21  (* auto generated Output name *)}}, 

{mHx2,{ 
     Real -> False, 
     LesHouches -> {RDK,5}  (* auto generated Les Houches entry *), 
     LaTeX -> "m^2_{\\phi^\\prime}"  (* auto generated LaTeX name *), 
     OutputName -> mhx2  (* auto generated Output name *)}}, 

{\[Lambda]1,{ 
     LesHouches -> {RDK,6}  (* auto generated Les Houches entry *), 
     LaTeX -> "{\\lambda}_{1}"  (* auto generated LaTeX name *), 
     OutputName -> lam1  (* auto generated Output name *)}}, 

{\[Lambda]2,{ 
     LesHouches -> {RDK,7}  (* auto generated Les Houches entry *), 
     LaTeX -> "{\\lambda}_{2}"  (* auto generated LaTeX name *), 
     OutputName -> lam2  (* auto generated Output name *)}}, 

{\[Lambda]3,{ 
     LesHouches -> {RDK,8}  (* auto generated Les Houches entry *), 
     LaTeX -> "{\\lambda}_{3}"  (* auto generated LaTeX name *), 
     OutputName -> lam3  (* auto generated Output name *)}}, 

{\[Lambda]4,{ 
     LesHouches -> {RDK,9}  (* auto generated Les Houches entry *), 
     LaTeX -> "{\\lambda}_{4}"  (* auto generated LaTeX name *), 
     OutputName -> lam4  (* auto generated Output name *)}}, 

{\[Lambda]5,{ 
     LesHouches -> {RDK,10}  (* auto generated Les Houches entry *), 
     LaTeX -> "{\\lambda}_{5}"  (* auto generated LaTeX name *), 
     OutputName -> lam5  (* auto generated Output name *)}}, 

{\[Lambda]6,{ 
     LesHouches -> {RDK,11}  (* auto generated Les Houches entry *), 
     LaTeX -> "{\\lambda}_{6}"  (* auto generated LaTeX name *), 
     OutputName -> lam6  (* auto generated Output name *)}}, 

{\[Lambda]7,{ 
     LesHouches -> {RDK,12}  (* auto generated Les Houches entry *), 
     LaTeX -> "{\\lambda}_{7}"  (* auto generated LaTeX name *), 
     OutputName -> lam7  (* auto generated Output name *)}}, 

{mPhi22,{ 
     Real -> True, 
     LesHouches -> {RDK,13}  (* auto generated Les Houches entry *), 
     LaTeX -> "\\widetilde{m}^2_{\\Phi}"  (* auto generated LaTeX name *), 
     OutputName -> mphi22  (* auto generated Output name *)}}, 

{\[Mu]1,{ 
     Real -> True, 
     LesHouches -> {RDK,14}  (* auto generated Les Houches entry *), 
     LaTeX -> "{\\mu}_{1}"  (* auto generated LaTeX name *), 
     OutputName -> mu1  (* auto generated Output name *)}}, 

{\[Mu]2,{ 
     Real -> True, 
     LesHouches -> {RDK,15}  (* auto generated Les Houches entry *), 
     LaTeX -> "{\\mu}_{2}"  (* auto generated LaTeX name *), 
     OutputName -> mu2  (* auto generated Output name *)}}, 

{\[Lambda]8,{ 
     Real -> True, 
     LesHouches -> {RDK,16}  (* auto generated Les Houches entry *), 
     LaTeX -> "{\\lambda}_{8}"  (* auto generated LaTeX name *), 
     OutputName -> lam8  (* auto generated Output name *)}}, 

{\[Lambda]9,{ 
     Real -> True, 
     LesHouches -> {RDK,17}  (* auto generated Les Houches entry *), 
     LaTeX -> "{\\lambda}_{9}"  (* auto generated LaTeX name *), 
     OutputName -> lam9  (* auto generated Output name *)}}, 

{\[Lambda]10,{ 
     Real -> True, 
     LesHouches -> {RDK,18}  (* auto generated Les Houches entry *), 
     LaTeX -> "\\lambda_{10}"  (* auto generated LaTeX name *), 
     OutputName -> lam10  (* auto generated Output name *)}}, 

{\[Lambda]11,{ 
     Real -> False, 
     LesHouches -> {RDK,19}  (* auto generated Les Houches entry *), 
     LaTeX -> "{\\lambda}_{11}"  (* auto generated LaTeX name *), 
     OutputName -> lam11  (* auto generated Output name *)}}, 

{mL,{ 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> ML, 
     LaTeX -> "m_L", 
     OutputName -> mL}}, 

{mQ,{ 
     Dependence -> None, 
     DependenceNum -> None, 
     DependenceOptional -> None, 
     DependenceSPheno -> None, 
     Real -> False, 
     LesHouches -> MQ, 
     LaTeX -> "m_Q", 
     OutputName -> mQ}}, 

{Yut,{ 
     LesHouches -> YUT  (* auto generated Les Houches entry *), 
     LaTeX -> "\\widetilde Y_u"  (* auto generated LaTeX name *), 
     OutputName -> yut  (* auto generated Output name *)}}, 

{Yet,{ 
     LesHouches -> YET  (* auto generated Les Houches entry *), 
     LaTeX -> "\\widetilde Y_e"  (* auto generated LaTeX name *), 
     OutputName -> yet  (* auto generated Output name *)}}, 

{Ydt,{ 
     LesHouches -> YDT  (* auto generated Les Houches entry *), 
     LaTeX -> "\\widetilde Y_d"  (* auto generated LaTeX name *), 
     OutputName -> ydt  (* auto generated Output name *)}}, 

{vx,{ 
     Real -> True, 
     LesHouches -> {RDK,22}  (* auto generated Les Houches entry *), 
     LaTeX -> "v_{\\phi}^\\prime"  (* auto generated LaTeX name *), 
     OutputName -> vx  (* auto generated Output name *)}}, 

{vd,{ 
     Real -> True, 
     LesHouches -> {RDK,23}  (* auto generated Les Houches entry *), 
     LaTeX -> "v_{d}"  (* auto generated LaTeX name *), 
     OutputName -> vd  (* auto generated Output name *)}}, 

{vu,{ 
     Real -> True, 
     LesHouches -> {RDK,24}  (* auto generated Les Houches entry *), 
     LaTeX -> "v_{u}"  (* auto generated LaTeX name *), 
     OutputName -> vu  (* auto generated Output name *)}}, 

{vP,{ 
     Real -> True, 
     LesHouches -> {RDK,25}, 
     LaTeX -> "u", 
     OutputName -> vP }}, 

{ZP,{ 
     Real -> False, 
     LesHouches -> ZP  (* auto generated Les Houches entry *), 
     LaTeX -> "ZP"  (* auto generated LaTeX name *), 
     OutputName -> zp  (* auto generated Output name *)}}
} 
