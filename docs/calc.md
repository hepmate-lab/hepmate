# Calculations (`hepmate calc`)

The physics results of HEPmate come from the programs of the chain. Around them there is often a calculation to
do: an input to prepare (a unit conversion, a coupling fixed by a relation, a loop integral, a Yukawa matrix from a
parametrisation) or outputs to work on (a ratio, a difference, a comparison with a limit). `hepmate calc` does it in
the code, so that neither you nor an assistant has to do it by hand, and shows exactly what was computed.

> **Ask the assistant:** "What is BR(μ→eγ) of the base point divided by the MEG II limit of 1.5·10⁻¹³?"\
> **It runs:** `hepmate calc 'json_value("results/Scoto/flavio/summary.json", "values.BR(mu->egamma)") / 1.5e-13'`
> and says where each number comes from (the flavio step, and the limit you gave)\
> **Results:** the statements, their values and notes, on screen (`--json` for agents)

## Usage

```
hepmate calc "v = 246.22; mN = 1000" "y = 1e-6*sqrt(mN)/v" "y**2/(16*pi**2)"
hepmate calc 'json_value("results/Scoto/spheno/summary.json", "lfv.BR(mu->egamma)") / 1.5e-13' --json
hepmate calc "m1s, m2s, m3s = 1e4, 4e4, 9e4" "C0(0, 0, 0, m1s, m2s, m3s)" \
             "-integrate(lambda x, y: 1/(x*m1s + y*m2s + (1-x-y)*m3s), [0, 1], [0, lambda x: 1 - x])"
```

Each argument holds one or more statements, separated by `;` or new lines; `name = expression` (or `a, b = ...`)
defines variables for the statements after it. Every statement is printed with its value, and with its notes
(estimated errors of integrals, warnings) on standard error. `--json` gives `results` (each with `input`, `name`,
`value`, `text` and, if any, `notes`), `value` of the last one, `variables` and `files_read`. Values keep full double
precision; a complex number is `{"re": ..., "im": ...}` in JSON, an array a nested list, a function its text.
`--timeout` (300 s by default) stops a calculation that takes too long.

## The language

A subset of Python expressions, parsed and evaluated by HEPmate (there is no `eval`):

| What | Available |
|---|---|
| numbers | integers, floats (`1.5e-13`), complex (`2j`), `True`/`False`; constants `pi`, `e`, `inf` |
| operators | `+ - * / // % **`, `@` (matrix product), comparisons (`<`, `==`, chained), `and`, `or`, `not`, `x if c else y` |
| lists | `[1, 2]`, tuples, indexing and slices (`m[0, 1]`, `v[1:]`), counted from 0 |
| functions of your own | `f = lambda x, y: x*y`, then `f(2, 3)` |
| comprehensions | `[k**2 for k in range(3)]`, `sum(y[i]*y[j] for i in range(3) for j in range(3) if i != j)` |

Not available: attribute access (`x.real`: use `re(x)`), imports, statements other than assignments, names
starting with `_`. Integer powers and factorials too large to compute quickly, ranges above 10⁷ elements and arrays
above 10⁶ are refused; a division by zero or an overflow is an error, never `inf`. The return code is 0, or 2 for an
error (`error` in the JSON).

## Functions

| Kind | Functions |
|---|---|
| elementary | `sqrt`, `exp`, `log` (`log(x)` natural, `log(x, base)`), `ln`, `log10`, `log2`, `sin`, `cos`, `tan`, `asin`, `acos`, `atan`, `atan2`, `sinh`, `cosh`, `tanh`, `asinh`, `acosh`, `atanh`, `hypot`, `degrees`, `radians`, `floor`, `ceil`, `sign`, `abs`, `re`, `im`, `conj`, `arg`, `round`, `factorial`, `binomial` |
| collections | `sum`, `prod`, `min`, `max`, `len`, `range`, `isclose(a, b, rtol=1e-9)` |
| special | `li2(z)`, `polylog(n, z)`, `zeta(s)` (mpmath, complex arguments), `gamma`, `loggamma`, `beta`, `erf`, `erfc`, `besselj(n, x)`, `bessely`, `besseli`, `besselk` |
| arrays | `array([[...]])`, `zeros(n, m)`, `identity(n)`, `diag`, `transpose`, `dagger`, `trace`, `dot`, `outer`, `kron`, `norm` |
| linear algebra | `det`, `inv`, `eigvals`, `eigvalsh`, `eig` and `eigh` (values, vectors), `svd` (U, s, Vh), `takagi(M)` (masses ≥ 0 and U with $U^T M\, U = \mathrm{diag}(\text{masses})$: the factorisation HEPmate uses for Majorana masses), `sqrtm`, `expm`, `logm` |
| integrals | `integrate(f, [a, b])`; `integrate(f, [a, b], [c, d], ...)` for f(x, y, ...), where the bounds of an inner variable may be functions of the outer ones (`[0, lambda x: 1 - x]` for the Feynman simplex); infinite bounds (`inf`); complex integrands (real and imaginary parts apart); options `points=[...]` (difficult points of the outer variable), `epsrel` (10⁻¹⁰), `epsabs` (10⁻¹³), `limit` (200 subintervals) |
| roots | `findroot(f, a, b)` (a sign change in [a, b], Brent's method), `findroot(f, x0)` (secant method from x0) |
| one loop | `A0(m2, mu2)`, `B0(p2, m1s, m2s, mu2)`, `C0(p1s, p2s, p3s, m1s, m2s, m3s)`: see below |
| result files | `json_value(FILE, "key.sub.0")`: an entry of a JSON file (`summary.json`, `all_summary.json`, ...), dots between keys and list indices (negative ones count from the end); `slha_value(FILE, "BLOCK", i, j, ...)`: an entry of an SLHA file (e.g. the SPheno spectrum; in a block whose lines give the numbers first and then the PDG codes, such as `HiggsCouplingsFermions`, the indices are the codes and the value is the first number: `slha_value(FILE, "HiggsCouplingsFermions", 25, 13, -13)`); `slha_width(FILE, pdg)`: the total width of a DECAY block; `slha_br(FILE, pdg, d1, d2, ...)`: the branching ratio of a channel of that block (PDG codes of the daughters with their signs, any order; a channel not listed is an error that shows the listed ones) |

`sqrt`, `log`, `log10`, `log2`, `asin`, `acos`, `acosh` and `atanh` return the complex value where the real one does
not exist (`sqrt(-4)` is `2j`). Integrals use SciPy's adaptive quadrature (QUADPACK); every warning of QUADPACK, and
an estimated error above 10⁻⁶ of the value, is reported in the notes of the statement. Nested integrals in more than
two or three variables can be slow.

A file is looked for relative to the current folder and then to the work folder; inside a work folder it must lie
in it (put other files in [`exchange/`](workspace.md#the-exchange-folder)).

## One-loop scalar functions

In the conventions of LoopTools: masses and momenta squared, the finite part with $\Delta_{\rm UV} = 2/\epsilon - \gamma_E + \ln 4\pi$ set
to 0, and μ² explicit (no default).

- `A0(m2, mu2)`: $A_0(m^2, \mu^2) = m^2 \left(1 - \ln \frac{m^2}{\mu^2}\right)$.
- `B0(p2, m1s, m2s, mu2)`: $B_0(p^2, m_1^2, m_2^2, \mu^2) = -\int_0^1 dx\, \ln \frac{x m_1^2 + (1-x) m_2^2 - x(1-x) p^2 - i\epsilon}{\mu^2}$,
  for any real $p^2$; above threshold
  the imaginary part is computed exactly from the zeros of the argument. `B0(0, 0, 0)` (scaleless) is refused.
- `C0(p1s, p2s, p3s, m1s, m2s, m3s)`: $C_0(p_1^2, p_2^2, (p_1+p_2)^2, m_1^2, m_2^2, m_3^2) = -\int dx\, dy\, 1/\Delta$ over the
  simplex, with propagators $q^2 - m_1^2$,
  $(q+p_1)^2 - m_2^2$, $(q+p_1+p_2)^2 - m_3^2$. Only where $\Delta > 0$ on the whole simplex (below every threshold, no IR divergence):
  otherwise it stops and says so.

A loop function that is not here is written as a Feynman-parameter integral with `integrate`, e.g.
`-integrate(lambda x, y: 1/(x*m1s + y*m2s + (1-x-y)*m3s), [0, 1], [0, lambda x: 1 - x])` is `C0(0, 0, 0, m1s, m2s,
m3s)`. Write the $i\epsilon$ yourself (`+ 0j` or a small imaginary part) where the denominator can vanish, and check the
notes.

## What it is for, and what not

The agents (Claude Code, Codex and `hepmate ui`) must use `calc` for every calculation, never compute in their head,
show what they computed and say where each input number comes from (`CLAUDE.md`, "Calculations"). `calc` does not
replace a program: an observable that a step computes comes from that step, and a formula typed into `calc` (an
analytic decay rate, an estimate of the relic density) is an estimate, not the model's prediction. Scans, fits and
profiles are `hepmate scan`, `fit` and `profile`.
