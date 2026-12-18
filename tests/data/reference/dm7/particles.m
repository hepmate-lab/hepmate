

ParticleDefinitions[GaugeES] = {
      {H0,  {    PDG -> {0},
                 Width -> 0, 
                 Mass -> Automatic,
                 FeynArtsNr -> 1,
                 LaTeX -> "H^0",
                 OutputName -> "H0" }},                         
      
      
      {Hp,  {    PDG -> {0},
                 Width -> 0, 
                 Mass -> Automatic,
                 FeynArtsNr -> 2,
                 LaTeX -> "H^+",
                 OutputName -> "Hp" }}, 
                 
               
    
      {VB,   { Description -> "B-Boson"}},                                                   
      {VG,   { Description -> "Gluon"}},          
      {VWB,  { Description -> "W-Bosons"}},          
      {gB,   { Description -> "B-Boson Ghost"}},                                                   
      {gG,   { Description -> "Gluon Ghost" }},          
      {gWB,  { Description -> "W-Boson Ghost"}}
      
      };
      
      
      
      
  ParticleDefinitions[EWSB] = {
            
      
     {hh   ,  {  Description -> "Higgs",
		PDG -> {25, 35},
		PDG.IX -> {101000001, 101000002} }},    
     {Ah   ,  {  Description -> "Pseudo-Scalar Higgs",
                 PDG -> {0},
                 PDG.IX ->{0},
                 Mass -> {0},
                 Width -> {0} }},
     {Hpm,     { Description -> "Charged Higgs", 
                 PDG -> {0, -37},
                 PDG.IX ->{0, -100000601},
                 Mass -> Automatic,
		 LaTeX -> "H^\\pm",
	         OutputName -> "Hpm"
                 }}, 
     {phi2,     { Description -> "Phi2- state", 
		  PDG -> {-40},
		  PDG.IX ->{-140000601},
		  Mass -> Automatic,
		  ElectricCharge -> -2,
		  LaTeX -> "\\varphi^{2\\pm}",
		  OutputName -> "phi2"
                  }}, 
     {phi3,     { Description -> "Phi3- state", 
		  PDG -> {-41},
		  PDG.IX ->{-140000602},
		  Mass -> Automatic,
		  ElectricCharge -> -3,
		  LaTeX -> "\\varphi^{3\\pm}",
		  OutputName -> "phi3"
                  }}, 
      
      {VP,   { Description -> "Photon"}}, 
      {VZ,   { Description -> "Z-Boson",
      			 Goldstone -> Ah[{1}] }}, 
      {VG,   { Description -> "Gluon" }},          
      {VWp,  { Description -> "W+ - Boson",
      			Goldstone -> Hpm[{1}] }},         
      {gP,   { Description -> "Photon Ghost"}},                                                   
      {gWp,  { Description -> "Positive W+ - Boson Ghost"}}, 
      {gWpC, { Description -> "Negative W+ - Boson Ghost" }}, 
      {gZ,   { Description -> "Z-Boson Ghost" }},
      {gG,   { Description -> "Gluon Ghost" }},          
                               
                 
      {Fd,   { Description -> "Down-Quarks"}},   
      {Fu,   { Description -> "Up-Quarks"}},   
      {Fe,   { Description -> "Leptons" }},
      {Fv,   { Description -> "Neutrinos",
               PDG -> {12,14,16,112,114,116},
               PDG.IX ->{-110000001,-110000002,-110000003,-110000004,-110000005,-110000006},
               Mass -> Automatic,
               LaTeX -> "\\nu",
	       OutputName -> "nu"}},

     {phi1,   {LaTeX -> "\\phi^{+}",
	       OutputName -> "phi1" }},
     {phiI,   {LaTeX -> "\\varphi_I",
	       OutputName -> "phiI" }}
     
        };    
        
        
        
 WeylFermionAndIndermediate = {
     
    {H,      {   PDG -> {0},
                 Width -> 0, 
                 Mass -> Automatic,
                 LaTeX -> "H",
                 OutputName -> "" }},

   {dR,     {LaTeX -> "d_R" }},
   {eR,     {LaTeX -> "e_R" }},
   {lep,     {LaTeX -> "l" }},
   {uR,     {LaTeX -> "u_R" }},
   {q,     {LaTeX -> "q" }},
   {eL,     {LaTeX -> "e_L" }},
   {dL,     {LaTeX -> "d_L" }},
   {uL,     {LaTeX -> "u_L" }},
   {vL,     {LaTeX -> "\\nu_L" }},

   {DR,     {LaTeX -> "D_R" }},
   {ER,     {LaTeX -> "E_R" }},
   {UR,     {LaTeX -> "U_R" }},
   {EL,     {LaTeX -> "E_L" }},
   {DL,     {LaTeX -> "D_L" }},
   {UL,     {LaTeX -> "U_L" }},

   {Hp,     {LaTeX -> "H^+" }},
   {H0,     {LaTeX -> "H^0" }},

    {phi3,   {LaTeX -> "\\phi^{3+}",
	     OutputName -> "phi3" }},
    {phi2,   {LaTeX -> "\\phi^{2+}",
	      OutputName -> "phi2" }},
    {phi1,   {LaTeX -> "\\phi^{+}",
	      OutputName -> "phi1" }},
    {phi0,   {LaTeX -> "\\phi^{0}",
                OutputName -> "phi0" }},
    {phiM1,  {LaTeX -> "\\phi^{-}",
	      OutputName -> "phiM1" }},
    {phiM2,  {LaTeX -> "\\phi^{2-}",
	      OutputName -> "phiM2" }},
    {phiM3,  {LaTeX -> "\\phi^{3-}",
	      OutputName -> "phiM3" }},

    {HR,   {LaTeX -> "H_R",
	    OutputName -> "HR" }}, 
    {phiI,   {LaTeX -> "\\varphi_I",
	      OutputName -> "phiI" }}, 
    {phiR,   {LaTeX -> "\\varphi_R",
	      OutputName -> "phiR" }}
        };       


