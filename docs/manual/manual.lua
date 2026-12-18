--[[ Pandoc filter for the PDF manual only (the Markdown pages stay as they are for GitHub and the assistants).

  * names of the programs in a coloured typewriter font (\tool), and HEPmate's own name (\hepmate);
  * a citation after the first mention, in each chapter, of a program, a model or an EFT basis;
  * symbols written in Unicode (μ→eγ, Ω h², 10⁻¹³, σ_SI, m_h, ℓ) typeset as LaTeX mathematics;
  * inline code that can break across lines (long paths and URLs in tables);
  * a few symbols that the text font lacks (⚠ ✓ ✗ ℹ) taken from another font.
]]

local TOOLS = {   -- longest first where one name starts another
  {"MadGraph5_aMC@NLO", "mg5"}, {"Z'-explorer", "zprime_explorer,zprime_explorer2"},
  {"Z’-explorer", "zprime_explorer,zprime_explorer2"}, {"micrOMEGAs", "micromegas5,micromegas6"},
  {"HiggsSignals", "higgstools"}, {"HiggsBounds", "higgstools"}, {"HiggsTools", "higgstools"},
  {"DsixTools", "dsixtools,dsixtools2"}, {"Matchete", "matchete"}, {"MadGraph", "mg5"},
  {"GroupMath", "groupmath"}, {"Sym2Int", "sym2int,sym2int_eft"}, {"SARAH", "sarah4,sarah_rge"},
  {"SPheno", "spheno1,spheno2"}, {"CalcHEP", "Belyaev:2012qa"}, {"flavio", "flavio"}, {"smelli", "smelli"},
  {"wilson", "wilson"},
}
local TERMS = {   -- cited but not formatted
  {"Scotogenic", "Tao:1996vb,Ma:2006km"}, {"Zee-Babu", "Zee:1985id,Babu:1988ki"}, {"Zee", "Zee:1980ai"},
  {"DFSZ", "Dine:1981rt,Zhitnitsky:1980tq"}, {"leptoquarks", "Dorsner:2016wpm"}, {"leptoquark", "Dorsner:2016wpm"},
  {"Leptoquarks", "Dorsner:2016wpm"}, {"Leptoquark", "Dorsner:2016wpm"}, {"two-Higgs-doublet", "Branco:2011iw"},
  {"Warsaw", "warsaw"}, {"JMS", "jms"}, {"WCxf", "wcxf"}, {"UFO", "ufo"},
}
local PHRASES = {  -- two words
  {"inert", "doublet", "Deshpande:1977rw,Barbieri:2006dq"},
  {"singlet", "scalar", "Silveira:1985rk,McDonald:1993ex,Burgess:2000yq"},
  {"scalar", "singlet", "Silveira:1985rk,McDonald:1993ex,Burgess:2000yq"},
  {"type-II", "seesaw", "Magg:1980ut,Schechter:1980gr,Lazarides:1980nt,Mohapatra:1980yp"},
}

local MATH = {
  ["α"]="\\alpha", ["β"]="\\beta", ["γ"]="\\gamma", ["δ"]="\\delta", ["ε"]="\\epsilon", ["ζ"]="\\zeta",
  ["η"]="\\eta", ["θ"]="\\theta", ["κ"]="\\kappa", ["λ"]="\\lambda", ["μ"]="\\mu", ["ν"]="\\nu", ["ξ"]="\\xi",
  ["π"]="\\pi", ["ρ"]="\\rho", ["σ"]="\\sigma", ["τ"]="\\tau", ["φ"]="\\phi", ["χ"]="\\chi", ["ψ"]="\\psi",
  ["ω"]="\\omega", ["Γ"]="\\Gamma", ["Δ"]="\\Delta", ["Θ"]="\\Theta", ["Λ"]="\\Lambda", ["Σ"]="\\Sigma",
  ["Φ"]="\\Phi", ["Ψ"]="\\Psi", ["Ω"]="\\Omega", ["ℓ"]="\\ell", ["ℒ"]="\\mathcal{L}",
  ["→"]="\\to", ["−"]="-", ["←"]="\\leftarrow", ["↔"]="\\leftrightarrow", ["⇒"]="\\Rightarrow",
  ["≈"]="\\approx", ["≃"]="\\simeq", ["≤"]="\\leq", ["≥"]="\\geq", ["≠"]="\\neq", ["≲"]="\\lesssim",
  ["≳"]="\\gtrsim", ["±"]="\\pm", ["∓"]="\\mp", ["×"]="\\times", ["·"]="\\cdot", ["∞"]="\\infty",
  ["∼"]="\\sim", ["∝"]="\\propto", ["√"]="\\surd", ["∂"]="\\partial", ["′"]="^{\\prime}",
  ["⊗"]="\\otimes", ["½"]="\\tfrac{1}{2}", ["⊕"]="\\oplus", ["∈"]="\\in",
}
local SUP = {["⁰"]="0", ["¹"]="1", ["²"]="2", ["³"]="3", ["⁴"]="4", ["⁵"]="5", ["⁶"]="6", ["⁷"]="7", ["⁸"]="8",
             ["⁹"]="9", ["⁻"]="-", ["⁺"]="+", ["ⁿ"]="n", ["ᵀ"]="T", ["†"]="\\dagger", ["⁽"]="(", ["⁾"]=")"}
local SUB = {["₀"]="0", ["₁"]="1", ["₂"]="2", ["₃"]="3", ["₄"]="4", ["₅"]="5", ["₆"]="6", ["₇"]="7", ["₈"]="8",
             ["₉"]="9", ["ᵢ"]="i", ["ⱼ"]="j", ["ₖ"]="k", ["₍"]="(", ["₎"]=")"}
local SYMBOLS = {["⚠"]=true, ["✓"]=true, ["✗"]=true, ["ℹ"]=true}

local seen = {}          -- citation keys already given in this chapter
local in_header = false

local function raw(tex, plain)
  return pandoc.RawInline("latex", "\\texorpdfstring{" .. tex .. "}{" .. plain .. "}")
end

local function cite(keys)
  if in_header or seen[keys] then return nil end
  seen[keys] = true
  return pandoc.RawInline("latex", "~\\cite{" .. keys .. "}")
end

local function is_alnum(c) return c ~= nil and c:match("^[%w]$") ~= nil end
local function is_alpha(c) return c ~= nil and c:match("^[A-Za-z]$") ~= nil end
local function is_digit(c) return c ~= nil and c:match("^%d$") ~= nil end
local MACRON = utf8.char(0x0304)          -- combining bar: ν̄, b̄
local function mathy(c) return c ~= nil and (MATH[c] ~= nil or SUP[c] ~= nil or SUB[c] ~= nil or c == MACRON) end
local function is_cjk(c)
  if c == nil then return false end
  local cp = utf8.codepoint(c)
  return (cp >= 0x3000 and cp <= 0x9FFF) or (cp >= 0xFF00 and cp <= 0xFFEF)
end

local function chars(s)
  local t = {}
  for _, cp in utf8.codes(s) do t[#t + 1] = utf8.char(cp) end
  return t
end


-- a group name: SU(3)_c, SU(2)_L, U(1)_Y, SO(10), U(1)_{B−L}
local GROUPS = {"SU", "SO", "Sp", "U"}
local function group_at(cs, i)
  if is_alpha(cs[i - 1]) then return nil end
  for _, g in ipairs(GROUPS) do
    local k, ok = i, true
    for j = 1, #g do
      if cs[k] ~= g:sub(j, j) then ok = false; break end
      k = k + 1
    end
    if ok and cs[k] == "(" then
      local m, arg = k + 1, {}
      while cs[m] and (is_digit(cs[m]) or cs[m] == "N") do arg[#arg + 1] = cs[m]; m = m + 1 end
      if #arg > 0 and cs[m] == ")" then
        local tex, e = "\\mathrm{" .. g .. "}(" .. table.concat(arg) .. ")", m
        if cs[m + 1] == "_" and (is_alpha(cs[m + 2]) or is_digit(cs[m + 2])) then
          local sub, q, letters = {}, m + 2, true
          while is_alpha(cs[q]) or is_digit(cs[q]) or cs[q] == "−" do
            if not is_alpha(cs[q]) then letters = false end
            sub[#sub + 1] = (cs[q] == "−") and "-" or cs[q]; q = q + 1
          end
          local body = table.concat(sub)
          if letters and #sub > 1 then body = "\\mathrm{" .. body .. "}" end
          tex, e = tex .. "_{" .. body .. "}", q - 1
        end
        return e, tex
      end
    end
  end
end

local function matching(cs, i, step, open, close)   -- index of the bracket matching cs[i]
  local depth, k = 0, i
  while cs[k] do
    if cs[k] == open then depth = depth + 1 elseif cs[k] == close then depth = depth - 1 end
    if depth == 0 then return k end
    k = k + step
  end
end

local function plain_math(cs, a, b)        -- chars a..b inside a formula
  local t = {}
  for k = a, b do t[#t + 1] = MATH[cs[k]] and (MATH[cs[k]] .. " ") or cs[k] end
  return table.concat(t)
end

-- a power written with ^: H^i, (−1)^L, V^(p), Sym^k, m^(1/d)
local function caret_at(cs, i, start)
  local prev, nxt = cs[i - 1], cs[i + 1]
  if not (prev and (is_alnum(prev) or prev == ")" or prev == "*")) then return nil end
  if not (nxt and (is_alnum(nxt) or nxt == "(" or nxt == "*" or nxt == "−" or nxt == "-" or mathy(nxt))) then return nil end
  local a
  if prev == ")" then
    a = matching(cs, i - 1, -1, ")", "(")
    if not a or a < start then return nil end
  else
    a = i - 1
    while a - 1 >= start and is_alnum(cs[a - 1]) do a = a - 1 end
  end
  local b
  if nxt == "(" then
    b = matching(cs, i + 1, 1, "(", ")")
    if not b then return nil end
  else
    b = i + 1
    if nxt == "−" or nxt == "-" then b = b + 1 end
    while is_alnum(cs[b + 1]) do b = b + 1 end
  end
  local base = table.concat(cs, "", a, i - 1)
  local btex = base:match("^%a%a+$") and ("\\mathrm{" .. base .. "}") or plain_math(cs, a, i - 1)
  local e0, e1 = i + 1, b
  if nxt == "(" and b - i > 3 then e0, e1 = i + 2, b - 1 end   -- (1/d) groups; (p) is a label
  return a, b, "$" .. btex .. "^{" .. plain_math(cs, e0, e1):gsub("−", "-") .. "}$"
end

-- typeset chars cs[a..b] as one formula
local function formula(cs, a, b)
  local out, i = {}, a
  while i <= b do
    local c = cs[i]
    if SUP[c] then
      local s = {}
      while i <= b and SUP[cs[i]] do s[#s + 1] = SUP[cs[i]]; i = i + 1 end
      out[#out + 1] = "^{" .. table.concat(s) .. "}"
    elseif SUB[c] then
      local s = {}
      while i <= b and SUB[cs[i]] do s[#s + 1] = SUB[cs[i]]; i = i + 1 end
      out[#out + 1] = "_{" .. table.concat(s) .. "}"
    elseif c == "_" then
      local s, letters = {}, true
      i = i + 1
      while i <= b and cs[i] ~= "_" and not SUP[cs[i]] and not SUB[cs[i]] do
        if not is_alpha(cs[i]) then letters = false end
        s[#s + 1] = MATH[cs[i]] and (MATH[cs[i]] .. " ") or cs[i]
        i = i + 1
      end
      local body = table.concat(s)
      if letters and #s > 1 then body = "\\mathrm{" .. body .. "}" end
      if i <= b and (cs[i] == "⁺" or cs[i] == "⁻" or cs[i] == "⁰") then   -- m_η⁺: the charge of the particle
        body = body .. "^{" .. SUP[cs[i]] .. "}"; i = i + 1
      end
      out[#out + 1] = "_{" .. body .. "}"
    elseif cs[i + 1] == MACRON then
      out[#out + 1] = "\\bar{" .. (MATH[c] or c) .. "}"; i = i + 2
    elseif c == MACRON then
      i = i + 1
    elseif MATH[c] then
      out[#out + 1] = MATH[c] .. " "; i = i + 1
    else
      out[#out + 1] = c; i = i + 1
    end
  end
  return "$" .. table.concat(out):gsub(" $", "") .. "$"
end

-- split a text without program names into Str and formulas
local function math_split(s, res)
  local cs = chars(s)
  local n, i, start = #cs, 1, 1
  local carets = {}
  for k = 1, n do
    if cs[k] == "^" then
      local a, b, tex = caret_at(cs, k, 1)
      if a then carets[a] = {b, tex} end
    end
  end
  local function flush(upto)
    if upto >= start then res[#res + 1] = pandoc.Str(table.concat(cs, "", start, upto)) end
  end
  while i <= n do
    local c = cs[i]
    local begins = mathy(c) or cs[i + 1] == MACRON or (is_alpha(c) and not is_alpha(cs[i - 1]) and cs[i + 1] == "_"
                                and (is_alnum(cs[i + 2]) or mathy(cs[i + 2])))
                   or (is_alpha(c) and not is_alpha(cs[i - 1]) and is_alpha(cs[i + 1]) and cs[i + 2] == "_"
                       and is_alnum(cs[i + 3]))
    local g_end, g_tex = group_at(cs, i)
    local c_a, c_b, c_tex
    if carets[i] then c_a, c_b, c_tex = i, carets[i][1], carets[i][2] end
    if g_end then
      flush(i - 1)
      res[#res + 1] = raw(g_tex:gsub("^", "$", 1) .. "$", table.concat(cs, "", i, g_end))
      start = g_end + 1; i = g_end + 1
    elseif c_a then
      flush(c_a - 1)
      res[#res + 1] = raw(c_tex, table.concat(cs, "", c_a, c_b):gsub("[%^{}\\%%#]", ""))
      start = c_b + 1; i = c_b + 1
    elseif SYMBOLS[c] then
      flush(i - 1)
      res[#res + 1] = raw("{\\symbolfont " .. c .. "}", c)
      start = i + 1; i = i + 1
    elseif is_cjk(c) then
      flush(i - 1)
      local b = i
      while is_cjk(cs[b + 1]) do b = b + 1 end
      res[#res + 1] = raw("\\cjk{" .. table.concat(cs, "", i, b) .. "}", table.concat(cs, "", i, b))
      start = b + 1; i = b + 1
    elseif begins then
      local a = i
      while a > start and (is_digit(cs[a - 1]) or (cs[a - 1] == "." and is_digit(cs[a - 2]) and a - 2 >= start)) do
        a = a - 1
      end
      if a > start and is_alpha(cs[a - 1]) and not is_alpha(cs[a - 2]) and mathy(c) then a = a - 1 end
      local b = i
      if is_alpha(c) and is_alpha(cs[i + 1]) and cs[i + 2] == "_" then b = i + 1 end
      while true do
        local nx = cs[b + 1]
        if mathy(nx) or is_digit(nx) then b = b + 1
        elseif is_alpha(nx) and (not is_alpha(cs[b + 2]) or mathy(cs[b + 2])) and (mathy(cs[b]) or cs[b] == "_") then b = b + 1
        elseif nx == "_" and (is_alnum(cs[b + 2]) or mathy(cs[b + 2])) then
          b = b + 2
          while is_alnum(cs[b + 1]) or mathy(cs[b + 1]) do b = b + 1 end
        else break end
      end
      flush(a - 1)
      res[#res + 1] = raw(formula(cs, a, b), table.concat(cs, "", a, b))
      start = b + 1; i = b + 1
    else
      i = i + 1
    end
  end
  flush(n)
end

local function boundary_before(s, p) return p == 1 or not s:sub(p - 1, p - 1):match("[%w_]") end
local function boundary_after(s, p) return p > #s or not s:sub(p, p):match("[%w]") end

-- one Str: program names, HEPmate, cited terms, then mathematics
local function do_str(s, res)
  local pos, last = 1, 1
  while pos <= #s do
    local hit
    if boundary_before(s, pos) then
      if s:sub(pos, pos + 6) == "HEPmate" and boundary_after(s, pos + 7) then
        hit = {name = "HEPmate", kind = "hepmate"}
      else
        for _, t in ipairs(TOOLS) do
          if s:sub(pos, pos + #t[1] - 1) == t[1] and boundary_after(s, pos + #t[1]) then
            hit = {name = t[1], kind = "tool", keys = t[2]}; break
          end
        end
        if not hit then
          for _, t in ipairs(TERMS) do
            if s:sub(pos, pos + #t[1] - 1) == t[1] and boundary_after(s, pos + #t[1]) then
              hit = {name = t[1], kind = "term", keys = t[2]}; break
            end
          end
        end
      end
    end
    if hit then
      if pos > last then math_split(s:sub(last, pos - 1), res) end
      if hit.kind == "hepmate" then
        res[#res + 1] = raw("\\hepmate{HEPmate}", "HEPmate")
      elseif hit.kind == "tool" then
        local tex = hit.name:gsub("_", "\\_"):gsub("@", "@"):gsub("’", "'")
        res[#res + 1] = raw("\\tool{" .. tex .. "}", hit.name)
      else
        res[#res + 1] = pandoc.Str(hit.name)
      end
      if hit.keys then
        local c = cite(hit.keys)
        if c then res[#res + 1] = c end
      end
      pos = pos + #hit.name; last = pos
    else
      pos = pos + 1
    end
  end
  if last <= #s then math_split(s:sub(last), res) end
end


-- "m_h = 125 GeV", "λ3 = λ4 = λ5 = 0", "Γ/M ≈ 1 %": a symbol, a relation and a number or a symbol, in one formula
local OPS = {["="]="=", ["≈"]="\\approx", ["<"]="<", [">"]=">", ["≤"]="\\leq", ["≥"]="\\geq", ["∝"]="\\propto",
             ["∼"]="\\sim", ["≃"]="\\simeq", ["≠"]="\\neq"}

local function as_formula(s, allow_number)
  if s == "" then return nil end
  if s:match("^%a$") then return s end
  if allow_number and s:match("^[%-−]?%d+%.?%d*$") then return (s:gsub("−", "-")) end
  local a, b = s:match("^([^/]+)/([^/]+)$")
  if a then
    local fa, fb = as_formula(a, allow_number), as_formula(b, allow_number)
    if fa and fb then return fa .. "/" .. fb end
  end
  local tmp = {}
  math_split(s, tmp)
  if #tmp == 1 and tmp[1].t == "RawInline" then
    return tmp[1].text:match("^\\texorpdfstring{%$(.*)%$}{")
  end
end

local function merge_relations(els)
  local out, i = {}, 1
  while i <= #els do
    local el, done = els[i], false
    if el.t == "Str" then
      local pre, core = el.text:match("^([%(%[]*)(.-)$")
      local left = as_formula(core, false)
      local op = els[i + 2]
      if left and els[i + 1] and els[i + 1].t == "Space" and op and op.t == "Str" and OPS[op.text]
         and els[i + 3] and els[i + 3].t == "Space" and els[i + 4] and els[i + 4].t == "Str" then
        local inner, plain, j, post = left, core, i, ""
        while els[j + 1] and els[j + 1].t == "Space" and els[j + 2] and els[j + 2].t == "Str" and OPS[els[j + 2].text]
              and els[j + 3] and els[j + 3].t == "Space" and els[j + 4] and els[j + 4].t == "Str" and post == "" do
          local rcore, rpost = els[j + 4].text:match("^(.-)([%.,;:%)%]]*)$")
          local right = as_formula(rcore, true)
          if not right then break end
          inner = inner .. " " .. OPS[els[j + 2].text] .. " " .. right
          plain = plain .. " " .. els[j + 2].text .. " " .. rcore
          post, j = rpost, j + 4
        end
        if j > i then
          if pre ~= "" then out[#out + 1] = pandoc.Str(pre) end
          out[#out + 1] = raw("$" .. inner .. "$", plain)
          if post ~= "" then out[#out + 1] = pandoc.Str(post) end
          i, done = j + 1, true
        end
      end
    end
    if not done then out[#out + 1] = el; i = i + 1 end
  end
  return out
end

local function escape_tt(s)
  local map = {["\\"]="\\textbackslash{}", ["{"]="\\{", ["}"]="\\}", ["$"]="\\$", ["&"]="\\&", ["#"]="\\#",
               ["^"]="\\^{}", ["_"]="\\_", ["%"]="\\%", ["~"]="\\textasciitilde{}"}
  local out = {}
  for _, c in ipairs(chars(s)) do
    local e = map[c] or c
    if SYMBOLS[c] then e = "{\\symbolfont " .. c .. "}" end
    if is_cjk(c) then e = "\\cjk{" .. c .. "}" end
    out[#out + 1] = e
    if c == "/" or c == "." or c == "_" or c == "-" or c == ":" or c == "=" or c == "," or c == "@" or c == "(" then
      out[#out + 1] = "\\allowbreak{}"
    end
  end
  return table.concat(out)
end

local function inlines(els)
  if not in_header then els = merge_relations(els) end
  local res = {}
  local i = 1
  while i <= #els do
    local el = els[i]
    if el.t == "Str" then
      -- two-word terms: cite after the second word
      local done = false
      for _, ph in ipairs(PHRASES) do
        local nxt, nx2 = els[i + 1], els[i + 2]
        if el.text == ph[1] and nxt and nxt.t == "Space" and nx2 and nx2.t == "Str"
           and nx2.text:sub(1, #ph[2]) == ph[2] and boundary_after(nx2.text, #ph[2] + 1) then
          do_str(el.text, res); res[#res + 1] = pandoc.Space()
          local c = cite(ph[3])
          res[#res + 1] = pandoc.Str(ph[2])
          if c then res[#res + 1] = c end
          if #nx2.text > #ph[2] then do_str(nx2.text:sub(#ph[2] + 1), res) end
          i = i + 3; done = true; break
        end
      end
      if not done then do_str(el.text, res); i = i + 1 end
    elseif el.t == "Code" then
      res[#res + 1] = raw("\\texttt{" .. escape_tt(el.text) .. "}", el.text:gsub("[{}\\%%#$&^_~]", ""))
      i = i + 1
    else
      res[#res + 1] = el; i = i + 1
    end
  end
  return res
end

local function codeblock(cb)
  local text = cb.text:gsub("ℹ", "(i)")
  local has_cjk = false
  for _, c in ipairs(chars(text)) do if is_cjk(c) then has_cjk = true; break end end
  if not has_cjk then cb.text = text; return cb end
  local out = {}
  for _, c in ipairs(chars(text)) do
    if c == "\\" then out[#out + 1] = "\\textbackslash{}"
    elseif c == "{" or c == "}" then out[#out + 1] = "\\" .. c
    elseif is_cjk(c) then out[#out + 1] = "\\cjk{" .. c .. "}"
    else out[#out + 1] = c end
  end
  return pandoc.RawBlock("latex", "\\begin{verbatim}[commandchars=\\\\\\{\\}]\n" .. table.concat(out) .. "\n\\end{verbatim}")
end

-- b:walk exists from pandoc 2.17 on; pandoc.walk_block (also in pandoc 3) works with the older versions
-- (Ubuntu 22.04 has pandoc 2.9.2.1). Neither applies the filter to b itself.
local function walk(b, filter)
  if b.walk then return b:walk(filter) end
  return pandoc.walk_block(b, filter)
end

-- in tables, a link to another part of the manual also gives its page
local function table_pages(tbl)
  return walk(tbl, {Link = function(l)
    if l.target:sub(1, 1) == "#" then
      return {l, pandoc.RawInline("latex", "~(p.~\\pageref{" .. l.target:sub(2) .. "})")}
    end
  end})
end

-- an anchor of a page (<a id> in the Markdown): a target for links and for \pageref
local function anchor(sp)
  if sp.identifier ~= "" and #sp.content == 0 then
    return pandoc.RawInline("latex", "\\phantomsection\\label{" .. sp.identifier .. "}\\hypertarget{"
                            .. sp.identifier .. "}{}")
  end
end

local walker = {Inlines = inlines, CodeBlock = codeblock, Table = table_pages, Span = anchor}

-- Pandoc before 2.17 (Ubuntu 22.04 has 2.9.2.1) does not call Inlines functions inside pandoc.walk_block: there
-- each element that holds inlines passes them to inlines() itself, and the block being walked too (walk_block
-- does not apply the filter to the block it is given).
local OLD_API = pandoc.Inlines == nil
if OLD_API then
  local function content(el)
    el.content = inlines(el.content)
    return el
  end
  walker = {CodeBlock = codeblock, Table = table_pages}
  for _, t in ipairs({"Para", "Plain", "Header", "Emph", "Strong", "Strikeout", "Superscript", "Subscript",
                      "SmallCaps", "Quoted", "Cite", "Link"}) do
    walker[t] = content
  end
  walker.Span = function(sp) return anchor(sp) or content(sp) end
end

local function walk_top(b)
  b = walk(b, walker)
  if OLD_API and walker[b.t] and b.t ~= "Table" and b.t ~= "CodeBlock" then b = walker[b.t](b) or b end
  return b
end

function Pandoc(doc)
  local blocks = {}
  for _, b in ipairs(doc.blocks) do
    if b.t == "Header" then
      if b.level == 1 then seen = {} end
      in_header = true
      b = walk_top(b)
      in_header = false
    elseif b.t == "CodeBlock" then
      b = codeblock(b)
    elseif b.t == "Table" then
      b = table_pages(walk(b, walker))
    else
      b = walk_top(b)
    end
    blocks[#blocks + 1] = b
  end
  doc.blocks = blocks
  return doc
end
