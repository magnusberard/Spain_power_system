# Redispatch realism (RD1–RD11)

Make the redispatch stage resolve technical constraints the way REE does (P.O. 3.2) and
settle them the way REE settles them (P.O. 14.4), so the model can say how much redispatch
cost a flexible asset such as Soto de Ribera would save. Plan and evidence:
<https://claude.ai/artifact/D4d82mY8p93qBQh4Rt2vef> (vault: `redispatch-model-vs-ree`).

None of this changes the day-ahead or intraday prices: the redispatch still runs after the
market stages, as REE's does after OMIE. Every switch is off by default, so existing runs
reproduce unchanged.

Built in checkpoints, each reviewed before the next:

| Checkpoint | Steps | What | Status |
|---|---|---|---|
| 1 | RD1, RD2 | settle the redispatch like REE; take the losses out of the load | built, checks pass |
| 2 | RD3, RD4 | reactive power only from running units; 2024 rules for wind/solar reactive power | built, checks pass |
| 3 | RD8, RD9, RD5 | phase I/II stage on the day-ahead schedule: daily unit commitment, must-run by voltage area | built; RD8 also inside the market chain (`[redispatch.phase1].in_chain`, 21 Oct, being tested) |
| 4 | RD10, RD11 | REE's objective, pay-as-bid mark-ups; storage at opportunity cost | built |
| 5 | RD6, RD7 | N-1 on critical corridors; upward reserve in real time | built; RD6 off (too strict with one rating), RD6b seasonal post-outage limits added 21 Oct (being tested) |

Measured against REE with `compare_ree.py` (volume, cost, phase I/II apart, price per MWh, REE's phase I
by cause, hour-of-day shape with `--profile-out`, voltage zones with `--zones`).

## Running a month or the year on Solstorm

The realism redispatch costs 20–30 min per day per process (locally, MUMPS). Days are independent
(standalone redispatch, `from_saved = "BAL"`), so on Solstorm they run in parallel lanes and reuse
the market results of an existing run — no market stage is re-run. Node rules for master
students (vault `solstorm-cluster`): `compute-5-*` only (20 cores, 96 GB), at most 5 nodes, never
a busy node. Estimates with MA57: one month ≈ 30 min on one node (12 lanes); the year ≈ 2 h on 5 nodes.

1. **Log in** (off campus: NTNU VPN first), then go to a free compute node:
   ```
   ssh <user>@solstorm-login.iot.ntnu.no
   ssh compute-5-<n>          # check it is free first: uptime   (load well below 20)
   ```
2. **Code** (once; later only the `git pull`):
   ```
   cd /storage/users/$USER
   git clone https://github.com/magnusberard/Spain_power_system.git   # skip if you have it
   cd Spain_power_system && git fetch && git checkout redispatch-realism && git pull
   source scripts/solstorm_env.sh ma57
   julia --project=. -e 'import Pkg; Pkg.instantiate(); Pkg.precompile()'
   ```
3. **HSL for MA57** (once): copy your licensed HSL_jll folder to the cluster (from the PC,
   PowerShell: `scp -r C:\Users\magnu\HSL_jll.jl.v2026.8.4 <user>@solstorm-login.iot.ntnu.no:/storage/users/<user>/`),
   then on the node:
   ```
   julia --project=. -e 'import Pkg; Pkg.develop(path="/storage/users/'$USER'/HSL_jll.jl.v2026.8.4/HSL_jll.jl.v2026.8.4")'
   ```
   (Do not commit the changed Manifest.toml. Without HSL, use `IPOPT=mumps`, ~1.5× slower.)
4. **Source run**: a split-run folder of Lars Erik's full-year run (it has `chunks.txt` and
   `FROM_TO/` chunk folders with `bal_dispatch.csv`, `da_dispatch.csv`, `market_prices.csv`):
   ```
   SRC=/storage/users/<lars-erik>/results/<run>      # ask him which; check: head $SRC/chunks.txt
   ```
5. **One month first** (December, one node):
   ```
   FROM=2024-12-01 TO=2024-12-29 IPOPT=ma57 \
     redispatch_realism/solstorm_start_realism.sh $SRC /storage/users/$USER/results/realism_dec 1/1
   tail -n 3 /storage/users/$USER/results/realism_dec/lane-*.log          # progress
   ls /storage/users/$USER/results/realism_dec/*/summary.csv | wc -l     # finished days
   ```
6. **The year** (only after the month checks out): on up to 5 free nodes, one command each,
   `1/5` … `5/5` (FROM/TO default to 2024-01-01 … 2024-12-29):
   ```
   IPOPT=ma57 redispatch_realism/solstorm_start_realism.sh $SRC /storage/users/$USER/results/realism_2024 1/5
   ```
7. **Check against REE on the cluster** (the raw results stay there). Copy the reference data
   once from the PC (PowerShell):
   ```
   scp C:\Users\magnu\dev\spain-model-runs\reference\esios_2024.js <user>@solstorm-login.iot.ntnu.no:/storage/users/<user>/ref/
   scp -r C:\Users\magnu\dev\esios_download\i90 <user>@solstorm-login.iot.ntnu.no:/storage/users/<user>/ref/
   ```
   then on a node:
   ```
   module load Python/3.11.5-GCCcore-13.2.0
   python3 redispatch_realism/compare_ree.py /storage/users/$USER/results/realism_dec \
     --bids redispatch_realism/bids_fitted.csv --storage-at-da \
     --esios /storage/users/$USER/ref/esios_2024.js --i90 /storage/users/$USER/ref/i90 \
     --out /storage/users/$USER/results/realism_dec/vs_ree.csv
   ```
   and copy `vs_ree.csv` back (`scp <user>@solstorm-login.iot.ntnu.no:/storage/users/<user>/results/realism_dec/vs_ree.csv .`).
8. **Joining the days into one folder** (for `publish_run.py` and the results website): each day
   folder links to the source run's whole-week market files, and `merge_runs.py` concatenates every
   CSV, so first cut those files to each folder's own day (otherwise every week appears seven times;
   tested 26 Oct on a week: 392,449 BAL rows = 7 × one day):
   ```
   module load Python/3.11.5-GCCcore-13.2.0
   python3 redispatch_realism/prepare_merge.py /storage/users/$USER/results/realism_2024
   python3 scripts/merge_runs.py /storage/users/$USER/results/realism_2024_merged /storage/users/$USER/results/realism_2024
   ```
   On the website (spain-model-runs) a realism run's redispatch volume, plant map and grid load are
   right, but its redispatch **cost** is the viewer's own (marginal cost × change, all phases
   together), not REE's pay-as-bid by phase: use `settle.py` / `compare_ree.py` for that.

Locally the same lanes run with `LANES=2` (memory: ~3 GB per lane on 16 GB).

**In-chain runs over many weeks (level 1, `solstorm_start_inchain_year.sh`):** the markets are re-run,
so days are not independent; the unit is the source run's weekly chunk (`chunks.txt`), each with its
own `config_used_market.toml`, run as one process. Chunks are dealt over k/N nodes and LANES lanes
(default 4; one week ≈ 2–3 h per lane); a finished chunk (`summary.csv`) is skipped on a restart.
```
R=/storage/users/larseeid/results/2024_r4_hydro_offered
FROM=2024-12-02 TO=2024-12-29 redispatch_realism/solstorm_start_inchain_year.sh $R /storage/users/$USER/results/ly_dec 1/1
tail -n 3 /storage/users/$USER/results/ly_dec/lane-*.log
```
Each chunk folder is a complete in-chain run (`compare_ree.py <out>/<chunk>`).

## Checks: is each component working?

`check.py` prints PASS/FAIL per test and exits non-zero on a failure. Three kinds:

- **logic**: no model run, synthetic inputs with known answers (seconds).
  `python redispatch_realism/check.py logic`
- **same A B**: with every new switch off, the branch gives the same redispatch as `main`
  (same solved hours, every unit within 0.5 MW). Run once per checkpoint on one week.
- **rdN A B**: A = switch off, B = switch on, same days; tests what the component must change
  and that no hour that solved in A fails in B.

How close the result is to REE is reported, not pass/fail: `settle.py --esios`.

| Component | logic (no run) | on = does its job (A off, B on) |
|---|---|---|
| RD1 settle | 8 tests: up/down, border and pseudo-units out, both cost formulas, mark-ups, the marginal = EC + p_DA·net identity | — |
| RD2 loss_share | — | load scaled by one constant; net up (up − down) < 25 % of A's; less up; AC losses about unchanged |
| RD3 Q only when running | network builder: a unit below Pmin gets qmin = qmax = 0 | no unit below 5 % of capacity has \|Q\| > 1 Mvar; hours that become infeasible are listed with their buses |
| RD4 RES power factor | — | wind/solar \|Q\| ≤ tan(acos(pf))·P in every hour |
| RD9 unit commitment | tiny 3-unit case with a known optimum | no unit between 0 and its minimum load; starts respect min up/down times |
| RD5 must-run by area | — | every area/hour meets its requirement; voltage-cause up appears at the listed nodes |
| RD8 phase I/II stage | — | phase II takes back phase I's added energy (net ≈ 0 per hour); DA price file byte-identical |
| RD10 objective, bids | objective value equals settle.py's extra cost on the same schedule | €/MWh up rises toward the fitted mark-up |
| RD11 storage cost | — | pumped storage within its daily energy band; up from pumped storage falls |
| RD6 N-1 | 3-bus case: a contingency forces a known redispatch | no listed contingency overloads a line above its rating |
| RD7 reserve | — | online upward headroom ≥ requirement in every real-time hour |

## Checkpoint 1

**RD1 — `settle.py`** (new, Python only). Reads a finished run and reports energy up/down per
unit against the anchor schedule, the AC grid losses, and the cost two ways: the extra cost REE's
way (against the day-ahead price) and the marginal valuation the viewer shows today. With
`--esios` it prints REE's phases I, II and real time over the same hours.

```
python redispatch_realism/settle.py results/<run> --esios ../spain-model-runs/reference/esios_2024.js
```

December 2024 (`results/2024_by_month/2024-12`, 696 solved hours, no mark-ups):

| | Up GWh | Down GWh | Extra cost M€ |
|---|---|---|---|
| Model (single stage on BAL) | 366.1 | 172.9 | −23.2 (marginal valuation −8.7) |
| of which grid losses | 193.3 | | |
| REE phase I | 805.5 | 151.1 | 136.7 |
| REE phase II | 14.3 | 668.8 | −57.0 |
| REE real time | 390.4 | 61.1 | 118.6 |

Up − down equals the losses (193.2 vs 193.3 GWh), and marginal − extra cost equals the losses
at the day-ahead price, so the two cost measures reconcile. The extra cost is negative mainly
because pumped storage is turned up at ~0 €/MWh against a ~75 €/MWh day-ahead price (RD11).

**RD2 — `[redispatch].loss_share`** (hook in `run_market_chain.jl`, two call sites, plus
`config.toml`). OMIE demand is bought at busbars with the losses in it (Orden ITC/3353/2010), so
the AC load flow counted them twice. The redispatch load is scaled by `1 − loss_share`; the market
stages are untouched. December's own share is 0.0101. Test once the machine is free:

```
# run from a checkout of this branch; R = the results folder that holds the December run
R=/c/Users/magnu/dev/Spain_power_system/results
# A and B: two copies of the December run (the standalone load flow rewrites the redispatch outputs in place)
cp -r $R/2024_by_month/2024-12 $R/rd2_A; cp -r $R/2024_by_month/2024-12 $R/rd2_B
# two copies of this branch's config.toml, both with [redispatch] from_saved = "BAL";
# A keeps loss_share = 0.0, B sets loss_share = 0.0101
SPAIN_DAYS=2024-12-02:2024-12-08 SPAIN_CONFIG=$R/rd2_A/config_A.toml SPAIN_RESULTS=$R/rd2_A julia --project run_market_chain.jl
SPAIN_DAYS=2024-12-02:2024-12-08 SPAIN_CONFIG=$R/rd2_B/config_B.toml SPAIN_RESULTS=$R/rd2_B julia --project run_market_chain.jl
python redispatch_realism/check.py rd2 $R/rd2_A $R/rd2_B     # pass/fail
python redispatch_realism/settle.py $R/rd2_B --esios ../spain-model-runs/reference/esios_2024.js
```

`from_saved = "BAL"` reuses the saved market schedule, so only the AC stage reruns (one week,
168 AC hours). What to look at in B against A: up − down drops from ≈ the losses to ≈ 0, pumped
storage up falls, and every hour that solved in A still solves in B.

### Check results, 2–4 Dec 2024 (72 AC hours, from December's saved BAL schedule)

| Check | Result |
|---|---|
| `same main A` (branch, all switches off, vs main adc81f4) | PASS 3/3, largest difference 0.000 MW |
| `rd2 A B2` (loss_share 0.0101) | PASS 5/5: load × 0.9899 exactly; net up 16.5 → −1.5 GWh; up 39.0 → 28.0 GWh; AC losses 16.5 → 16.7 GWh. Failed hours 3 → 3, but different ones (4 Dec h04/06/07 fixed, h09/19/21 newly failed): Ipopt is a local solver, so the rule is "B fails no more hours than A" |

## Checkpoint 2

**RD3 — `[redispatch].q_requires_online`** (hook in `data_preparation.jl`, passed by the two
redispatch calls). A synchronous unit the anchor leaves below 1 % of installed gives no reactive
power; load shedding gives reactive power only in proportion to the load it sheds. Before, in
December 2024, load-shedding units supplied half of all reactive power while shedding 81 MWh.
`test_rd3.jl`: 15/15 PASS on the network builder.

**RD4 — `renewable_power_factor = 1.0` for 2024** (config note only; the knob already existed).

Run checks, same 72 hours:

| Check | Result |
|---|---|
| `rd3 A B3` | idle units give no reactive power PASS (189 idle units, max 0.00 Mvar); load shedding proportional PASS; **failed hours 3 → 22 FAIL** |
| `rd4 A B34` | wind/solar \|Q\| ≤ 0 · P PASS (1,761 → 0 Mvar); with RD3 too, failed hours 3 → 24 |

Against REE over the same solved hours (`settle.py --esios`):

| | A (today) | B3 (RD3) | B34 (RD3+RD4) | REE, same hours (B34's 48) |
|---|---|---|---|---|
| Up, GWh | 40.3 (69 h) | 108.3 (50 h) | 237.4 (48 h) | 91.0 |
| Extra cost, M€ | −3.67 | +0.52 | +10.33 | 20.53 |
| Gas up / wind+solar down, GWh | 1.8 / 0.2 | | 101.2 / 143.2 | phase I mostly gas and coal up; phase II renewables down |

With RD3+RD4 the model's redispatch takes REE's shape — gas up, renewables down — but 2.6×
REE's volume: with no free reactive power and no start-ups, it holds voltage by shifting energy
among the running units. RD9 (start-ups at minimum load) is meant to replace part of that.

### RD9 voltage start-ups, 2 Dec 2024 (24 AC hours)

| Check | B9 (RD3 + RD9) vs B3 | B49 (RD3 + RD4 + RD9) vs B34 |
|---|---|---|
| fewer failed hours | PASS 7 → 4 | PASS 7 → 2 |
| started units at ≥ minimum load | PASS (24 starts in solved hours) | PASS (40) |
| started units give reactive power | PASS (100 %) | PASS (100 %) |

All start-ups are 00–06 h, all to absorb a reactive surplus (−128 to −302 Mvar), all CCGTs —
REE's night pattern. But **none is a unit REE started**: on 2 Dec 00–06 h REE ran 13 CCGTs in
phase I (12.3 per hour, all coded SOT) spread over Spain — Port of Barcelona, Cartagena 1 and 3,
Málaga, Besòs 3 and 5, Sagunto, As Pontes, Sabón, Aceca 4, Castellón, San Roque 2 and Soto de
Ribera 5 — while the model started 8 per hour (the max_rounds cap) all in south-west Andalucía
(Palos ×3, La Rábida ×2, Arcos ×2, Villarrubia): each round starts a unit next to the largest
surplus, which in our grid is always there. REE's start-ups look like a requirement per voltage
area, which an AC snapshot of our approximate grid does not reproduce. Next: RD5, a must-run per
area calibrated on I90, with RD9 kept as the physics fallback.

### RD10/RD11 REE's cost rule, 2 Dec 2024

C10 = B49 (RD3+RD4+RD9) + `objective = "ree"` with fitted mark-ups (CCGT 0.89, coal 0.94);
CALL = C10 + RD2. Settled with the same rule (`settle.py --bids … --down-refund da --storage-at-da`).

| | B49 | C10 | CALL | REE, same hours |
|---|---|---|---|---|
| solved hours | 22/24 | 24/24 | 23/24 | |
| up, GWh | 119 | 125 | 108 | 39 |
| extra cost, M€ | | 2.61 | 1.65 | 8.30 |
| up by type, GWh | gas 52, hydro 33, pumped 32 | gas 11, hydro 61, pumped 52 | gas 5, hydro 58, pumped 45 | almost all CCGT/coal |

The cost rule helps the AC solves (all 24 hours), but hydro, pumped storage and wind priced at
exactly p_DA up and down can be swapped for free (only the 0.5 €/MWh tie-break), so the model
holds voltage with large near-free hydro/pumped/wind moves instead of REE's few paid gas starts:
3× REE's volume at a third of its cost. Next: calibrate `[redispatch.bids]` — REE paid pumped
storage 1.59 × p_DA in phase I in 2024 (I90), i.e. an up mark-up ≈ 0.6, and test a larger
tie-break (REE's least-energy rule).

### RD5 must-run by voltage zone, 2 Dec 2024 (Z5 = CALL + RD5)

2024 zones from I90 (`build_voltage_zones.py`): 17 zones, 85 member units; a zone needed voltage
action in 8,463 of 8,784 hours (Cartagena 82 %, Bahía de Bizkaia 75 %, Soto de Ribera 23 %).

Z5 solved 23/24 hours; 61 zone start-ups plus 36 from the RD9 loop. The start-ups are now in
REE's zones (Cartagena, Barcelona, Málaga, Sabón, Sagunto, San Roque, Aceca) instead of only
south-west Andalucía, and 3 units match REE's (Málaga, Sabón 3, Sagunto). Extra cost 4.20 M€
(REE 8.16, same hours), up 114 GWh (REE 37.5). Within a zone the model started the cheapest
members, mostly small industrial plants `generations.csv` lists as combined cycles (Martorell
Seat, Barcelona Cartonboard, Cartagena and Castellón refineries); REE starts the large CCGTs.
Fixed afterwards: `[redispatch.startups].candidate_min_mw = 100` (the day-ahead unit commitment's
threshold) removes 19 such units from the 70 zone CCGT/coal members.

### RD8, RD7 and everything on, 2 Dec 2024

All exit 0. Settled like the model (`--bids`, `--down-refund da`, `--storage-at-da`).

| | P8 (CALL + RD8) | R7 (CALL + RD7) | FULL (CALL + RD8 + RD5 + RD7) | REE |
|---|---|---|---|---|
| phase I (DC, day-ahead) | optimal, **nothing to do** | — | optimal: 9 units committed (one start each), 6.7 GWh up, 1.05 M€ | 20.1 GWh, 5.8 units/h, 224 €/MWh |
| real-time AC: solved hours | — | 24/24 | 23/24 | |
| real-time AC: up, GWh | — | 90.3 | 90.0 | |
| extra cost, M€ | — | 6.11 | 5.16 + 1.05 (phase I) = 6.2 | 8.15–8.30 |
| reserve met every solved hour | — | yes | yes | |

P8: on the DC model of the day-ahead schedule there is nothing to fix — no overloads, and DC has
no voltage — consistent with REE's base-case overloads being 0.25 % of phase I. With the zones
(FULL), phase I commits units once for the day, 3 of them REE's (Sagunto, Sabón 3, Málaga); the
other committed units include the small industrial plants excluded since by `candidate_min_mw`.
FULL reaches about three quarters of REE's cost, but still 2.5× its volume, mostly hydro, pumped
storage and wind moves in the AC stage (next: storage mark-up ≈ 0.6 and a larger tie-break).
To check: RD7 started 2 units in most hours although the running providers' headroom in the
solution (3.5–13 GW) far exceeds the requirement (1.0–1.6 GW) — the pre-solve count is stricter.

### Calibration run CAL, 2 Dec 2024

CAL = FULL + storage up mark-up 0.59 (REE paid pumped storage 1.59 × p_DA in phase I, 2024),
tie-break 5 €/MWh (was 0.5), `candidate_min_mw = 100`, RD7 `offline_hydro_counts = true`.

| | FULL | CAL | REE, same 21 hours |
|---|---|---|---|
| solved hours | 23/24 | 21/24 (h01, h02, h04 fail) | |
| up: real time + phase I, GWh | 90 + 6.7 | 85.5 + 11.5 | 33.7 |
| extra cost, M€ | 5.2 + 1.05 | 8.5 + 1.8 = 10.3 | 7.85 |
| real-time starts zone / RD9 / reserve | 8 / 33 / 21 | 8 / 35 / 0 | |
| phase I units (REE's) | 9 (3), incl. industrial plants | 9 large CCGTs (5: Sagunto, El Fangal, Sabón 3, Málaga, Besòs 3) | 16 |

Phase I now picks REE's plants, RD7 no longer forces thermal starts, and the cost is REE's size
(30 % above, but through hydro/pumped storage at 1.59 × p_DA rather than gas). The volume did not
fall: mark-ups and the tie-break change what the moves cost, not how many the AC model needs —
they are voltage-driven. Suspect: `[network].gen_bus_vmin/vmax = 0.98/1.03` pu, much tighter than
REE's operating range (~0.95–1.05 pu at 400 kV); next test is a single config change.

### Week 2–8 Dec 2024, everything on (W1c/W2c, with the phase I anchor fix)

All 168 hours solve. Model / REE: volume 158 %, cost 86 % (46.6 vs 54.0 M€), phase I volume 86 %
(183 vs 214 GWh), phase I units 6.0 vs 7.9 per hour, weekend rise reproduced. Real time matches
REE on 2–3 Dec (little phase I) but is 45–59 GWh/day against REE's 1–19 on 4–8 Dec: pumped storage
up 22–42 GWh and solar/wind down 25–30 GWh per day. Cause: phase I's changes are computed against
the day-ahead schedule but added to the saved balancing schedule, which the intraday markets have
re-traded — they do not fit unit by unit and the real-time stage undoes the mismatch. In Spain
phase I precedes the intraday markets, so their schedules include it. Clean fix: phase I inside the
market chain between DA and ID2 (needs the market stages to run; may move intraday prices — the
open design decision). Until then, phase I results are valid; real time is valid on low-phase-I days.

### Phase I inside the market chain, 2–8 Dec 2024 (21 Oct)

`[redispatch.phase1].in_chain = true` (off by default; `make_config.jl --in-chain`): phase I runs after
each day's DA; ID2–BAL start from DA + phase I's changes (PDVP) and keep its started units on at
minimum load (UC_COMMIT; also without gas unit commitment); the real-time stage then starts from BAL
unchanged. Hooks in `run_market_chain.jl`: the switch, one call after the DA, `uc_bounds_for` also with
UC off, and `add_xb_group_constraints!` / `rd_is_market_unit` moved unchanged above the market loop.

Full chain, both runs with the December run's market settings and every realism switch (CH0: phase I
after the markets, CH1: inside the chain; band 0.975–1.05). CH0 reproduces the saved December run
exactly (DA, ID2, BAL schedules 0.00 MW, every price).

| 2–8 Dec 2024 | W1c/W2c (after, band 0.95–1.05) | CH3 (in chain, 0.95–1.05) | CH0 (after, 0.975–1.05) | CH1 (in chain, 0.975–1.05) | REE |
|---|---|---|---|---|---|
| extra cost | 46.6 M€ | 53.3 M€ | 55.3 M€ | 63.6 M€ | 54.0 M€ |
| phase I up / cost | 183.3 GWh / 37.3 M€ | 183.3 / 37.3 | 183.3 / 37.3 | 183.3 / 37.3 | 214.4 GWh / 38.2 M€ (+ phase II −12.3) |
| real-time up / cost | 292 GWh / 9.2 M€ | **282 / 16.0** | 577 / 18.0 | **536 / 26.3** | 87 GWh / 28.1 M€ |
| € per MWh up | 98 | 115 | 73 | 88 | 179 |
| real-time hour-of-day correlation with REE | −0.01 | −0.04 | −0.06 | −0.13 | |

(Corrected 21 Oct: the first version of this table showed CH1's real time as 716 GWh. `settle.py` added
phase I's changes to the balancing schedule also for in-chain runs, where it already holds them, so
phase I was counted twice; it now reads `in_chain` from the run's `config_used.toml`.)

- DA unchanged in CH1 (0.00 MW). Intraday prices fall: ID2 −5.4 €/MWh on average (max −25), ID3 −3.4,
  CID −2.1, BAL −1.7 (phase I's started units bring must-run energy into those gates).
- **In the chain, real time falls a little** (−3 % at 0.95, −7 % at 0.975), no longer turns wind and solar
  up (54 → 0 GWh: that was the mismatch), and the price per MWh moves toward REE's. But the phase I/BAL
  mismatch is not the main driver of the overshoot. Real time swaps wind and solar down (170–330 GWh) for
  pumped storage and hydro up (250–500 GWh) at midday, in every variant; REE's real time that week was
  almost only combined cycles turned up (I90DIA08: 85 GWh; pumped storage 0).
- **The generator-bus lower voltage limit is the largest driver:** W1c/W2c and CH0 differ only in
  `gen_bus_vmin` (0.95 vs 0.975), and real time doubles. In CH0, 24 % of generator bus-hours sit at the
  0.975 limit, mostly at 220 kV buses, where REE's own lower limit is 205 kV = 0.93 pu (P.O. 1.4).
  Next: a band per voltage level (vault issue `generator-voltage-band`, option C), and CH3 = CH1 with
  0.95 to see the in-chain step on its own.

### Real time by cause, and the reactive-power audit (22 Oct)

**Validate by cause, not by total.** REE's real-time up that week by cause (e·sios): too little upward
reserve 83.3 GWh (96 %), N-1 3.1, **voltage 0.3**. `compare_ree.py --relaxed <run with voltage limits
0.90–1.10>` splits the model's real time into voltage-driven (run − relaxed) and other. VL1 vs VLX:
voltage-driven 310 GWh vs REE's 0.3, other 29 vs REE's 86.5. VL3 vs VL3X (VL3 with limits 0.90–1.10,
167/168 hours): voltage-driven 55 GWh, other 26. So VL3's total of 81 GWh matching REE's 87
is a coincidence of totals: the model's real time is voltage redispatch, REE's is reserve. In VL3,
400 kV generator buses still sit at the **lower** limit in 13 % of hours (most at 22–23 h); REE's 2024
problem is **overvoltage** in off-peak and shoulder hours. The model's reactive-power balance is biased
toward shortage.

**Audit of the reactive-power assumptions** against independent sources (not against the 2024 redispatch):

| Item | Model | Rule or evidence | Verdict | Direction |
|---|---|---|---|---|
| Wind/solar reactive power | RD4: power factor 1.0; VL3: free within ±0.98 | RD 413/2014 art. 7 e) i) and Annex III: range 0.98 inductive to 0.98 capacitive, set yearly by resolution (BOE consolidated text, 2026; 2024 version to confirm). REE 2024: "rangos fijos de factor de potencia" | 1.0 wrong; ±0.98 is the legal range (in practice a fixed setpoint within it) | 1.0 made the shortage |
| Renewables' connection networks | not modelled | REE 2024 voltage report: they generate reactive power "de un orden de magnitud de miles de Mvar", uncompensated, causing overvoltage at low renewable output | missing | a missing source of reactive power |
| Loads / distribution exchange | power factor 1.0 (no reactive power) | P.O. 7.4 (2000) §6.1.3: peak draw ≤ 33 % of P, valley no injection into transmission, shoulder in between; REE: distribution cables inject at low load | inside the rule, real exchange unknown | unknown; needs REE data |
| Synchronous generators | MVA circle at rated power factor 0.9 (≈ ±0.48 P at full load) | P.O. 7.4 (2000) §6.1.1: obligatory ±15 % of P (cos 0.989) from minimum load to full, voltage-dependent (annex 6); more is optional and paid | generous against the obligation | less shortage: the shortage exists despite it |
| Shunt reactors | all 15.5 Gvar on in every hour | P.O. 7.4 §6.1.2: transmission owners operate reactors; REE connects them at low load | operation wrong; switchable test (VL4) not yet understood | more absorption by day |
| Capacitors, tap changers, line opening | none / taps fixed at 1.0 | P.O. 7.4 §6.1.2 lists all of them as the transmission owner's tools | missing | the model can only move energy |
| Voltage band | REE per level (P.O. 1.4), generator buses | P.O. 1.4 §3.2 | correct | — |

Prime suspects for the remaining shortage: the missing reactive generation of renewables' connection
networks and distribution cables, and reactors that are always on. Sources: BOE-A-2014-6123 (RD 413/2014,
consolidated); BOE 18 Mar 2000 núm. 67 (P.O. 7.4); REE (2024) informe justificativo del nuevo servicio de
control de tensión.

### Step C: voltage in phase I, week 2–8 Dec 2024 (22 Oct)

`[redispatch.phase1].ac_check`: an AC check of every hour on phase I's schedule, starting units there
(RD9's loop). C1 = VL3 + ac_check with RD5's zones; C2 = the same with RD5 off entirely (pending).

| | VL3 (no AC check) | C1 | REE |
|---|---|---|---|
| phase I up / cost | 183 GWh / 37.3 M€ | **237 / 38.8** | 214 GWh / 38.2 M€ (+ phase II −12.3) |
| phase I daily shape vs REE | 0.94 | 0.79 | peak 05 h |
| real-time up / cost | 81 GWh / 4.0 M€ | **26.5 / 4.3** | 87 GWh / 28.1 M€ |
| real time: storage up / wind+solar down | 38 / 12 GWh | 6 / 6 | 0 / 0.2 |
| hours solved | 167 | 168 | |

- Voltage leaves real time: C1's 26.5 GWh is VL3's non-voltage residual (VL3X: 25.5), so the
  voltage-driven part fell from 55 GWh to about zero (REE: 0.3); the storage/wind/solar swap is gone.
- What remains in real time is the missing reserve mechanism (26.5 vs REE's 86.5 GWh): step E.
- Phase I is now 110 % of REE's. With no N-1 (off) and no distribution cause (30 % and 12 % of REE's
  phase I), the model's voltage part of phase I (~237 GWh) is about twice REE's (125 GWh): consistent
  with the audit's finding that the model's reactive balance leans toward shortage.

**C2 (AC check, RD5 off entirely)**: phase I 328 GWh (153 % of REE) for only 14.2 M€, mostly hydro
(297 GWh up; gas 23) with 113 committed unit-hours (C1: 1,005; gas 167 GWh up). Without REE's zone
counts the AC check meets the voltage need with hydro, which is too freely available in the model's
redispatch (no water budget in phase I, RD11 only prices it); REE's phase I is mostly gas. Real time
38.8 GWh, 162/168 hours (6 stopped at Ipopt's iteration limit). Not yet usable for a counterfactual.

**E1 (C1 + tertiary reserve, P.O. 1.5 §4.3)**: identical to C1 (real time 26.5 GWh, no reserve
starts). The requirement averages 2,843 MW (aFRR 1,202 + largest unit 1,107 + 2 % of demand 534), but
counted headroom averages 16,447 MW (minimum 3,230) because stopped reservoir and pumped hydro count in
full (`offline_hydro_counts`). The tertiary rule never binds; REE's shortage that week most likely came
from the supplementary reserve (forecast errors, §4.4; step E2, needs e·sios forecasts) and from hydro
being less available than the model assumes.

### Start-ups counted once, and phase II's down bids (C3, 23 Oct)

C3 = C1 + up mark-ups net of start-ups (RD10b: CCGT 0.46, coal 0.50) + phase II down bids (RD12,
`bid_da`), 2–8 Dec 2024, run in two lanes (2–5 and 6–8 Dec), 168/168 hours.

| 2–8 Dec 2024 | C1 | C3 | REE |
|---|---|---|---|
| phase I/II up / down | 237 / 216 GWh | 231 / 211 | 214 / 219 GWh |
| phase I + II cost | 38.8 M€ (150 %) | **30.8 M€ (119 %)** | 25.95 M€ |
| phase I starts | 132 | 137 | |
| real-time up / cost | 26.5 GWh / 4.3 M€ | 45.5 / 7.7 | 87 GWh / 28.1 M€ |
| real time: gas up / down; hydro up | — | 18 / 28; 24 GWh | combined cycles up 85 GWh |

Counting start-ups once brings phase I + II from 150 to 119 % of REE with the same decisions. Real
time grew: with the lower up mark-up, gas-for-gas moves are cheaper (18 up / 28 down), and hydro rose
24 GWh because the water budget (RD13) was not yet on. Next: C3 + RD13.

### Water budget on (C4, 23 Oct) — and why the budget must not touch reserve

C4 = C3 + `[redispatch.hydro_budget]` (tolerance 0), 2–8 Dec 2024, 168/168 hours.

| 2–8 Dec 2024 | C3 | C4 | REE |
|---|---|---|---|
| phase I/II up / down | 231 / 211 GWh | 234 / 214 | 214 / 219 GWh |
| phase I + II cost | 30.8 M€ (119 %) | 35.1 M€ (135 %) | 25.95 M€ |
| real-time up / cost | 45.5 GWh / 7.7 M€ | 55.8 / 16.5 | 87 GWh / 28.1 M€ |
| real time: gas up; hydro up | 18; 24 GWh | 30; 24 GWh | combined cycles 85 GWh |
| real-time starts for reserve (RD7) | 0 | 63 | |

Totals are now 96 % of REE's volume and cost, but by phase they moved away (phase I + II 135 %).
The budget itself holds: per hydro unit and day, real time + phase I stay within 1.0 GWh of the
BAL schedule (11 of 1,393 unit-days above it). Phase I turned reservoir hydro down 71 GWh, and the
24 GWh of real-time hydro up is that water given back later the same day.

The 63 reserve starts are a side effect: the cap lowered each hydro unit's pmax, so its headroom
dropped out of the reserve check (RD7/E1) and gas was started instead. A water budget limits
energy; reserve held but not used costs no water. **Fixed (code, 23 Oct):** the cap is now a
constraint `pg ≤ cap` in the solve (`hydro_budget_constrain!`), pmax stays physical
(`test_rd13.jl`: 17 tests, incl. a DC OPF on PowerModels' case5 where the cap binds). C4 ran on the
old code. How much hydro headroom REE really counts for reserve stays open: REE starts CCGTs for
reserve, so it does not count all of it; step E2 uses REE's own reserve requirement (e·sios 626,
P.O. 3.9) instead of guessing that share.

### December 2024 on Solstorm (dec_C4, dec_C2b, 23–24 Oct)

1–29 Dec 2024 from Lars Erik's full-year run 4 (`2024_r4_hydro_offered`, split run), one node
each, 12 lanes, 29/29 days solved; settings as C4 (`AC=on HB=on`) and C2b (`AC=on ZONES=off HB=on`),
on the code before the RD13 fix (`22f7a09`). Results copied back and compared locally.

| 1–29 Dec 2024 | dec_C4 (zones) | dec_C2b (no zones) | REE |
|---|---|---|---|
| phase I/II up | 1,256 GWh (156 %) | 1,076 GWh (134 %) | 806 GWh |
| phase I + II cost | 118.1 M€ (148 %) | 76.2 M€ (96 %) | 79.7 M€ |
| phase I up by fuel | gas 1,131, hydro 13 | gas 899, coal 44, hydro 54 | mostly gas |
| phase I starts | 555 | 148 | |
| real-time up | 229 GWh (59 %) | 233 GWh (60 %) | 390 GWh |
| daily phase I volume vs REE, correlation | 0.65 | 0.45 | |

Per week, phase I up (model / REE, GWh):

| week | dec_C4 | dec_C2b | REE |
|---|---|---|---|
| 2–8 Dec (the test week) | 256 | 238 | 214 |
| 9–15 Dec | 265 | 227 | 131 |
| 16–22 Dec | 314 | 259 | 202 |
| 23–29 Dec | 364 | 335 | 221 |

- **Without REE's zones, phase I now starts gas, not hydro** (C2b: hydro 54 of 1,076 GWh; before the
  water budget it was 297 GWh in one week). So the voltage need can come from the grid alone.
- **But phase I is too large outside the test week** (134–174 % of REE in 9–29 Dec): the week the
  settings were checked on fits, the rest of the month does not. Christmas week, with low demand,
  has the most. Suspects: the reactive balance leaning toward shortage (audit), and REE's phase I
  depending on conditions the model does not see. Next: the reactive-power sensitivities on one of
  these weeks, and phase I by hour of day per week.
- **Real time is 60 % of REE's**, as in the test week: REE's reserve redispatch is missing (step E2).

### Step E2 groundwork: what drives REE's real-time reserve redispatch (24 Oct)

Data: e·sios 2024 forecasts and actuals (`fetch_esios_forecasts.py`, token in `~/.esios_token`) and
REE's hourly real-time up for "too little upward reserve" (`rtr_up_rsi`, 4.89 of 5.42 TWh in 2024).

- **Not forecast errors.** Hourly correlation with REE's forecast revisions (H+3 vs D+1: demand,
  wind, PV) is +0.00 to +0.01, with the errors (actual vs D+1) −0.05 to −0.13; REE's reserve
  redispatch is the same 470–630 MW in every decile of the revision. The planned E2 (requirement
  from forecast errors) has no support in the data.
- **Ramps.** It peaks at 07–08 h (~1,150 MW) and 19–21 h (~1,900 MW) and follows the residual
  demand (10249) falling over the next 3 hours: r = −0.38; in the two deciles with the steepest
  fall (−6 to −10 GW in 3 h) it averages 1,200–1,330 MW and occurs in 80 % of hours, vs ~250 MW when
  residual demand is flat or rising. Reading: the markets schedule thermal units down/off as solar
  rises or demand falls, and REE keeps combined cycles on for synchronised upward reserve.
- **Model check, December (dec_C2b's BAL schedules):** synchronised headroom of running gas, coal and
  hydro averages 1,005 MW vs REE's requirement (mFRR 1788 + aFRR band) of 2,789 MW; counting only
  running units would be short in 96 % of hours (1,022 GWh vs REE's 355 GWh; r = 0.17). Counting
  stopped hydro in full (today's `offline_hydro_counts = true`, ~14,900 MW) never binds. REE counts
  something in between; next: derive it from REE's own schedule (I90 PDVP) and reserve redispatch,
  not by fitting the share to REE's total.
- **REE's own schedule (PDVP, 8,709 h of 2024):** synchronised upward headroom of running CCGT, coal,
  hydro and pumped turbines (REE capacities from the crosswalk) plus stoppable pumping averages
  14,600 MW (min 5,857), never below mFRR + aFRR (2,492 MW): that requirement is not the trigger.
  But REE's reserve redispatch follows the headroom closely (r = −0.54): 1,589 MW (action in 90 % of
  hours) in the lowest decile (~9,700 MW) down to 19 MW (2 %) in the highest (~18,700 MW); headroom is
  lowest at 19–21 h. So REE keeps a synchronised margin well above the formal requirement. The
  model's December BAL headroom (1,005 MW) is not comparable yet (REE's UGH hydro units carry whole
  portfolios); next: the same headroom with the model's units and capacities via the crosswalk.
- **Counted the same way** (CCGTs unit by unit, 50 units / 24.6 GW on both sides; hydro and pumping
  as totals; REE's UGH hydro portfolios cannot be mapped to model units): over 2024 REE's reserve
  redispatch follows **scheduled hydro** (r = +0.70) and pumping (−0.46), less the CCGT headroom
  (−0.30), hardly the number of CCGTs running (−0.04). Reading: hydro carries the upward reserve;
  when the schedule uses it for energy (evening peak) REE keeps CCGTs on; stoppable pumping at
  midday is reserve. December, model BAL vs REE PDVP per hour: CCGTs running 2.7 vs 14.3 (PDVP
  includes REE's phase I; with the model's ~10 phase I units ≈ 13 vs 14), CCGT headroom 187 vs
  3,345 MW, hydro scheduled 4,522 vs 3,141 MW (+44 %), pumping 316 vs 720 MW.
- Proposed E2 (to agree): requirement = REE's mFRR + aFRR (hourly, data); synchronised thermal
  headroom counts in full; hydro (running or stopped) counts only up to what its daily water budget
  leaves; judged first by timing (evening peak, weak midday) against REE.
- **Replay on dec_C2b (no runs), 1–29 Dec:** the real-time anchor (BAL + phase I) has 21.4 thermal
  units running, 1,682 MW thermal headroom, 804 MW pumping, 697 MW running-hydro headroom, ~14,500 MW
  stopped hydro; need 2,785 MW; REE's reserve redispatch 362 GWh, 59 % of it at 17–22 h.
  Thermal + pumping only (the proposal with the water budget used up): short 727 GWh (2× REE),
  r = +0.41, right in the evening (~1,500 vs 1,280 MW at 17–21 h) but far too much at midday
  (1,200–1,600 vs 125–205 MW at 11–15 h). Adding running hydro: 460 GWh, same midday error. Adding a
  share of stopped hydro: 2 % gives REE's total but is wrong at both times of day; 10 % gets midday
  right (145 vs 165 MW) and leaves the evening 4× too low (331 vs 1,277); half or all of it never
  binds. Stopped hydro varies too little over the day (16 GW midday, 10 GW evening) for any share to
  separate the two. **E2 on hold:** a rule would be calibrated, not derived. The model's evening has
  more reserve than REE's system, likely from phase I's surplus starts (134 % of REE; phase I + real
  time up 1,309 vs REE 1,196 GWh): revisit after the phase I sensitivities.

### Connection-network sensitivity (9–15 Dec, Solstorm, 24 Oct) — and a likely line-data error

C2b settings + the RD13 fix, `[reactors].res_connection_mvar` = 0 / 1,000 / 2,000 / 3,000 (code
`8c59466`), 7/7 days each.

| 9–15 Dec | phase I/II up | phase I + II cost | real-time up | RT voltage starts |
|---|---|---|---|---|
| r0 | 187 GWh | 12.5 M€ (94 %) | 34.6 GWh | 50 |
| r1000 | 241 | 16.4 (124 %) | 44.6 | 83 |
| r2000 | 296 | 20.9 (158 %) | 85.4 | 143 |
| r3000 | 371 | 26.7 (202 %) | 137.7 | 214 |
| REE | 131 | 13.2 | 122 (mostly reserve) | |

- More capacitive Mvar → more redispatch (≈ +60 GWh phase I per 1,000 Mvar). 400 kV buses sit at
  the **lower** limit (16 → 20 % of bus-hours; 2 % at the top) and more so with more Mvar: the OPF
  lowers voltages to cut line charging (∝ V²), i.e. a reactive **surplus**. **Correction:** the
  audit's reading (22 Oct, "buses at the lower limit ⇒ balance leans toward shortage") was wrong.
- **Line data:** `Data/lines.csv` gives 40,713 circuit-km at 400 kV and 35,376 at 220 kV (charging
  35.1 Gvar); REE: 22,013 and 20,189 km (Spain, end 2023; 2012 peninsula 20,104 / 18,317). 1,386 lines
  come in a/b pairs on the same bus pair and 1,310 of them have `circuits = 2` each (the other 790
  rows are mostly 1), and `data_preparation.jl` treats `circuits` as parallel circuits (X / N, B × N):
  a double-circuit line enters as four. Counted once: 25,032 / 23,458 km (1.14× / 1.16× REE). Shared
  input data, so a group issue; on this branch a switch, off by default, to test on 9–15 Dec.

### Duplicate lines counted once (`DEDUP=on`, Solstorm, 24 Oct)

`[network].dedup_ab_lines = true` (`888e4db`, line charging 35.1 → 21.9 Gvar), C2b settings + RD13 fix,
7/7 days and all hours solved in both runs.

| phase I/II up | without | dedup | REE |
|---|---|---|---|
| 9–15 Dec (s915_r0 → s915_dedup) | 187 GWh | 125 GWh | 131 GWh |
| 2–8 Dec (dec_C2b days → s28_dedup) | 238 GWh | 35.5 GWh | 214 GWh |
| AC-check voltage starts (unit-hours) | 30–88 per week | 0 on every day | most of REE's phase I |

- The duplicate lines drove the model's voltage redispatch: with them counted once, the units running
  absorb the remaining line charging and no unit is started for voltage on any day.
- Now the voltage need is too small: REE's phase I is mostly voltage (58 % on 2–8 Dec). 9–15 Dec
  matches REE's total only by coincidence; what remains is gas-for-gas reshuffling of running units
  (11 and 13 Dec: ~30 GWh up / 30 down, 1–2 starts), a separate question.
- Next: the connection-network sensitivity on the corrected grid (DEDUP=on + RESMVAR 1,000 / 2,000 /
  3,000 on 2–8 Dec), judged by cause (night voltage starts, units, daily shape). REE gives only
  "thousands of Mvar", so choosing the value is a calibration within that range.

### Connection networks on the corrected grid (DEDUP=on + RESMVAR, 2–8 Dec, Solstorm, 25 Oct)

| RESMVAR | phase I up | AC-check voltage starts | night 400 kV mean / at upper limit |
|---|---|---|---|
| 0 | 35.5 GWh | 0 | 1.018 pu / 6 % |
| 1,000 | 35.5 | 0 | 1.017 / 6 % |
| 2,000 | 35.6 | 0 | 1.016 / 5 % |
| 3,000 | 35.7 | 0 | 1.014 / 3 % |
| REE | 214 GWh (58 % voltage) | | overvoltage at night |

The Mvar is applied (configs, voltages move) but phase I does not change (identical hour profile, peak
14 h vs REE 05 h, r = −0.52): the running units absorb 3 Gvar more without a start. Synchronous units
get the full MVA circle (S = installed / 0.90) with the reactive box widened to ±S, so a 400 MW CCGT at
~160 MW absorbs ~410 Mvar; P.O. 7.4's obligatory band is ±15 % (~±60 Mvar), typical under-excited
limits about a third of rated MVA. Next: limit synchronous reactive power to (a) P.O. 7.4's ±15 % of
installed MW, (b) a typical capability curve (−0.33 / +0.6 of rated MVA, an assumption).

### Sourced parameter set with REE's 2024 zones (Solstorm, 25 Oct)

Approach agreed 25 Oct: every grid parameter from a source, not from the result; 2024 run once and
the gap to REE reported by cause; RD5 (REE's 2024 zones) on for testing 2024, off for 2035. All six
runs: DEDUP=on, AC check, RD5 zones, water budget, REE's band per level, RD4 0.98, REE's prices
(`7531498`); generator band `[generators].sync_q_frac` (P.O. 7.4) and connection networks varied.

| phase I/II up (cost vs REE), shape r | base: SYNCQ 0.15 | full MVA circle | 0.15 + RESMVAR 2,000 | REE |
|---|---|---|---|---|
| 2–8 Dec | 247 GWh (116 %), 0.91 | 226 (105 %), 0.95 | 245 (115 %), 0.92 | 214 |
| 9–15 Dec | 260 GWh (173 %), 0.91 | 244 (163 %), 0.94 | 259 (173 %), 0.91 | 131 |
| real-time up | 37 / 49 GWh | 32 / 48 | 37 / 49 | 87 / 122 |

- With RD5 on, the uncertain reactive parameters move phase I by only ~20 GWh; shape good (peak
  03–04 h vs REE 03–05 h).
- CCGTs running per hour before → after phase I: REE 9.2 → 17.5 (2–8 Dec) and 16.6 → 20.9 (9–15),
  model 0.2 → 7.7 and 2.2 → 7.1 (REE's PDBF = PDVP − phase I/II changes, I90). The model starts a
  similar number of CCGTs (+7.5 / +4.9 vs REE +8.3 / +4.3) from a day-ahead with almost none: the
  model's DA (run 4) runs 117 / 1,210 MW of CCGT vs REE's 3,200 / 6,635 MW — a market-model issue.
- 9–15 Dec excess = gas-for-gas reshuffling: model CCGT up 195 / down 113 GWh (net 82) vs REE
  111 / 13 (net 98); REE turns down hydro, pumped storage and others. Likely cause: the phase II down
  prices are nearly the same for every technology (95–98 % of p_DA), so the down choice is arbitrary.
- Real time ~40 % of REE with the wrong shape (r ≈ −0.6): REE's reserve redispatch missing (E2 on
  hold); the model's real-time starts are RD5 zone starts at night.
- Next: all of 2024 with the base case (`y24_base`, 5 nodes).

**Real time, two changes before the year (25 Oct):** (1) `[redispatch.mustrun].realtime = false`
(`62c20b1`): REE's zones in phase I only; the 92 night-time zone starts per week in real time were
a modelling error since step C. (2) Reserve replay on t28_base / t915_base (real-time anchor, REE's
mFRR + aFRR), sourced rules only:

| shortfall, GWh (REE's reserve redispatch) | 2–8 Dec (83) | 9–15 Dec (111) | timing r hourly, 2–8 / 9–15 |
|---|---|---|---|
| running thermal + stoppable pumping | 199 | 163 | +0.71 / +0.49 |
| + running hydro headroom (stopped hydro not counted) | 127 | 100 | +0.63 / +0.35 |
| + all stopped hydro (today) | 0 | 0 | — |

Reserve held by synchronised units only comes close in volume and evening share (47 / 45 % at
17–22 h vs REE 55 / 46 %), with too much at 23 h and midday; a replay, not a run. In the model:
E1's tertiary requirement (largest unit + 2 % of demand ≈ 1.6 GW, close to REE's mFRR requirement
~1,570 MW) with `offline_hydro_counts = false` (`make_config --sync-reserve`, Solstorm RESERVE=sync).

**Run (t28_rt, t915_rt; RTZONES=off, RESERVE=sync):** real-time zone starts 0 as intended (the 82 / 47
`compare_ree` showed as "voltage-zone" were phase I's AC-check starts, now counted apart, `f63770e`).
The reserve rule overshoots: real-time up 211 GWh (REE 87) and 559 (REE 122), cost 102 / 235 M€
(REE 28 / 37), from 12.7 / 19.0 CCGT starts per hour at ~195 MW minimum load; shape r = 0.20 / 0.91.
Cause: with `tertiary_ramp15` a running CCGT counts only what it reaches in 15 minutes, so a ~1 GW
shortfall takes ten or more starts; the replay had no such limit. REE's real-time action for
"insufficient upward reserve" is about the coming hours (it starts CCGTs, which take hours), so a
running unit's whole headroom should count: `--sync-reserve-hours` (Solstorm RESERVE=sync_hours).

**Run (t28_rth, t915_rth; RESERVE=sync_hours):** real-time up 46 GWh (REE 87, 0.53×) and 46 GWh
(REE 122, 0.38×), 58 / 37 reserve starts, shape r = −0.21 / −0.45. Decision rule set before the run:
within 0.5–2× of REE in both weeks and REE's timing. Neither variant passes (sync: timing in one week,
2.4–4.6× the volume; sync_hours: too small in 9–15 Dec, wrong timing in both). REE lies between them;
choosing a point would be fitting. **Decision (25 Oct): the year runs without a reserve rule** (zones
off in real time only); real time is a documented gap with the mechanism known from REE's data.
Full year: `y24_base` = AC=on HB=on DEDUP=on SYNCQ=0.15 RTZONES=off.

### The full year 2024 (`y24_base`, Solstorm 5 nodes, 25–26 Oct; on the results website as "2024 redispatch REE way")

8,721 of 8,736 AC hours solved; markets from Lars Erik's run 4 (offered).

| 2024 | model | REE | model / REE |
|---|---|---|---|
| phase I/II up / down | 14,003 / 12,824 GWh | 13,537 / 13,596 | 103 % / 94 % |
| phase I + II cost | 1,244 M€ | 1,220 M€ | 102 % |
| phase I hour-of-day shape | peak 04 h | peak 04 h | r = 0.95 |
| real-time up / cost | 2,139 GWh / 184 M€ | 5,397 / 1,284 | 40 % / 14 % |

The year total hides offsetting seasonal errors: the model's phase I is ~1,080–1,280 GWh in every
month while REE's goes from 682 to 1,982; daily r over the year 0.38. Phase I model / REE by month:
Jan 1.60, Feb 1.43, Mar 0.81, Apr 0.58, May 0.69, Jun 0.97, Jul 1.38, Aug 1.26, Sep 1.14, Oct 1.23,
Nov 1.13, Dec 1.42. Real time 0.26–0.68 every month.

By technology (phase I/II up, GWh): REE raises CCGT (1,859–2,344 per season), coal (437–597) and,
in spring, **nuclear (2,491)**; the model only CCGT (3,085–3,378 per season), coal 0–80, nuclear 0.
Day-ahead before phase I (REE's PDBF = PDVP − phase I/II, I90) vs the model's DA:
- nuclear, spring: model 9,050 GWh vs REE 7,462 before phase I and 9,294 after. The model's nuclear
  input already contains REE's spring nuclear redispatch (input from actual output, i.e. after
  REE raised the units that had offered themselves out at low prices), so its phase I has nothing to
  do: most of the spring gap. Other seasons ≈ REE.
- coal: model DA 0 in every season (REE 57–184 before, 497–715 after phase I), and the model's
  phase I almost never starts coal.
- CCGT: model DA close to REE in winter, lower in summer/autumn, higher in spring.
Next: zone- and unit-level analysis (Asturias / Soto de Ribera), why CCGT beats coal in phase I; then
test fixes: nuclear DA from REE's PDBF for 2024 tests + phase I allowed to raise nuclear; coal.
(26 Oct, Magnus: data issues such as the nuclear input are given; look only for structural errors.)

**Structural errors in the year (26 Oct):**
1. *Bid table gaps:* `Solar:Solar Thermal` is not in `bids_fitted.csv` and falls back to
   `down_markup = 0`, so turning it down costs nothing in REE's objective: phase I turns down 3.1 TWh
   of solar thermal in 2024 (PV 3.5, hydro 3.0, pumped 1.3, CCGT 1.1, wind 0.8 TWh). Every
   technology needs a fitted value or its fuel's.
2. *Zones too coarse for units REE needs specifically:* REE's coal redispatch is Aboño 2 (G0058,
   1,945 GWh on 358 days at 181 €/MWh; Soto de Ribera 3 41 GWh, Aboño 1 27, Los Barrios 2). The model
   meets the zone "Soto de Ribera" (6 members: Aboño 1/2, Soto 3 coal; Soto 4/5 CCGT; one more) with
   CCGTs (61 vs 103 €/MWh) and never runs Aboño 2. Phase I units match REE's in 34 % of REE's
   unit-days (1,841 of 5,384). Fix: unit-specific requirements for units REE kept on in phase I on
   most days (I90; 2024 only, like RD5).
3. *Real time reshuffles:* without border flows, real time is ~2.1 TWh up / 1.8 down: CCGT 823 up /
   902 down, hydro 603 up (water given back), solar thermal 266 / 168, PV 264 / 511, wind 104 / 128;
   peak at midday. REE's real time acts only on constraints. Renewables move almost for free under
   the cost rule (up mark-up 0, refund ≈ p_DA). To check: cost-driven swaps or AC fixes after the
   intraday changes; candidate fix: a minimum-deviation real time.
4. *Down side without a merit order:* refunds 93–98 % of p_DA for every technology; CHP and nuclear
   frozen, while REE turned down 0.8 TWh CHP and 0.9 TWh nuclear (I90, crosswalk; 6 TWh of REE's
   down is on units not in the crosswalk, mostly renewable aggregators).
5. *Started units above minimum load:* 20–40 % of started units' phase I energy (127–500 GWh a
   month); REE starts at technical minimum. Cause to find (phase I network check with the halved
   duplicate-line ratings, or the cost rule).
Phase I consists almost only of starts (37–48 unit-days a day, ~10 h on); raised running units
0–8 GWh a month.

**Fixes and diagnostics (26 Oct):**
- Fix 1 (`98afcd8`): `bids_fitted.csv` covers solar thermal (PV's values: no thermosolar unit in the
  crosswalk), offshore wind (onshore's), mini hydro (run-of-river's); a technology missing from the
  table takes its fuel's mean mark-ups, never 0 (`test_bids_fallback.jl`).
- Fix 4 (`98afcd8`): `[redispatch].down_only = ["Nuclear", "CHP", "CHP_Waste"]` (make_config
  `--down-only`, Solstorm DOWNONLY=on): pmax = schedule, pmin = CHP blocks' min_frac or
  `down_only_min_frac` (0.5) × installed; redispatch builds only (`test_down_only.jl`, 28 tests).
- Diagnostic 3, real time (every 4th day of y24_base): CCGT down 885 GWh, of which 90 % undoes phase
  I's change; hydro up 516 (100 % undoes phase I), PV up 236 (96 %), solar thermal up 253 (100 %); CCGT
  up 920, 77 % on units phase I and intraday left alone. Real time mostly takes back phase I: phase I
  is computed on the DA schedule and added on top of a BAL schedule whose intraday markets never saw
  it (run 4 ran without phase I), so the rebalancing is counted twice. Structural fix: phase I in the
  market chain (`in_chain`, built 21 Oct; not yet with the AC check, needs the markets rerun).
- Diagnostic 5: started CCGTs sit at ~48 % of capacity (median), as REE's at minimum load; above
  0.55 in 25 % of unit-hours (14 % of their energy), mostly 12–21 h (37–46 %), at night 5–16 %. Likely
  the free solar-thermal down (fix 1); to recheck on the test pair f_apr / f_dec.

**Test pair of fixes 1 + 4 (f_apr 8–14 Apr, f_dec 2–8 Dec; vs the same weeks in y24_base):** totals
unchanged within 1 % (phase I/II up 286 → 283 / 247 → 248 GWh, REE 376 / 214; cost 71 % / 116–117 % of
REE; real time 29 → 30 / 35 → 36 GWh). Solar thermal turned down 62 → 9 / 44 → 4 GWh, but PV turned
down rose by about as much (65 → 111 / 46 → 76): the down side still has no merit order (every
technology refunds 93–98 % of p_DA), so the next-cheapest renewable takes over. Nuclear and CHP are
never turned down (CHP refunds 92.8 %, nuclear 0 %: last in line). Started CCGTs above 0.55 of capacity
unchanged (day 20 % / 46 %, night 3 % / 5 % of unit-hours), so not caused by fix 1's bug; measured
against minimum load (0.48) only 1–5 % of their energy: small, left alone.

**Fix 2, unit-specific requirement (f2_apr, f2_dec, Solstorm, 27 Oct; vs f_apr / f_dec):** units REE
raised in phase I on ≥ 183 days of 2024 (Aboño 2, Cartagena 1, Besós 5, San Roque 2, Aceca 4, Bahía de
Bizkaia, As Pontes 5) required in REE's hours (`6d8bcfc`).

| | Apr before / fix 2 / REE | Dec before / fix 2 / REE |
|---|---|---|
| phase I/II up | 283 / 314 / 376 GWh | 248 / 285 / 214 GWh |
| phase I + II cost vs REE | 71 % / 84 % | 117 % / 134 % |
| units per hour | 7.6 / 8.7 / 9.5 | 6.4 / 7.8 / 7.9 |
| unit-days matching REE's units | 47 / 70 of 121 | 66 / 83 of 116 |
| coal up | 0 / 26.5 GWh | 2.4 / 21.7 GWh (REE 24.7) |
| CCGT up | 262 / 266 GWh | 228 / 247 GWh (REE 190) |

Aboño 2 on 136 (Apr) and 104 (Dec) hours a week (before 0). Unit choice clearly closer to REE; volume
closer in April, further over in December: the required units come on top of the other starts
(started unit-hours 2,509 → 2,684 in Dec), so the zone counts are not what drives the other CCGT starts.
Level 1 (l1_apr, l1_dec): still running when packed (27 Oct), to be copied again.

**Level 1, phase I's unit commitment inside the chain (l1_apr, l1_dec; vs f2_*; 27 Oct):** markets
rerun with run 4's settings (`solstorm_start_inchain.sh`), AC check and real time after.
- Real time reversing phase I: Apr 86 % → 10 %, Dec 82 % → 17 %; April solves 168/168 hours (157).
- Real time's volume and shape unchanged in substance: up 30 → 35 / 36 → 29 GWh (REE 162 / 87),
  shape r = −0.18, peak at midday (REE 17–20 h); phase I unchanged (314 / 281 GWh).
- **Intraday prices fall:** Dec ID2 100.4 → 69.0, ID3 108.1 → 72.7, CID 102.4 → 69.2, BAL 103.8 → 62.7
  €/MWh (DA 93.1 → 91.7); real Dec 2–8: DA 104.1, IDA2 102.0, IDA3 108.4, continuous 100.1. April
  ID2 −6.3, ID3 −11.5. The reversal moved from real time into the intraday markets: units phase I
  turned down sell the energy back there. In Spain phase I/II's changes carry security limits the
  intraday markets must respect (P.O. 3.2; per unit in I90DIA34/35); the model keeps phase I's
  started units on (UC_COMMIT) but does not cap the units it turned down.
- Not for the year as built. Next: a cap in ID2–BAL for units phase I turned down, then Dec again.

**Security limits (l2_apr, l2_dec; `845223b`, 27 Oct):** in ID2–BAL a unit phase I turned down may
not sell back above its post-phase-I output, a unit it raised not below it.

| €/MWh | run 4 | in chain | in chain + limits | real |
|---|---|---|---|---|
| Apr ID2 / ID3 / CID / BAL | 28.7 / 33.6 / 36.6 / 35.8 | 22.4 / 22.2 / 34.5 / 34.8 | 24.9 / 33.7 / 36.0 / 35.5 | (no auctions) |
| Dec ID2 / ID3 / CID / BAL | 100.4 / 108.1 / 102.4 / 103.8 | 69.0 / 72.7 / 69.2 / 62.7 | 75.3 / 86.6 / 88.0 / 89.0 | 102.0 / 108.4 / 100.1 / — |

Real time: up 19 / 22 GWh (REE 162 / 87), shape r = +0.08 / −0.10 (outside the chain −0.47 / −0.36),
reversing phase I 40 % / 34 % (outside 86 / 82 %). Solar sold back above its limit 109–119 → 1 GWh
(Dec). Left, measured against the limits themselves (phase I's output before the AC check): hydro
13–25 GWh and gas 20–25 GWh (Dec) above the upper limit. Cause: the cap was skipped whenever it fell
below the unit's floor in the market (hydro's market minimum is above what phase I's grid model allows;
a committed gas unit's minimum load). Fixed: the unit is held at that floor instead (as close to the
limit as the gate allows, never infeasible). Next: Dec again (l3_dec).

**Limits held at the floor (l3_apr, l3_dec; `bdef355`, 29 Oct):** April 167/168, December 168/168 hours.

| €/MWh | run 4 | in chain + limits (l2) | held at the floor (l3) | real |
|---|---|---|---|---|
| Apr ID2 / ID3 / CID / BAL | 28.7 / 33.6 / 36.6 / 35.8 | 24.9 / 33.7 / 36.0 / 35.5 | 25.2 / 31.0 / 36.6 / 35.7 | (no auctions) |
| Dec ID2 / ID3 / CID / BAL | 100.4 / 108.1 / 102.4 / 103.8 | 75.3 / 86.6 / 88.0 / 89.0 | 77.3 / 94.5 / 90.0 / 98.1 | 102.0 / 108.4 / 100.1 / — |

- Energy above the upper limit in BAL: hydro 25 → 0 GWh (Dec), 19 → 0 (Apr). Left: gas 15.4 GWh (Dec,
  84 unit-hours, 13 units) that phase I switched off (limit 0) but the DA had committed; ID2 holds them
  at minimum load (~48 % of DA output). The floor rule as designed; small against phase I's 266 GWh down.
- Phase I, its cost and real time unchanged against l2 (phase I/II 314 / 281 GWh; real time up 17.5 / 22.2
  GWh, REE 162 / 87; reversing phase I 42 % / 41 %, outside the chain 86 / 82 %).
- **ID2 in December is still 23 €/MWh low**, flat over the hours of the day (−21 to −24), and 14 below the
  run's own DA (run 4: 7 above). By price setter: gas/coal hours 137–142 vs run 4's 179–184, pumped-storage
  hours 59 vs 100, reservoir hours 96 vs 110, wind hours 0.2 vs 20. ID3, CID and BAL are within 6–10 of
  real.
- By day the weekly mean misleads, and no control run is needed. From 4 Dec on, the DA equals run 4's,
  and on 4–6 Dec ID2 equals run 4's too (so the code base reproduces run 4). The gap sits on 2–3 Dec (run
  4's ID2 10–44 above its DA, l3's at its DA: phase I's committed units remove that intraday scarcity) and
  7–8 Dec (pumped storage / wind set ID2 at 27 / 0.2, the days with most phase I, 58–59 GWh up).
  Against the real IDA2 per day (140 144 131 125 108 43 24): run 4 140 181 94 93 90 84 20, l3 98 139 94 93
  90 27 0; mean absolute error 24.1 (run 4) vs 24.9 (l3). CID: 33.7 vs 29.6. Both models are ~30 low on
  4–6 Dec (a market-model gap, not phase I). l3's clear misses: 2 Dec (98 vs 140) and 8 Dec (0 vs 24).
  Level 1 with the limits is as close to real intraday prices as run 4: ready for the year.

**Ramp limits in phase I (`f25bda7`) and the December month on Solstorm (`ly2_dec`, 30 Oct):** 4 weeks in
parallel, 93–103 min each, 166–167/168 h solved, no gate cleared without the limits. Phase I's DC schedule breaks
no ramp limit (l3 week: 48 unit-hours before). 2–29 Dec against REE: phase I up 1,228 vs 769 GWh (160 %), phase I
+ II cost 121 vs 77 M€, real time 19 vs 113 M€ (17 %), ID2 102 vs real 110 €/MWh (MAE 16).

**Review of the whole redispatch (30 Oct) and fixes 1–4** (explainer: claude.ai artifact "Redispatch Finish Line"):
1. *Load shed under the limits:* 11 Dec shed 14.7 GWh (run 4 3.4); a gate that sheds load with the security
   limits is cleared again without them when that sheds less (`sec_limits_fallback`, logged "cleared without").
2. *Balearic Islands counted as redispatch:* load.csv puts 1.54 % of OMIE's load (~430 MW) on the Mallorca buses,
   OMIE's load only holds what the HVDC link (~200 MW) buys; phase I ran island plants for the rest (109 GWh in
   Dec, 28 units) and took the same energy off the peninsula. `[redispatch].islands_load_to_link` (on in
   make_config): island load held to 95 % of the link's rating, the excess back on the peninsular loads pro rata,
   in phase I, its AC check and real time.
3. *Phase II's down order:* the price fit made CCGTs the cheapest to turn down (0.023) and wind among the dearest
   (0.054); REE's 2024 phase II volumes say the opposite (CCGT 0.13 of 11.1 TWh, coal ~0, renewables about half,
   nuclear 0.74). bids_fitted.csv: CCGT and coal 0.10, wind = PV = solar thermal 0.031, nuclear 1.0 → 0.06.
4. *Cartagena:* on 11–13 Dec phase I turned down Escombreras (41 GWh), El Fangal (28) and Besós 5 (26) and started
   84 GWh with no requirement. Phase I now writes `rd_phase1_binding.csv` (branches at ≥ 99 % of rating per hour).

**Fixes 1–4 on December (`ly3_dec`, `d0457b0`, 30 Oct):** 168/168 h every week, 74–86 min. Fallback used on
11 Dec only (ID3, all CID gates, BAL): 0 MWh shed (with the limits up to 14 GWh; run 4 3.4). Island plants in
phase I 109 → 16 GWh, in real time 97 → 10. Phase I/II down: wind 709, solar 114, gas 121 (was 286; REE 27),
nuclear 12, hydro 3 (was 405; REE ~235). Phase I up 1,056 GWh (DC) / 121–205 % of REE per week. ID2 108 vs real
110 €/MWh (MAE 14), CID 107 vs 108.
- *Binding branches in phase I* (rd_phase1_binding.csv): 44 branches, 3,057 branch-hours. Most: the French ties
  TR_65a15878 (Irún, 220/225 kV, 240 MW, 456 h), TR_fa1d5cde (Pyrenees, 384 MW, 442 h), LTGES1027 (Hernani–Argia,
  387 h), and on 11–13 Dec TR_9af01115: 3,373 MW of CCGTs (Escombreras, El Fangal, Cartagena) sit on the 220 kV
  bus ES00347 behind one 600 MW 220/400 kV transformer, the 400 kV bus ES00348 has none (data: plants on the wrong
  voltage level?); Besós (1,671 MW) behind a 393 MW 220 kV line (LTGES1146). REE's base-case overload cause is
  0.25 % of phase I. Test: `--uprate redispatch_realism/data/uprate_phase1_binding_dec.csv` (all 44 at 3× nominal).
- *Real time gave phase II back:* 30.5 of its 31.9 GWh of wind up undid phase II's wind down, paid for by gas
  down (64.5 GWh), at a negative real-time cost. `[redispatch.phase1].security_limits_rt` (on with the limits in
  make_config; `--no-rt-limits` off): the limits hold in real time too (`apply_phase1_limits_rt!`).

**Real-time limits and the congestion test (`ly4_dec`, `ly4u_dec` = + 44 branches at 3×, `af3b790`, 30 Oct):**

| 2–29 Dec | ly3 | ly4 | ly4u | REE |
|---|---|---|---|---|
| phase I up | 1,145 GWh (149 %) | 1,145 (149 %) | 1,076 (140 %) | 769 |
| phase I + II cost | 115 M€ | 115 | 110 | 77 |
| real time up / cost | 100 GWh / −2.0 M€ | 103 / +2.5 | 64 / +2.0 | 369 / 113 |
| gas turned down | 121 GWh | 121 | 49 | 27 |

- Real-time limits: real time undoes 13 % of phase I (ly3 53–76 % in three weeks), wind put back 32 → 9 GWh, cost no
  longer negative. Prices unchanged (Dec DA 108, ID2 108, CID 107–108, BAL 108–109 €/MWh).
- Congestion explains little: −69 GWh of phase I with all 44 branches relaxed (1,064 branch-hours still bind).
- **The excess is energy per started unit, not the number of units:** units per hour model / REE 7.4 / 7.9, 4.8 / 5.0,
  8.5 / 7.1, 8.6 / 9.0, but 205–270 vs 146–170 MWh per unit-hour. In zones with a need, REE's day-ahead had 0.59 units
  online per zone-hour, the model's 0.55 (the day-ahead is not the cause); REE raised 1.23, the model starts 1.47.
  REE runs the CCGTs it starts at 0.39 of capacity (< 700 MW) and 0.18 (2x1), I90 median, Jan–Jun 2024 (Jul–Dec
  0.38 / 0.21); the model at 0.48 / 0.25. `[redispatch.startups].min_load_1x1 = 0.39`, `min_load_2x1 = 0.18`
  (make_config; overrides [unit_commitment] for the redispatch only, the markets keep theirs).
- Hydro was turned down 2–3 GWh (REE ~235 incl. pumped): its down mark-ups (0.037–0.047) sat just above wind/PV
  (0.031). REE's phase II prices do not separate them (0.95–0.97 of p_DA): hydro, pumped, run-of-river 0.031.

**Minimum loads and hydro down (`ly5_dec`, `ly5u_dec`, `1c44293`, 31 Oct):** 168/168 h, 85–95 min a week, but the
fallback cleared ID2–BAL without the limits on 22 of 28 days. Cause: phase II turned **pumped storage** down 449 GWh
(ly4: 1), i.e. into pumping, at its new 0.031 mark-up; phase I has no state of charge, the markets require each pumped
unit's day to balance (`sum(draw) == 0`, SOC window), so held at phase II's pumping the markets had no solution
(the feasible days are those with ≤ 13 GWh of hydro down). Pumped storage back to 0.047; reservoir and run-of-river
stay at 0.031. Phase I (computed before the markets, so valid): 1,052 vs 769 GWh (137 %; ly4 149 %), cost 107 vs 77
M€; of it the DC schedule 892 GWh (116 %), started units at a median 0.39 of capacity, and the AC check's own moves
214 GWh up / 157 down (zones already met in the DC step; voltage possibly counted twice [open]).

**Steps B and C of the sourced plan (31 Oct): everything fitted on 2024 refitted on Jan–Jun (O14), phase II by
REE's rule.** Basis: P.O. 3.2 (BOE-A-2024-6215) §6.2.2: in phase II, with excess generation, REE takes the offers to
reduce the schedule in decreasing price, ties pro rata (renewables, then high-efficiency CHP, kept longest); I90
Jan–Jun 2024.
- *Phase II down* (`fit_phase2_bids.py --days 2024-01-01 2024-06-30`, accepted prices / p_DA, energy-weighted
  median): CCGT 0.942 (→ down_markup 0.058), reservoir 0.922 (0.078), run-of-river 0.919 (0.081), CHP waste 0.914
  (0.086), wind 0.893 (0.107), gas CHP 0.875 (0.125), biomass 0.843 (0.157), PV 0.839 (0.161), oil 0.660 (0.34),
  nuclear 0 (1.0). They replace the 30 Oct values (CCGT/coal 0.10, nuclear 0.06, wind = PV = hydro 0.031), which were
  judgement, not fits. The fit sees only accepted offers (state as a limitation). Fallbacks by fuel: gas turbine =
  CCGT, solar thermal = PV, mini hydro = run-of-river. Coal 1.0 (no Jan–Jun down data; REE ~0 in 2024).
  **Pumped storage 1.0 (kept out), a stated deviation:** its fit (0.896) sits next to wind's, and phase I has no state
  of charge while the markets balance storage daily — the ly5 failure. Back in once phase I has the balance (step J;
  P.O. 3.2 §6.1.2, §6.2.1 allow pumping in both phases).
- *Phase I up, net of start-ups* (`fit_upmarkup_net.py`, Jan–Jun, model costs and start-ups from y24_base Jan–Jun):
  CCGT 0.451 (was 0.46), coal 0.403 (was 0.50; the script's crosswalk filter missed "coal" before, fixed).
  Storage up 0.59 (RD11, 1.59 × p_DA) stays a full-year fit: Jan–Jun has 25 GWh of pumped phase I up at a day-ahead
  price near 0, no usable ratio.
- *Named units (fix 2)*: chosen on Jan–Jun (`build_unit_requirement.py --select-days 2024-01-01 2024-06-30
  --min-days 91`): ABO2, ACE4, BAHIAB, BES5, CTGN1, SROQ2 (PGR5 drops out); the hours stay REE's own (input data).
- *Voltage zones (RD5)* unchanged: they describe where REE had voltage needs in 2024 and go with the hourly needs,
  which are input data for the whole year (Jan–Jun seeds would drop Arcos, Palos and Soto de Ribera, whose needs
  are only in Jul–Dec). Stated as a 2024-data input, not a fit.
- Consistency checked before running: CCGT first down is held at minimum load where committed; reservoir hydro down
  meets the markets' hydro budget (an upper limit); no storage balance is touched.

**Run A (`ly6_dec`, `f494156`, 31 Oct):** 168/168 h, fallback only on 11 Dec. Phase I 985 vs 769 GWh (128 %; DC
schedule 892, 116 %), cost 103 vs 77 M€ (134 %), 193 vs 158 MWh per started unit-hour; down: wind + solar 569, hydro
109, gas 120, nuclear 12 (REE ~366 / ~235 / 27 / 12); real time 94 GWh / 2.4 M€; ID2 107 vs 110 (MAE 13).

**Step I (diagnostic, ly6):** the AC check adds 185 GWh up / 135 down. 135 GWh is moved both ways in the same hour
(wind 67 up / 95 down, solar 27 / 32: a swap between locations); P.O. 3.2 §6.1.3 a: among valid solutions REE takes
the one that moves least energy. Its starts are 169 GWh (gas ~90, mostly Catalonia: Tarragona, Puerto de Barcelona,
Plana del Vent, Besós 5); 4 GWh of them fall in a zone-hour where REE raised units for voltage (I90 SOT/COT).
Without the swap phase I would be ~122 % of REE. Not changed yet.

**Step F: `stage_costs.py`** (O7): per hour, the price of each gate and the energy it re-trades, balancing (CID → BAL)
against REE's aFRR + mFRR + RR energy and prices, phase I + II and real time by P.O. 14.4 against e·sios rt1/rt2/rtr,
and the resource cost (Σ cost × output) of the day-ahead schedule and of the final dispatch; by NUTS2 region the model's
phase I and real time against REE's phase I up (I90, mapped units). ly6, 2–29 Dec: balancing 360 up / 363 down GWh vs
REE 547 / 487, value 0.1 vs 40.2 M€ (one balancing price for both directions in the model, separate up and down prices
in Spain); physical cost of all adjustments after the day-ahead 74 M€; phase I by region model / REE: Cataluña 216 /
150, Andalucía 152 / 126, C. Valenciana 107 / 73, País Vasco 71 / 74, Galicia 52 / 40, Castilla-La Mancha 31 / 28 GWh.

**Step E: a demand-driven rule for the voltage-zone needs (`build_zone_need_rule.py`, for 2035).** Basis:
Davi-Arderius & Schittekatte (2023) (low demand → surplus reactive power → REE starts synchronous units); REE's 2024
data agrees: units raised for voltage per hour (I90 SOT/COT) vs national load r = −0.80 (Jan–Jun), −0.65 (Jul–Dec);
11.3 units/h in the lowest load fifth vs 2.1 in the highest (Jan–Jun; Jul–Dec 9.9 vs 2.4). Rule per zone and load
decile (edges in MW from Jan–Jun): need = REE's median units online when P(need) ≥ 0.4 (threshold chosen on Jan–Jun by
F1). Test on Jul–Dec 2024 (not used in the fit): 7.1 units required per hour vs REE 6.9, hourly r = 0.69, zone-hours
68 % precision / 72 % recall. `--apply <date,hour,load_mw>` writes a file in voltage_zone_requirement.csv's format;
a 2035 run points `[redispatch.mustrun].requirement_file` at it. Assumes the 2024 load–voltage relation carries over
(more solar and new lines in 2035 can shift it; to state). Also usable on 2024 itself, to test phase I without
REE's own hourly needs (removes the circularity of step 6).

*Out of year (9 Nov, `zone_rule_test_2023.py`, committed before running):* fitted on 2024, tested on 2023 against
REE's transmission-grid needs (2023 codes most voltage and N-1 as RTT, so voltage alone is not the same records in both
years): R0 load hourly r 0.66 at 1.02× REE's size; R1 net load 0.49 (0.95×); C "units already scheduled" 0.48
(2.22×). R0 kept. *The named units (fix 2) as a rule* (`unit_rule_test.py`): right size, weak timing (Jul–Dec r 0.27,
2023 0.21). REE's causes show why: Aboño 2 is raised 100 % for distribution-grid requests (RTD, 1.94 of 2.05 TWh),
Besós 5 46 % for N-1, the others for voltage at the plant itself. **Decided 9 Nov: fix 2 is dropped** (REE's choices,
not costs; the model's own performance is shown without it).

*In the model (`--zone-rule`, 9 Nov):* `[redispatch.mustrun].rule_file` = `data/zone_need_rule_model_load.csv`, the
rule refitted on the **model's own DA demand** (`data/model_load_2024.csv`, from the year run's da_profiles; the
model's demand is 4 % below OMIE's physical generation and the bins are deciles, so OMIE's edges put only 38 % of
model hours in the same bin). Jan–Jun fit, Jul–Dec test: 7.1 vs 6.9 units/h, r = 0.71, precision 68 %, recall 69 %.
The chain fills the zone needs from each study day's DA demand before any stage (`rd_mustrun_from_rule!`), so one
mechanism serves 2024 and 2035 (2035 demand above 2024's peak falls in the top bin: one zone with a need). Test
`test_zone_rule.jl`: all 37,176 zone-hours of 2024 equal Python's `apply_rule`.

**Grid data checked against REE (step L, 1 Nov): plants at REE's connection voltage, border junctions.** Source: REE,
"Capacidad de acceso ocupada por posición de conexión" (1 Jul 2024; existing conventional positions "EvCo_Exist").
Of 30 large thermal units matched by site and size, 15 (10.1 GW) sat at another voltage than REE's, plus El Fangal
(Nueva Escombreras 400, NES400-AES1–3; also CNMC report on AES Cartagena, BOE 2001 400 kV line) and Escombreras
Iberdrola (Fausita 400, FAU400-GR1; mapped to the model's 400 kV bus at its own site, the model has no Fausita bus):
Almaraz 1–2, Ascó 1–2, Trillo, Cartagena 1–3, El Fangal 1–3, Escombreras Iberdrola, Palos 1–3, Escatrón 3, Soto de
Ribera 4–5 at 400 kV (model 220), Bahía de Algeciras at 220 (model 400). Every one has a model bus at its own site with
REE's voltage: `data/unit_bus_override.csv` (19 units), `[redispatch].unit_bus_override`. Besós 3–5 are at Besós Nuevo
220 kV in REE's list (the model's level is right; its single 393 MW line out of ES01113 is not checked yet [open]);
Aboño and Soto de Ribera 3 are not in the list [open]. The 220/225 kV "transformers" to France (TR_65a15878,
TR_fa1d5cde) join two national labels of one level at one site (Arkale–Argia and Biescas–Pragnères are 220 kV lines
with phase-shifters, REE / CESI); `[redispatch].junction_rating_mw = 2000`: transformers with ≤ 5 % between their
sides get PyPSA-Eur's junction rating (Hörsch et al. 2018, text companion; PDF check pending). Both only in the
redispatch networks (`rd_network_fixes!`: phase I, its AC check, real time); the copper-plate markets are untouched.
Parse-checked; test: one December run after ly7.

**ly8 results (2–29 Dec 2024, Solstorm, 2 Nov): the grid fix passes.** ly8 = ly7 + the grid fix above, nothing else
(phase II still B). Pass marks set before the run: fewer phase I branch-hours at their limit 2,941 → 2,550 (38 → 33
branches); no new infeasible hours (all 672 phase I hours solved in both; final AC 1 → 0 unsolved hours, load shed
245 → 31 MWh; the markets' fallback still only on 11 Dec, 24 → 21 gates); intraday prices within 2.6 €/MWh (DA
unchanged, ID2 −0.9, ID3 +1.5, CID +2.6, BAL +0.8). Against REE (compare_ree.py): phase I up 1,010 → 906 GWh (131 →
118 % of REE's 769), phase I + II cost 110.3 → 102.5 M€ (143 → 133 % of REE's 77.0), real time up 168 → 107 GWh (REE
369, of which 341 reserve, a stated gap). Where the binding went: the false 220/225 kV junctions to France 915 → 0
hours, but the real 220/225 kV ties now bind instead, LTGES0177 (Arkale–Argia, 432 h) and LTGES1002 (the line into
Biescas, 401 h), at PyPSA-Eur's generic 220 kV rating (1.29 kA) [open: the ties' ratings from REE/RTE, a step-7 data
check]; the Cartagena 220/400 kV transformer 61 → 0, Ascó's 220 kV line LTGES0441 133 → 7, LTGES1029/1201 79 → 12.
Diagnostic only: gas turned down in phase II 270 → 202 GWh (REE 27), so the grid explains a quarter of B's gas
excess; the rest is B's prices (step 4).

**Step 4 (2 Nov): phase II from REE's own buy-back offers, replaces B.** P.O. 3.2 §6.2.2: phase II takes the offers to
reduce the schedule in decreasing price; I90DIA17 holds every such offer (step 2). `build_phase2_offers.py` writes a
curve per model unit and hour (its REE units' blocks, crosswalk; 115 model units in December) and per fuel:technology
and hour (all REE units of that technology pooled, `data/ree_unit_technology.csv`, 5 equal-energy segments), as
(share of the unit's own schedule, price), highest buy-back price first. Agreed 2 Nov: 2024 runs use each day's own
offers (input, not a fit to REE's results); 2035 will use an offer rule. `redispatch_objective.jl`
(`rd_add_down_cost!`, `rd_down_cost_eur`) prices turned-down energy on that curve in phase I's DC day problem and its
AC check; real time keeps `[redispatch.bids]` (REE's real-time offers, I90DIA32, not used yet). Stated rules: the
refund is capped at p_DA (phase II only restores the balance, REE never redispatches for profit); units with no
curve keep the bids; pumped storage stays out (decision of 30 Oct); REE units without a technology (12.6 % of
Jan–Jun phase II down) are not pooled. What the December curves say (energy-weighted buy-back price): solar thermal
69, pumping 54, biomass 29, CHP 25, hydro 15, PV 8, wind 3.4, CCGT 1.5, nuclear −0.7 €/MWh; 95 % of CCGT's offered
energy is at 0 €/MWh, so turning CCGT down costs the full p_DA and comes last (B ranked it first). Switch:
`make_config.jl --offers redispatch_realism/data/phase2_offers_dec.csv` (`[redispatch.bids].offers_file`).
`test_phase2_offers.jl`: 13 tests pass (curves, fallbacks, cost by hand, REE's order in an LP). First run: December
against the baseline the step-7 sweeps leave (ly8 if they correct nothing).

**s4_dec and ly9a_dec results (2–29 Dec 2024, Solstorm, 2 Nov), each one change against ly8.** Both solved all 672
hours; the markets' fallback only on 11 Dec (21 gates, as ly8).
*ly9a (sweep a: Sagunto, Arrubal at 400 kV): passes, small effect.* Prices identical to ly8 (≤ 0.1 €/MWh), load shed
31 → 21 MWh, phase I up 906 → 905 GWh, binding 2,550 → 2,541 branch-hours. Kept (sourced correction).
*s4 (step 4, phase II from REE's buy-back offers): the down mix moves to REE's, the cost moves away.* Turned down,
GWh (model phase I + II against REE's all down, I90DIA03 2–29 Dec): gas 202 → 59 (REE 27), reservoir + run-of-river
hydro 415 → 114 (REE 132), wind + solar 213 → 431 (REE 379), nuclear 0 → 14 (REE 12.5), CHP + biomass 8 → 186 (REE
74, now too high), pumped storage 0 → 24 (REE 103; kept out of the offers, it is turned down at its old value once
other technologies cost more); total 838 → 827 (REE 783). Phase I up 906 → 889 GWh, starts 529 → 474, binding
unchanged. Phase I + II cost 102.5 → 131.8 M€ (REE 77.0): 133 → 171 % of REE, the rise is on the down side (up volume
barely moved): most offered energy is at 0 €/MWh, so a model reduction refunds less than B's fitted values assumed;
REE's phase II received 83 €/MWh on average (52.7 M€ / 632 GWh) [open: why the model's reductions refund less than
REE's]. Intraday prices up: ID2 +2.6 (105.7 against real ≈ 110), ID3 +3.0, CID +6.1, BAL +9.2 €/MWh; day-ahead
unchanged. One phase I AC-check hour (23 Dec h12) kept its DC result.

**REE's real-time reserve need (4 Nov, e·sios 1880/1881; for E2).** `fetch_esios_forecasts.py --only
1880,1881,626,630,631,632 --tag reserve`. 1880 "Necesidades de reserva adicional identificadas en Tiempo Real" (15 min,
published only when there is a need: 3,610 hours on 352 days, median 787 MW) is the trigger of REE's "insufficient
upward reserve" starts (I90 RSI, 4,894 GWh, 98 % CCGT): 4,773 GWh (98 %) of RSI falls in hours with a need; hourly
correlation 0.70, hour-of-day shape 0.99; monthly only 0.32 (Jan–Feb needs ≈ 1.2 GW, other months ≈ 0.3 GW, RSI flat).
1881 "Reserva adicional programada en Tiempo Real" (hourly) is what REE scheduled: correlation with RSI 0.98 hourly.
626 (P.O. 3.9 day-ahead additional reserve) has no 2024 data. Use (agreed 4 Nov): 2024 data only to estimate and test
rules that also work for 2035; 1880 is E2's validation target, not a model input.

**E2 analysis, first test (4 Nov, `e2_analysis.py`): P.O. 1.5 §4.4 with the day-ahead programme.** Requirement =
mFRR (1788, mean 1,570 MW) + aFRR assigned (632, 922) + §4.4 deficits of OMIE's day-ahead programme against REE's
forecasts (demand, wind, PV; H+3 or D+1); headroom = running CCGT + coal in the I90 day-ahead programme (mean 2,908 MW).
Against REE's need (1880): the shortfall rule catches 96 % of the need hours but also fires in 4,000 hours without one
(precision 0.46), at 5.1× the volume; hourly correlation 0.42–0.44, daily 0.21–0.24 (pass marks: ≥ 70 % of hours ✓,
corr ≥ 0.5 ✗, volume 0.5–2× ✗). Demand is the most telling part (corr 0.34–0.36), wind weak (0.16), solar none.
Likely cause: the day-ahead programme, while REE checks the programme after the intraday markets (PHF), where most
forecast gaps are already traded away; same for headroom. Next: the programme after intraday (e·sios P48/PHF by
technology), before any rule goes into the model.

**Offer rule, out-of-year test and final estimate (5 Nov).** 2023's offer books (fetch_i90_offers.py, 365 days) and
OMIE day-ahead prices (fetch_omie_prices.py, 355 of 365 days; OMIE has no file for 10) give 2023's curves. Estimated on
2023, tested on 2024 (fixed before, `a9b3a28`): ratio form again (2023 error 10.1 vs 32.8 €/MWh); 2024 error 11.6 €/MWh
on a real mean of 70.6 (16 %, as Jan–Jun → Jul–Dec 2024: 17 %); the rule 11 % too expensive on average; technology
order 0.81. Wind, CHP, coal, nuclear close; hydro, run-of-river, mini hydro, biomass too expensive as before; solar
thermal changed its offers between the years (2024 cheap tail, 2023 none: rule 80 vs real 16 €/MWh). The method holds
across years, so the **final rule is the same method on 2023 + 2024** (707 days; `--fit 2023+2024`; 2024 fit 10.9
€/MWh, order 0.91): `data/phase2_offer_rule.csv`.

**Phase II offer rule for 2035 (5 Nov, `build_offer_rule.py` → `data/phase2_offer_rule.csv`; `make_config --offer-rule`).**
Per fuel:technology, the buy-back price at 1, 2, 5, 10, 20, 50 and 100 % of a unit's volume as a ratio of the hour's
day-ahead price, medians of 2024's offers (Jan–Jun, p_DA ≥ 10 €/MWh); form chosen on Jan–Jun (ratio: error 6.4 €/MWh,
fixed discount 24.9). Test Jul–Dec: mean error in the system cost of turning a MWh down 13.9 €/MWh (real mean 82.8);
technology order kept (rank correlation 0.87); the cheap tail where REE works is kept for wind, CHP and solar thermal
(1–5 %: rule 3–25, real 2–19 €/MWh); too expensive for reservoir hydro, run-of-river, gas turbines and biomass (their
Jan–Jun median offer is 0 €/MWh), so a run on the rule turns down less hydro than one on REE's offers. Used where a unit
and hour have no curve from offers_file; pumped storage stays out. `test_offer_rule.jl`: 10 tests.
**N-1 in the chain (5 Nov):** no code change needed (one circuit per outage, halving the a/b duplicates; seasonal ratings;
soft limits): `--n1 on`. Test weeks 8–14 Apr and 2–8 Dec 2024, with and without, on Solstorm.

**Spring diagnosis (5 Nov, `diagnostics/spring_*.py`): the phase I gap is nuclear, and it starts in the market.**
Without nuclear the model's phase I is 105 % of REE's (11.08 vs 10.57 TWh), close in every month including spring
(Mar 1,030 vs 877, Apr 999 vs 880, May 1,053 vs 1,054 GWh). REE raised 3.0 TWh of nuclear in phase I, 2.5 of it at
Ascó 1–2 (Mar–Jun, 91 of 92 spring days, mostly cause SCA, 1.3–1.7 GW in the solar hours, at ~50 €/MWh); the model
raises none. Why: in spring Ascó's day-ahead programme collapsed (April mean 284 MW for both units, ~120–170 MW at
midday) and REE put it back to ~1.5 GW. The model's day-ahead keeps Ascó at ~1.0–1.25 GW, because nuclear
availability is one daily factor for all seven units ([da.nuclear_availability_by_date]): the market cuts every
plant evenly (555–595 MW each), so Catalonia's grid never sees Ascó low. Also: nuclear is down-only in our redispatch
and phase I has no N-1 (RD6b off), so even a low Ascó would not be raised. Smaller: coal 1.5 vs 2.0 TWh (REE's coal
phase I is all cause RTD, distribution-grid requests, which the model has no data for); CCGT 9.1 vs 8.5 TWh. Per-unit
nuclear outages are missing too (Ascó Nov–Dec: REE 0.4–0.6 GW, model 1.4–1.6 GW).

**Minimum load in the AC stages (5 Nov, `[redispatch.startups].enforce_min_load`, on in make_config).** In real time
an off CCGT/coal candidate could produce without a start (y24act, every 6th week: 297 unit-hours, 18.6 GWh, median
17 % of capacity). Now it gives 0 MW unless started (su_commit!: minimum load, start cost). Test 25 Mar 2024 (the
year run's worst day), same start with and without: off CCGT output without a start 30 unit-hours / 1.7 GWh → 0;
24/24 hours solved, no load shed; real-time up 7.3 → 7.4 GWh (other units take over, so the real-time volume does
not fall); AC solve 11.4 → 13.7 s per hour. Flooring *running* units at their minimum load as well
(`min_load_floor_running`, off) made AC hours ~4× slower (1–2 Jan: 27 vs 7 s) for 20 of ~139,000 unit-hours below it,
so it stays off. `test_min_load_rt.jl`: 12 tests.

**Phase 1 vs phase 2 down: REE's split and prices (5 Nov, I90DIA03 codes; P.O. 3.2 Annex I §1.1.1 c).** REE's 2024
down side: phase 1 (UPL*, security) 1.72 TWh, priced at the day-ahead marginal price (an annulment of the sale; I90:
mean difference to the DA price 0.00 €/MWh, median ratio 1.000), causes SCA 741, SCB 640, RTD 269, PEV 67 GWh, mostly
wind 860, solar 420 and unmapped renewable aggregators 276 GWh; phase 2 (ECO*, rebalancing) 11.9 TWh at the buy-back
bids (median 0.96 × DA), largest pumped storage 2.3 TWh, wind 2.7, solar 1.8, hydro 1.4, CHP 1.2, nuclear 0.9.
The model decides up and down in one problem and prices every down MW as phase 2 (DA − buy-back bid; beyond the
offered energy, the full DA price). Model y24act down 9.5 TWh: wind 3.6 (REE 3.6 in both phases), solar 2.0 (2.2),
CHP 1.9 (1.3), hydro 1.0 (1.4), nuclear 0.7 (0.9), pumped storage 0.07 (REE 2.3: kept out of the model's phase II).

**Real-time pricing: F1 adopted, F2 tested and dropped, F3 stated (6 Nov).**
*F1, REE's benchmark.* e·sios 1723/1724, used as "REE real-time cost" until 6 Nov, are REE's **gross** real-time
payments: 1,295 M€ in 2024, more than REE paid for all the real-time energy (I90: 1,147 M€). P.O. 14.4 §19.10
(BOE-A-2024-6215, p. 138) defines the cost as payments minus the energy at a reference price (the day-ahead price in
2024), as the model does. `ree_rt_cost.py` builds it: I90 energy over the real day-ahead price (701 M€) + start-ups
estimated as 1723 − I90 gross (148 M€) = **849 M€** for 2024. Checks: with REE's phase I/II (e·sios) 2.07 b€ against
2,057 M€ reported by REE for 2024; for 2023 the I90 energy part (690 M€) + the same ~148 M€ ≈ CNMC's 837 M€ (supervision
report 28 Jan 2025, p. 59). `compare_ree.py`, `stage_costs.py` and `settle.py --i90 --da` use it; the gross figure is
printed alongside. The start-up estimate is negative in 587 of 8,784 hours (REE spreads start-ups over the day): use sums.
*Settlement rule.* `settle.py` priced up at c·(1 + m); the model's objective uses max(c, p_DA)·(1 + m) (a unit bids at
least the day-ahead price, REE never redispatches for profit). Settlement now follows the objective; `check.py logic`
updated (h1: −2500 → −1250, the cheap unit's up costs 0 over p_DA, not −50).
*F2, a real-time CCGT mark-up* (`fit_rt_upmarkup.py`, method committed before running in `69c3cac`): REE paid CCGTs
213 €/MWh in real time vs 156 in phase I. Fit Jan–Jun on REE's real-time I90 prices against the model's
max(c, p_DA) (y24act): m_rt = 1.387; test Jul–Dec, error in the paid price 22.0 vs 76.8 €/MWh with 0.451 → passed its
own test. But settled on the test weeks against F1's benchmark, the real-time cost per MWh went from 0.74/0.95/0.88×
REE (Jan/Apr/Dec, phase I mark-up) to 1.40/1.28/1.45×: the reported cost is paid − p_DA, and the model's day-ahead
price is too low in winter, so a mark-up that gets the paid level right overshoots the cost. **Not adopted**; the switch
(`--rt-markup`, `[redispatch.bids].rt_by_type`, used in real time only) stays off. `test_rd10.jl`: 23 tests (it did not
load since step 4: `using Printf` added; the gas-turbine expectation updated to the 26 Oct fuel-mean rule).
*F3, start-ups.* Real-time weeks: REE 164–230 RSI episodes a week (3.3–3.9 h) at ≈ 16.5 k€ each (2024: 8,985, 148 M€);
the model 41–67 starts held longer at 98–122 k€ each; totals 1.1/3.0/1.5× REE's. Changing it needs REE's start offers
(I90DIA17/18, step 5, dropped 5 Nov): stated limitation.
With F1, the test weeks' total redispatch cost is 94 / 87 / 103 % of REE's (Jan/Apr/Dec) and real time 49 / 33 / 82 %.

**E2 in the model: real-time reserve, best-effort rule (5 Nov; decided 5 Nov, vault real-time-reserve-trigger).**
`[redispatch.reserve].rule = "e2"` (`make_config.jl --rt-reserve-e2`; default `"afrr"` = RD7/E1 unchanged).
Requirement per hour = mFRR need (e·sios 1788) + aFRR band (632) + P.O. 1.5 §4.4 gaps, from
`build_rt_reserve_requirement.py` → `data/rt_reserve_requirement_2024.csv` (8,781 of 8,784 hours; mean 1,570 + 922 +
1,191 = 3,683 MW; the file reproduces `e2_rule.shortfall` to 1e-12 MW when REE's headroom is subtracted, and carries
REE's headroom, shortfall and need for comparison). Available reserve comes from the **model's own** real-time starting
schedule (balancing + phase I): running CCGT/coal capacity − output, pumped-storage turbine headroom, stoppable pumping;
peninsular units only. The shortfall's maximum over [t − 1, t + 1] (window from `data/e2_window_2024.json`) is taken
per day before the hours are solved, then covered by starting CCGT/coal at minimum load, cheapest per MW of headroom
(P.O. 3.2); the solve keeps that headroom. A unit the rule started in the previous hour is held at no new start cost
(`zone = "reserve_held"` in rd_startups.csv), since each real-time hour is solved on its own and P.O. 3.2 pays a start once.
Per-hour table: rd_reserve.csv. `test_rt_reserve_e2.jl`: 29 tests.
Smoke test, 2 Dec 2024, standalone from an old saved BAL (`results/`, not the year setup), before the held-start fix:
24/24 hours solved; the rule fired 06–20 h and 22–23 h (REE's published need: 07–12 h, 15–23 h). The model's available
reserve is lower than REE's (mean ~3.4 vs ~6.0 GW: fewer CCGTs in its schedule), so its shortfall is 15.2 GWh vs REE's
2.5 GWh and its window total 22.3 GWh vs REE's published need 11.9 GWh (1.9×); 43 rows, 6.2 GWh at minimum load,
5.4 M€ start cost, mostly the same units restarted each hour, which the held-start fix removes. The rerun with the
fix was stopped (machine low on memory); first measure in the setup = a Jan–Jun week, then December.

**E2's requirement from P.O. 1.5's own terms, for 2035 (9 Nov, `build_rt_reserve_formula.py`, method and marks
committed before running).** P.O. 1.5 (BOE-A-2024-11535): §4.3 mFRR up = largest loss by a single failure + 2 % of the
forecast demand; §4.2 aFRR up set by REE (≥ 500 MW, no formula); §4.4 REE's forecasts vs the programmes. In the model:
largest scheduled nuclear/CCGT/coal unit + 2 % of DA demand; REE's 2024 aFRR band by hour of day (Jan–Jun, 795–981 MW);
gaps 1.05 % of demand + 7.22 % of wind + 7.67 % of solar (Jan–Jun ratios). The physical largest unit matters: with I90
programme units (COF1, DUER bundle hydro plants) §4.3 is 16 % high; with nuclear/CCGT/coal it gives 1,576 vs 1,570 MW,
r 0.83 against e·sios 1788. Jul–Dec 2024 test against the published requirement: size 0.96× (REE's inputs) / 0.99×
(the model's own, y24rtact) — pass; hourly r 0.37 / 0.36 — **FAILS the 0.50 mark**. Per part: mFRR r 0.96, aFRR 0.55,
gaps 0.25 (the gaps' hour-to-hour spread, 837 MW, is REE's forecast noise; with the published gaps the rest gives
r 0.98). So the formula gets the size, not the timing of the forecast-error part; no 2035 input can know that timing.
In the model: `[redispatch.reserve] e2_requirement = "po15"` (`make_config.jl --rt-reserve-po15`, needs
`--rt-reserve-e2`): the chain fills each hour's base from its DA demand, wind and solar (`rd_reserve_po15_base!`),
`e2_req` adds the largest scheduled unit. `test_rt_reserve_po15.jl`: 6 tests, all 8,784 hours equal the formula.
Use in 2035 open (decision: with the timing limit stated, or no real-time reserve in 2035).

**Fix A: reserve only where it can be delivered, and real time replayed on a saved year (10 Nov).** y24rule (no
named units, zone rule) left 149 real-time hours unsolved (y24rtact 17), all with Besós 5 (G0790) started or held for
reserve: no longer a named unit, phase I ran it 261 h (was 4,747), so E2 picked it as the cheapest reserve per MW in
4,738 h, behind the single 393 MW line (LTGES1146) that is ES01113's only branch (Besós 3–5, 1,671 MW). Phase I and its
AC check solved every hour. Fix A (`[redispatch.reserve].e2_deliverable`, on with `--rt-reserve-e2` unless
`--rt-undeliverable`): `e2_bus_room` = ratings of a bus's in-service branches − (scheduled generation − load); a unit is
started only if its minimum load fits, and its headroom counts only as far as the bus can export it (P.O. 3.2's
remedy holds reserve the system can use). Test `test_rt_deliverable.jl` (3), E2 tests 29/29 unchanged.
*Replay* (`[redispatch.phase1].replay_saved`, `make_rt_replay_config.jl`, `solstorm_start_rt_replay.sh`): real time
only, from a saved in-chain week: anchor `bal_dispatch.csv` (`from_saved = "BAL"`, phase I's DC changes included), the
AC check's own changes from `rd_phase1_ac.csv`, units kept on and real-time limits from `rd_phase1.csv`, the AC check's
start rows kept in rd_startups.csv (`rd_phase1_replay!`). Weeks run in parallel (real time does not feed back).
Check on 4 Apr 2024 (y24rule, 6 unsolved hours): without fix A the replay reproduces the run (status 24/24 hours the
same, reserve starts 102 = 102, requirement identical, cost of the solved hours −0.5 %, files rounded to 0.1 MW); with
fix A 24/24 hours solved, Besós 5 skipped twice, cost of the same 18 hours +1.2 %.

**2035 in the year pipeline (9 Nov).** `SCENARIO=trinity|necp redispatch_realism/solstorm_start_year_pipeline.sh`:
`make_run_config.jl --scenario` (EMPIRE fleet, 52 study weeks on the 2024 calendar, weather year 2015, its own water
values `Data/*_sddp4_<label>.csv`), TO defaults to 2024-12-29 (since 3 Dec: 2024-12-30, week 53 of
`Data/sample_weeks_2015_year_53.csv` = 31 Dec 2015, so 365 days are exactly weather year 2015; ADD_TAG + UC_STATE_IN
add that day to a finished 52-week run); refuses GAS/MARKUP/HYDRO/PUMPING/PUMPLIMIT (2024 only;
the chain stops on the last two in scenario runs) and `--offers` / `--unit-req` (REE's 2024 data). The REE-hour inputs
and what replaces them: zone needs → `--zone-rule`; real-time reserve → `--rt-reserve-po15`; phase II's offers →
`--offer-rule data/phase2_offer_rule.csv`; named units (fix 2) → dropped (9 Nov).

**E2, out-of-year test on 2023 (4 Nov, rule frozen on 2024 in `a936dc2`, test script `35102c1`).** Window ±1 h around
the single-hour shortfall (CCGT + coal + pumped storage), window max. 2023: hourly corr **0.58** (passes; best of all
tests, and out of year), daily 0.55, 73 % of its alarms real, but **59 %** of REE's need hours and volume **0.36×**
→ FAIL on two marks. The volume mark does not carry across years: REE's need *size* has a level break between
February and March 2024 (MW when a need is published: 2023 1.5–3.4 GW, Jan–Feb 2024 2.7–2.8 GW, Mar–Dec 2024
0.66–0.9 GW) while the number of need hours stays alike (2023: 3,090; 2024: 3,609). The P.O. changes of BOE-A-2024-6215
(27 Mar 2024) fall at that time; not checked. Reading: the rule reproduces *when* REE needs more reserve, also in a
year it never saw; *how much* REE publishes changed in 2024 and is not reproducible from these inputs.

**E2 step B, window rule (4 Nov, `e2_step_b_window.py`, fixed before running in `46812b6`).** need_t = largest
single-hour shortfall in [t − (H − 1), t + L]; L = median declared hot start time of CCGTs for real time (I90DIA29,
37 units, 226 min → 4 h), H = median run of REE's RSI-started units (9,004 blocks, 3 h). July–December: **86 %** of
REE's need hours (passes) but hourly corr 0.39 and volume **2.9×** (fail); daily corr 0.45 (best so far). The
sourced window is too wide: REE's periods start about 1 h before the shortfall (step A), not 4 h. Narrowing it to
what step A showed would be fitted on 2024, so it can only be tested on another year (2023 or 2025).

**E2 step A, multi-hour diagnostic (4 Nov, `e2_diag_multihour.py`, nothing fitted).** The best single-hour rule
(CCGT + coal + pumped storage) finds **92 % of REE's need episodes** (539 of 589 blocks, holding 95 % of the need
hours); what it misses is the length: REE's need blocks last median 5–6 h (84 % ≥ 4 h), the rule's shortfalls 2–3 h.
REE's blocks start about an hour earlier (most at 06 and 17–19 h; the rule's at 07 and 19–20 h) and run on after the
shortfall (shortfall hours sit in the first third of REE's blocks 30 %, the middle 48–50 %, the last third 20–22 %).
Lead/lag correlation peaks at 0 (0.45 full year, 0.55 Jul–Dec), ±1 h 0.35–0.45. Of the rule's 546 hours outside
REE's blocks, about 165 lie ≤ 3 h before one and 286 ≤ 3 h after. Reading: REE decides per episode, not per hour;
step B (look-ahead by the declared CCGT lead time, hold by the minimum up time) is worth testing.

**E2, additional test chosen after the others (4 Nov, `e2_test_ccgt_pumped.py`, fixed before running in `9d4d694`):
CCGT + coal + pumped storage (turbine headroom and stoppable pumping, mean 1,314 MW), no reservoir hydro.** Best so far.
January–June: corr 0.44 with the aFRR band. July–December: hourly corr **0.55**, daily 0.39, volume **0.89×**, 78 % of
its alarms real, but only **44 %** of REE's need hours → FAIL on the 70 % mark (passes the other two). Chosen after
seeing five earlier variants, so weaker evidence than the pre-registered tests; a candidate to test on another year
(2023 or 2025 data), not a rule to build on now.

**E2, hydro share estimated out of sample (4 Nov, `e2_estimate_h.py`, fixed before running in `d840223`).** need =
max(0, mFRR + aFRR + §4.4 gaps − thermal headroom − h × hydro headroom). January–June: the correlation is flat at
0.34–0.35 for h = 0.2–0.55 (weakly identified); chosen h = 0.40 with the aFRR band. July–December: hourly corr 0.40,
28 % of REE's need hours, volume 0.56× → FAIL (h = 0 gives 0.42 / 54 % / 2.0×). No share of hydro lifts the hourly
match above about 0.4: REE's trigger depends on information outside these public series. Real-time reserve stays a
documented gap; the remedy (P.O. 3.2) is known, the trigger is not.

**Sources on insufficient upward reserve (4 Nov, after the E2 tests).** P.O. 3.2 (BOE-A-2024-6215, §6.1.3 c and the
real-time section) prescribes REE's *remedy*: first, minimum-programme limits at technical minimum on every thermal
unit already scheduled; if that is not enough, start further thermal units, ranked by the cost of running at technical
minimum in the short periods divided by (maximum available power × number of periods), cheapest first, within the
lead time declared in their offer; each unit's contribution is its maximum available power; own redispatch code (RSI).
The *trigger* (when reserve is insufficient) is not specified: "se identifique". REE's biennial report on balancing
(Sept 2024): mFRR sized on demand and RES forecast errors and the largest thermal outage; aFRR 1,200 MW at the solar
ramps, 800 MW otherwise. CNMC supervision report (13 Apr 2023): real-time constraint cost +259 % on 2020, mainly
insufficient upward reserve, which the additional-reserve market (P.O. 3.9, ended Nov 2019) used to cover (hence no
e·sios 626 data in 2024). An older CNMC supervision report lists hydro, pumped storage and CCGT as the reserve
providers. No source found on how much hydro REE counts in the trigger.

**E2 analysis, third and last test (4 Nov, `e2_analysis_hydro.py`, variants committed before the data in `a986abc`):
headroom from the per-unit after-intraday programme (I90DIA36, 366 days).** No variant passes. Thermal only (T, mean
3,752 MW): volume right (0.9–1.8×) but 43–59 % of REE's need hours, hourly corr 0.32–0.34. With running hydro (T+H,
7,591 MW) or pumped storage too (T+H+P, 8,906 MW): the rule almost never fires (1–8 % of need hours, though 86–98 %
of its alarms are real). REE's need lies between counting no hydro and counting all of it, and choosing a share
would be fitting. **Outcome as agreed before the test: real-time reserve stays a documented gap.** Evidence: REE
publishes the need (1880), it triggers 98 % of the RSI starts (98 % CCGT), and P.O. 1.5's §4.4 recipe explains part of
it (daily corr up to 0.42) but not REE's exact rule.

**E2 analysis, second test (4 Nov, `e2_analysis_phfc.py`): §4.4 with the programme after intraday (e·sios PHFC).**
The forecast gaps halve (supplementary 1,163 vs 2,604 MW with the day-ahead programme) and the daily correlation
rises to 0.36–0.42, but no variant passes the marks: best (D+1 forecasts, headroom of the day-ahead's running CCGT/coal
at their PHFC output, without the aFRR band) hourly 0.44, daily 0.42, 89 % of the need hours, precision 0.56, volume 2.8×.
Demand (0.30–0.38) and wind (0.22–0.24) gaps carry the signal, solar none. REE's correction series 1439–1441 are empty
in 2024. The rule fires in about twice as many hours as REE identifies a need: REE's check is more selective than
forecast gaps against thermal headroom.

**y24act / y24part (4 Nov): the 2024 year with the main settings, in-chain phase I (`9bf3094`).** GAS, MARKUP,
HYDRO aligned_rc_observed, RES offered, PUMPING removed, PUMPLIMIT, IDSTARTS, HYDROTOPUP, BALANCING qualified;
Active and Partial (PARTICIPATION measured_all); the combined December redispatch setup with the year's offer
file; weeks in order with `solstorm_start_year_pipeline.sh` (2 nodes per run, 18:20 → 08:51, 14.5 h for Active). Both: 366 days, 8,784 hours,
no fallback, no load shed, phase I solved every hour, real time unsolved 2 (Active) / 4 (Partial) hours. Active
vs REE (`compare_ree.py`): phase I up 11.08 TWh vs 13.59 (82 %), phase I+II 1,391 M€ vs REE's net 1,224 M€ (114 %),
123 vs 132 €/MWh up; 2–29 Dec 829 vs 769 GWh (108 %). By month: Jan 120 %, Feb 104 %, Mar 66 %, Apr 50 %,
May 60 %, Jun 81 %, Jul–Sep 86–91 %, Oct–Dec 96–111 %: the model's phase I stays near 1 TWh a month, REE's peaks
in spring (2.0 TWh in April). Daily correlation with REE 0.53. Real time 352 GWh vs REE's 5,424 (4,895 of it
upward reserve, not modelled). Partial's phase I is within 0.2 % of Active's (phase I acts on the day-ahead,
which the trading mode does not change; only the carry-over differs). Passive: weeks 46–53 rerunning (a stray
FAILED marker from a second lane stopped week 46).
Fixes found by the first year start (`9bf3094`): with IDSTARTS, ID2/ID3 enforce min up/down times and the
carry-over on phase I's on-hours, and pumped storage keeps its reservoir rule; phase I now applies both.

**cmbm_dec (3 Nov): merging main changes nothing with its options off.** cmb_dec's setup on the merged code
(`c1057bb`, hydro top-up off): all 3,024 hour-stage prices identical to cmb_dec (largest difference 0.00 €/MWh); phase I
volume, cost, turned-down mix by technology, binding hours and the one unsolved real-time hour (23 Dec h08) the
same. The main-2024 options (pumping, option B, intraday starts, top-up) are tested next, with the pipelined
sequential runner (`solstorm_start_year_pipeline.sh`).

**cmb_dec results (combined: ly8 + sweep a + step 4 finer curves + border ties, 3 Nov): passes; this is the setup to
freeze for the year.** Run from the ly9b copy with `--sweep-a --offers redispatch_realism/data/phase2_offers_dec_tail.csv`
(all three checked in the outputs). 671 of 672 hours solved: 23 Dec h08 real time stopped at Ipopt's iteration limit
(numerical, not infeasible; load shed 0.8 MWh); no market fallback needed, and 11 Dec CID at 193 €/MWh without
scarcity hours (ly8 fallback, ly9b 1,000 €/MWh; real 110). The effects add up roughly as tested: phase I up 906 (ly8)
→ 848 GWh (110 % of REE's 769, the closest so far); phase I+II cost 122.3 M€ (159 % of REE's 77.0); binding 2,459
branch-hours. Turned down, GWh (REE all down): gas 54 (27), reservoir + run-of-river 79 (132), wind + solar 375 (379),
CHP + biomass 168 (74), nuclear 19 (12.5), pumped storage 79 (103); summed gap 209 GWh (s4b 228, ly8 806). Prices
against ly8: day-ahead unchanged, ID2 +2.3 (105.4, real ≈ 110), ID3 +2.0, CID +7.4, BAL +9.2 €/MWh.

**s4b_dec results (step 4 with the finer curves, 3 Nov): step 4 replaces B; three gaps stated.** All 672 hours solved,
fallback on 11 Dec only (as ly8). Wind's mean refund 18 → 46 €/MWh (REE 82); all reductions 50 → 55 (REE 87); down
cost 39.3 → 34.3 M€; phase I+II cost 131.8 → 127.7 M€ (166 % of REE's 77.0; ly8 133 %). Turned down, GWh (REE all
down): gas 56 (27), reservoir + run-of-river 86 (132), wind + solar 403 (379), CHP + biomass 169 (74), nuclear 20
(12.5), pumped storage 77 (103). Sum of gaps to REE over these six: B (ly8) 806 GWh, s4b 228. Intraday prices against
ly8: ID2 +1.8 (104.9, real ≈ 110), ID3 +3.2, CID +6.7, BAL +9.6 €/MWh; day-ahead unchanged. The finer curves explain
only part of the gaps. Stated limitations (scope freeze, no further iteration): CHP turned down 2.3× REE's volume;
phase I+II cost 166 % of REE; pumped storage (77 GWh, kept out of the offers) and CCGT (56 GWh, 50 % own offers at
~0 €/MWh) are turned down at almost no refund (14 of 34 M€ down cost), which points to location or limits, not price.

**ly9b_dec results (sweep b: the border ties, 2–29 Dec, 2 Nov).** ly8 + Lagoaça relabelled PT, Aldeadávila–Pocinho
220 kV ×2, Vic–Baixas continued to a French bus (data/sweep_b/, run from a copy of the repo). All 672 hours solved;
the markets' fallback no longer needed (ly8: 21 gates on 11 Dec → 0); load shed 31 → 0 MWh. Day-ahead identical; ID2,
ID3, BAL within 0.5 €/MWh; CID within 0.2 €/MWh on 27 of 28 days, but **11 Dec CID at 1,000 €/MWh for hours 06–13**
(reservoir hydro setting; real CID that day 110): with the ties, 11 Dec clears with phase I's limits instead of
falling back, at a scarcity price. Both runs get 11 Dec wrong for the same pre-existing reason, phase I's limits that
day (choice 2 on the plan page) [stated limitation; December CID reported with and without 11 Dec]. At the borders
the new ties carry flow: Baixas 488 MW on average (INELFE 788 → 458, Hernani 966 → 872), Lagoaça 324 MW (Lindoso 532
→ 340). Saucelle–Pocinho binding 142 → 39 h; the Basque and Aragon ties barely change (Arkale–Argia 432 → 405 h,
Biescas feeder 401 → 404), so the missing Vic–Baixas was not the cause of their binding. New binding: Vic–ES00737
(34 h) and LTGES0779 (400 kV near Vic, 70 h). Phase I up 906 → 878 GWh, phase I+II cost 102.5 → 99.5 M€.

**Step 2 check and step 4 diagnosis (2 Nov).** Step 2 passes: offers for all 366 days; per day REE accepted at most
6.5 % of the buy-back energy offered (median 1.8 %) and of the sell energy (median 2.1 %), never more than offered;
99.4 % of REE's 11.9 TWh of 2024 phase II down was on units with a buy-back offer that day, the rest exactly the two
no-offer codes of P.O. 14.4 §18.13 (ECOBSO 28.5, ECOBCBSO 47.2 GWh). Step 4's two gaps had one cause, my compression of
the pooled curves into five equal-energy segments: REE works at the top of each curve (1.8 % of offered energy), where
wind, CHP and hydro all offer ~106–107 €/MWh, but the first fifth averaged the top 20 %, 47 €/MWh for wind (90 % of
its offers at 0) against 102 for CHP. So CHP looked cheaper to turn down than wind (CHP 186 vs REE 74 GWh), and the
model's reductions refunded 50 €/MWh on average against the 87 REE received (wind 279 GWh at 19 vs REE 165 GWh at 82),
half of the 38.8 M€ down cost. Fix (`build_phase2_offers.py` EDGES): segment edges at 1, 2, 5, 10, 20, 50, 100 % of
offered energy, set by the measured 1.8 % / 6.5 %, not by results; ranking rule and prices unchanged.
`data/phase2_offers_dec_tail.csv` (169k segments; s4 used `phase2_offers_dec.csv`); 13 tests pass. Test: s4b_dec.

**Step 7 (c), 2 Nov: buses with more generation than branch capacity (`sweep_bus_capacity.py`, result-blind).** 6 of
278 buses with ≥ 100 MW; each checked the same way against OpenStreetMap, which lines END at the substation
(`data/sweep_c_osm_check.csv`): Ceclavín, Saetillas, El Monte and Málaga CC have one 220 kV circuit in OSM as in the
model (flagged only by the generic rating, a uniform limitation); Puerto de Barcelona (Feixa Llarga) may have up to
4 circuits at 220 kV in OSM against the model's 2, not conclusive (short segments) [open]; Besós has no line mapped in
OSM (underground), so no source either way: kept and stated. No correction from (c).

**Step 7 (a), 2 Nov: every conventional position in REE's access list (`sweep_unit_connections.py`,
`data/sweep_a_verdicts.csv`).** REE's 162 existing conventional positions (EvCo_Exist, 33.8 GW), whatever their fuel or
size, starting from REE's side. 43 match by name and size at REE's voltage; 33 more identified by REE's unit codes in
the position codes or by plant name, all at REE's voltage; **2 plants at the wrong voltage, both with a 400 kV bus at
their own site on the 400 kV grid: Sagunto CC 1–3 (MORVEDRE 400, REE units SAGU1–3, 1,233 MW) and Arrubal 1–2 (SANTA
ENGRACIA 400, ARRU1–2, 785 MW), modelled at 220 kV** — missed on 31 Oct because REE names the substation, not the
plant. Correction in `data/unit_bus_override_sweep.csv` (the 19 + these 5 units), **opt-in** with `make_config.jl
--sweep-a`, so default runs (s4_dec) are unchanged. 28 small positions (< 100 MW, mostly hydro) not identified, but REE
and every candidate model unit in the region are at 220 kV, so no conflict is possible; 2 Zierbena rows (484, 483 MW)
open. Balearic (29 positions): the model has only Mallorca's 220 kV grid, Ibiza and Menorca plants sit on Mallorca
buses, no 132/66 kV bus exists: stated, not corrected. Canary Islands (23): outside the model. Renewable positions
(EvRE_Exist, mostly totals per substation) not checked: they need substation coordinates [open, stated].

**REE's offer books (step 2, 2 Nov): `fetch_i90_offers.py`.** I90 holds every offer for technical constraints, not
only the accepted ones (I90DIA00 index): simple offers per unit, block and hour (I90DIA17; Venta = up, Compra =
buy-back, energy signed as published, Precedencia Mercado/Prorrata), the same updated for real time (I90DIA32,
quarter-hours: MWh = ΣMW/4 per hour, price MW-weighted), complex offers with cold/hot start-up prices (I90DIA18
day-ahead, I90DIA33 real time) and declared start-up times (I90DIA29). Check on 14 Mar 2024: I90DIA17 per block equals
REE's "Total MWh" exactly (3,963 blocks); in I90DIA32, 31 of 2,038 blocks have a "Total MWh" 1–4.5 % above ΣMW/4
(several exactly 25/24), so the quarter-hour values are kept, not REE's total. Jan–Jun 2024 downloaded to
`esios_download/i90_offers`.

**Technology of every REE unit (step 3, 2 Nov): `build_ree_unit_technology.py` → `data/ree_unit_technology.csv`.**
The crosswalk maps REE units to model units, so wind, solar and portfolio units without one model unit were missing
(64 % of REE's Jan–Jun phase II down covered). Sources, in order: REE's e·sios list of programming units ("Tipo de
producción", archive 82; e·sios serves only the current list, whatever date is asked), then OMIE's list of 25 Jun
2024 (Internet Archive snapshot of LISTA_UNIDADES.PDF, parsed with `omie_conversion/parse_unit_list.py`,
`data/omie_units_20240625.csv`); a unit in neither stays "unidentified", not guessed from its name. Result: 87.4 % of
REE's Jan–Jun phase II down (7.4 TWh) and 88.6 % of Jul–Dec have a technology; phase I 98.7 %. The 936 GWh left are 43
units deregistered since 2024 that never bid in OMIE (none in OMIE's June 2024 list; largest RWESZN, TSGNR, TSGNR2,
EESQUI) [open: a 2024 copy of REE's list]. REE's Jan–Jun phase II down by group: wind 21 %, pumped storage pumping 15 %
and turbines 6 %, nuclear 12 %, reservoir hydro 9 %, solar PV 9 %, CHP 7 %, biomass and waste 3 %, solar thermal 4 %,
CCGT 0.7 %, unidentified 13 %. REE's current list also has ABO2G, Aboño 2 after its conversion to fuel gas (ABO2 was
anthracite in OMIE's June 2024 list).

### Step E design: REE's upward reserve need (P.O. 1.5, 22 Oct)

REE's real time that week was 96 % "too little upward reserve". P.O. 1.5 (BOE-A-2022-4969, in force
in 2024) sets the reserve REE must hold:

- secondary (§4.2): per quarter-hour, at least 500 MW up / 400 MW down; RD7 uses REE's assigned band
  from I90 (mean 922 MW);
- tertiary (§4.3): upward = the largest loss of production from a single failure + 2 % of the
  forecast demand; deliverable within 15 min and held 30 min; secondary + tertiary must cover 99 % of
  historical imbalances;
- supplementary (§4.4): the deficit between REE's own forecasts of demand, wind and solar and the
  market schedules (PDVP, PHF), plus the risk of thermal units starting late (≥ 5 % probability).

RD7 checks only the secondary band, which running units always cover, so it never binds and real
time never starts combined cycles. Step E: requirement = secondary + tertiary + supplementary, the
last from e·sios forecasts (demand, wind, solar) against the model's schedules; providers limited to
what P.O. 1.5 allows (15-minute delivery, 30-minute hold, so storage only within its energy).

### Model data to check with the group (22 Oct)

- `Data/transformers_reactance.csv`: 67 of the 129 220/400 kV transformers are built from 100 MVA
  units (total 71.5 GVA, median bank 300 MVA); real 400/220 kV units are typically several hundred MVA.
  The columns (`n_recommended`, `per_unit_MVA`) suggest a sizing heuristic; no provenance in the repo.
  TR_30aa9055 (2 × 100 MVA, Asturias near Aboño) is the one N-1 overload left. To compare with REE's
  published transformation capacity.
- Solver robustness (step D, from existing runs): VL4's weekly objective is slightly lower than VL1's
  (88.26 vs 88.47 M€), as more freedom should give, but higher in 91 of 168 hours: Ipopt lands in worse
  local optima. Two solutions of nearly equal cost differ by ~70 GWh of real-time volume (339 vs 410),
  so real-time volumes carry that uncertainty. A stronger least-energy-moved rule (REE's tie-break,
  P.O. 3.2 §6.1.3) would narrow it.

### What drives real time: voltage tests, 2–8 Dec 2024 (21 Oct, evening)

All from CH0's saved schedules (phase I after the markets, every realism switch on).

| Run | Change vs CH0 | Real-time up | RT cost | Storage up / wind+solar down | RT daily shape vs REE | Hours |
|---|---|---|---|---|---|---|
| CH0 | — (generator buses 0.975–1.05) | 577 GWh | 18.0 M€ | 320 / 334 GWh | −0.06 | 168 |
| VL1 | band per voltage level, generator buses (`voltage_limits_by_kv`, P.O. 1.4) | 339 | 10.6 | 201 / 204 | −0.01 | 168 |
| VL2 | the same at every bus | 413 | 12.9 | 240 / 242 | 0.07 | 168 |
| VLX | limits 0.90–1.10 at every bus (diagnostic) | 29 | 3.2 | 5 / 3 | −0.56 | 168 |
| **VL3** | **VL1 + wind/solar power factor 0.98** | **81** | 4.0 | 38 / 12 | **0.51** | 167 |
| VL4 | VL1 + switchable reactors (`[reactors].switchable`) | 410 | 12.5 | 259 / 240 | 0.02 | 168 |
| REE | | 87 GWh | 28.1 M€ | 0 / 0.2 (I90DIA08) | | |

- **Voltage drives almost all of real time** (VLX). In CH0/VL1 the generator buses sit at the **lower**
  limit: a reactive-power shortage, which real time covered by running synchronous storage and hydro up
  and curtailing wind and solar.
- **The shortage came mostly from RD4.** RD4 set wind and solar to power factor 1.0 (no reactive power);
  REE's 2024 voltage report says generators followed fixed voltage or power-factor setpoints, and
  RD 413/2014 art. 7 e) i) requires renewables to hold an hourly power factor within its Annex III range,
  at most 0.98 capacitive to 0.98 inductive (to check against the consolidated BOE text). With 0.98
  (VL3) real time is 81 vs REE's 87 GWh and the storage swap is nearly gone. VL3 lets the optimiser
  choose the reactive power within the band, an upper bound: in 2024 it was a fixed setpoint.
- **Still off in VL3:** real time is cheap (4.0 vs 28.1 M€; REE's real time is mostly combined cycles
  started for too little upward reserve, at ~323 €/MWh), and its peak is at 23 h vs REE's 17 h.
- **Switchable reactors (VL4) made real time larger**, although they only add freedom. Not yet understood
  (Ipopt is a local solver; the device absorbs a chosen Mvar instead of b·V²). Off by default.

### RD6b N-1 by P.O. 1.1's rules, 2 Dec 2024 (21 Oct)

P.O. 1.1 (2016) §4.3.2: after a single outage a line must stay within its **seasonal** thermal limit
(+15 % for under 20 min, kept as `n1_emergency_factor`), a transformer within its rating (+10 % in
winter). RDL 17/2022 Annex I sets the seasons (winter Nov–Mar, spring Apr–May, summer Jun–Aug, autumn
Sep–Oct) but leaves the values to the owners. Two changes, both in `redispatch_phase1.jl`:

- `n1_seasonal_ratings` (off by default): post-outage line limits × `n1_line_season_factor`
  (winter 1.18, spring/autumn 1.09, summer 1.0: the model's generic conductor ratings taken as summer
  values, scaled by √(Tc − Ta) with Tc 85 °C and design ambients 15/25/35 °C — an assumption);
  transformers × 1.10 in winter.
- `n1_outage = "element"` (default): an outage trips **one** circuit of a line or one transformer of a
  bank. The network merges parallel elements into one branch, so before, "losing" a 3 × 1,000 MVA
  220/400 kV bank dropped all three at once (an N-3). The elements left in the tripped branch are
  checked against (n − 1)/n of its limit. `test_rd6.jl` checks the formula against an exact
  recomputation of the grid without the tripped circuit (13/13 pass).
- `rd_n1_left.csv` lists the post-outage overloads phase I cannot remove (monitored branch, outage,
  hours, MW over).

| 2 Dec 2024, phase I | N6b: whole branch, one rating | N6s: whole branch, seasonal | N6e: one element, seasonal | no N-1 (V1) | REE |
|---|---|---|---|---|---|
| phase I up | 37.5 GWh | 30.8 GWh | **11.5 GWh** | 11.5 GWh | 20.1 GWh |
| phase I cost | 3.60 M€ | 3.13 M€ | **1.78 M€** | 1.78 M€ | |
| overloads found, first round | 238 | 160 | 63 | | |
| overload left, mean / max | 1,438 / 1,560 MW | 1,180 / 1,300 MW | **188 / 310 MW** | | |

Before the fix, 1.0 of the 1.2 GW left came from two 3 × 1,000 MVA transformer banks tripped whole
(LTGES0441 841 MW over after TR_87714406; LTGES0460 150 MW after TR_4422f4c8). What is left is one
pair: transformer TR_30aa9055 (2 × 100 MVA, 220/400 kV, ES00173–ES00174) after losing 400 kV line
LTGES0920 — 100 MVA units are unusually small for 220/400 kV, so this looks like a data error
(`Data/transformers_reactance.csv`), not a redispatch need. With the fix N-1 is no longer too strict,
but on 2 Dec it adds no phase I volume (11.5 GWh with and without), while REE's N-1 share that day
was about a quarter of 20.1 GWh. Not modelled: REE's finer grid and real line ratings, generator and
busbar outages, double-circuit losses (criterion b). To judge on more days.
`make_config.jl --n1 on` now sets `n1_outage = "element"` and `n1_seasonal_ratings = true`.

### Gap 3: why phase I starts fewer units than REE (2–8 Dec 2024)

Not because the model's day-ahead runs too many gas/coal units in the voltage zones: it runs far fewer
(zone gas/coal units: 814 vs REE's 2,348 unit-hours in the day-ahead, 68.5 vs 501.6 GWh; REE's day-ahead
= I90DIA01 PDVP − I90DIA03 phase I/II). The RD5 zone requirement was met almost fully (1,099
unit-hours needed, 4 short), but it only covers hours in which REE raised a zone unit **for voltage**;
REE's phase I also starts units for N-1 (26 % of its phase I up that week), distribution (10 %) and
other causes (12 %), which the model does not have. One exception: in the Soto de Ribera zone the
December source run spreads the observed coal output pro rata over every coal unit (each ~32 % on 2–3 Dec),
so Soto de Ribera 3, Aboño 1 and La Pereda run in the model's day-ahead while REE ran Soto de Ribera 3
for 1 hour; the zone count is met by the wrong units and phase I starts 20 unit-hours there against
REE's 114. `main`'s coal unit commitment (§16, day-by-day chain) replaces that method: the full-year
realism runs should use a source run made with it.

### RD6 N-1 test N6b, 2 Dec 2024 (V1 settings + soft N-1)

Hard post-outage limits made phase I infeasible (238 overloads, worst 1,388 MW); with soft limits
(3,000 €/MWh) the lazy loop converges in three rounds (238 → 116 → 0 new overloads). Phase I then
moves **37.5 GWh** (11.5 without N-1; REE 20.1 GWh, of which N-1/SCA is roughly a quarter) with the
same 9 started units, and 1,250–1,560 MW of post-outage overload remains in every hour that no
redispatch can remove. N-1 with one fixed rating × nominal is too strict for this grid data; RDL
17/2022 sets seasonal (winter-higher) ratings. RD6 stays off by default; revisit with seasonal ratings.

### Voltage rule (changes a main default)

`[network].gen_bus_vmin/vmax` is now **0.975/1.05 pu** on this branch (main: 0.98/1.03): REE's
normal-operation range for the 400 kV grid, 390–420 kV (P.O. 1.4 §3.2, BOE-A-1998-20053), which
REE's 2024 voltage-control report confirms was still the admissible band in 2024 (P.O. 1.1, 1.3,
1.4). The N-1 voltage limits of the current P.O. 1.1 (2016, BOE-A-2016-3275) are the same as in
1998 (400 kV 380–435 kV after a single outage). Line/transformer loading limits now come from RDL
17/2022 Annex I (seasonal ratings). Copies of the texts in `litterature review/` (BOE1998_…,
BOE2016_…, BOE2022_…, REE2024_…), described in its INDEX.md. This is the one change on the
branch that alters runs with every redispatch-realism switch off (AC voltages and flows), so the
group should agree before merging.

### Voltage-band test V1, 2 Dec 2024 — the volume gap was the generator voltage band

V1 = CAL with `[network].gen_bus_vmin/vmax = 0.95/1.05` pu (main's default 0.98/1.03, much
tighter than REE's operating range at 400 kV).

| | CAL (0.98–1.03) | V1 (0.95–1.05) | REE |
|---|---|---|---|
| solved hours | 21/24 | **24/24** | |
| up: real time + phase I, GWh | 85.5 + 11.5 | **19.8 + 11.5** | 39.3 |
| real-time up by type, GWh | hydro 37, pumped 33, gas 13 | **gas 13.0, hydro 4.4, pumped 1.5** | gas/coal |
| real-time starts: zone / RD9 loop | 8 / 35 | 8 / **0** | |
| extra cost, M€ | 8.5 + 1.8 | **2.35 + 1.78 = 4.1** | 8.30 |

With the tight band and no free reactive power, the AC model needed ~3× REE's energy moves to hold
voltages; with REE-like limits the volume is 80 % of REE's, gas-led, every hour solves and RD9's
fallback start-ups are not needed. The cost is now half of REE's; the gap is mainly REE's
real-time constraints (6.6 M€ at 238 €/MWh). The band is a main default used by the group's other
runs: changing it there is a group decision; the redispatch-realism runs set it in their config.

REE's own units for 2–4 Dec (I90DIA03/09, public e·sios archive 34, see
`tmp/scripts/i90_phase1.py`; to become a repo script at checkpoint 3): phase I up 67.2 GWh,
5.8 units per hour on average, weighted 212 €/MWh, peak 01–05 h (≈1.65 GW). Largest: CTGN3,
ABO2 (Aboño, Asturias), CTGN1, BES3, BES5, PBCN2, ESCCC2, CTN3, MALA1, BAHIAB, PGR5, SAGU3,
SROQ2, ACE3 — the structural nodes of Dorado Galatoire et al. (2024).

The FAIL is the finding, not a bug. Without the free sources, the grid cannot hold voltage in the
low-load hours: 17 of the 20 lowest-load hours fail (mean load 22.9 GW in failed hours against
29.5 GW in solved ones), mostly 00–06 h, the window where REE's phase I peaks. Ipopt stops at its
iteration limit there. The cure is RD9 (let the redispatch start units), so `rd3` is expected to
fail on hours until checkpoint 3.

Where the reactive power went (average |Mvar| per hour, A → B3, over the hours both solved):
load shedding 10,294 → 0; synchronous units scheduled off 4,047 → 0; running synchronous units
2,960 → 8,132; wind and solar 1,838 → 3,261 (RD4 removes this); border 440 → 1,214; slack
29 → 992. The slack's free ±9999 Mvar is the last free source and should be capped (next
checkpoint). Energy turned up 31.6 → 108.3 GWh and the extra cost turned positive (−2.93 →
+0.52 M€), still at marginal cost.
