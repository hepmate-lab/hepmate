ParameterDefinitions = { 

{g1,        { Description -> "Hypercharge-Coupling"}},
{g2,        { Description -> "Left-Coupling"}},
{g3,        { Description -> "Strong-Coupling"}},    
{AlphaS,    {Description -> "Alpha Strong"}},	
{e,         { Description -> "electric charge"}}, 

{Gf,        { Description -> "Fermi's constant"}},
{aEWinv,    { Description -> "inverse weak coupling constant at mZ"}},

{Yu,        { Description -> "Up-Yukawa-Coupling",
			 DependenceNum ->  Sqrt[2]/v* {{Mass[Fu,1],0,0},
             									{0, Mass[Fu,2],0},
             									{0, 0, Mass[Fu,3]}}}}, 
             									
{Yd,        { Description -> "Down-Yukawa-Coupling",
			  DependenceNum ->  Sqrt[2]/v* {{Mass[Fd,1],0,0},
             									{0, Mass[Fd,2],0},
             									{0, 0, Mass[Fd,3]}}}},
             									
{Ye,        { Description -> "Lepton-Yukawa-Coupling",
			  DependenceNum ->  Sqrt[2]/v* {{Mass[Fe,1],0,0},
             									{0, Mass[Fe,2],0},
             									{0, 0, Mass[Fe,3]}}}}, 
                                                                            
                                                                           
{mu2,         { Description -> "SM Mu Parameter"}},                                        
{v,          { Description -> "EW-VEV",
               DependenceNum -> Sqrt[4*Mass[VWp]^2/(g2^2)],
               DependenceSPheno -> None  }},

{ThetaW,    { Description -> "Weinberg-Angle",
              DependenceNum -> ArcSin[Sqrt[1 - Mass[VWp]^2/Mass[VZ]^2]]}},

{ZZ, {Description -> "Photon-Z Mixing Matrix"}},
{ZW, {Description -> "W Mixing Matrix",
       Dependence ->   1/Sqrt[2] {{1, 1},
                  {\[ImaginaryI],-\[ImaginaryI]}} }},


{Vu,        {Description ->"Left-Up-Mixing-Matrix"}},
{Vd,        {Description ->"Left-Down-Mixing-Matrix"}},
{Uu,        {Description ->"Right-Up-Mixing-Matrix"}},
{Ud,        {Description ->"Right-Down-Mixing-Matrix"}}, 
{Ve,        {Description ->"Left-Lepton-Mixing-Matrix"}},
{Ue,        {Description ->"Right-Lepton-Mixing-Matrix"}},

{Yv,        {OutputName -> Yv,
             LaTeX -> "Y_\\nu",
             LesHouches -> YV }}, 
{Mv,        {OutputName -> Mv,
             LaTeX -> "M_\\nu",
             LesHouches -> Mv}},
{Vv,        {Description ->"Left-neutrino-Mixing-Matrix",
             OutputName -> Vv,
             LesHouches->Vv}},

{mH2,       {OutputName->mH2,
             LaTeX -> "m_H^2",
	     LesHouches -> {POTENTIALDM7,1},
             Real -> True}},
{m\[CurlyPhi]2,  {OutputName->mPhi2,
                  LaTeX -> "m_\\varphi^2",
	          LesHouches -> {POTENTIALDM7,2},
	          Real -> True}},
{\[Lambda]H,  {OutputName->lH,
               LaTeX -> "\\lambda_H",
	       LesHouches -> {POTENTIALDM7,3}}},
{\[Lambda]\[CurlyPhi]1,   {OutputName->lPhi1,
                           LaTeX -> "\\lambda_{\\varphi 1}",
	                   LesHouches -> {POTENTIALDM7,4}}},
{\[Lambda]\[CurlyPhi]2,   {OutputName->lPhi2,
                           LaTeX -> "\\lambda_{\\varphi 2}",
	                   LesHouches -> {POTENTIALDM7,5}}},
{\[Lambda]H\[CurlyPhi],  {OutputName->lHPhi,
                           LaTeX -> "\\lambda_{H \\varphi}",
	                   LesHouches -> {POTENTIALDM7,6}}},

{ZH, {Description -> "Neutral scalar Mixing Matrix",
       LaTeX -> "Z^{H}",
       LesHouches -> ZHMIX,
       OutputName -> ZH }},
{ZP, {Description -> "Charged scalar Mixing Matrix",
       LaTeX -> "Z^{S}",
       LesHouches -> ZPMIX,
       OutputName -> ZP }}

 }; 
 

