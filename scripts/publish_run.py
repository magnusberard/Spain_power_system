"""Publish a finished run to the results viewer (github.com/Leide0022/spain-model-runs).

Reads the run's CSVs in results/<run>/ (piece by piece: a month is ~600 MB, a year many GB) and
writes a small package into a local clone of spain-model-runs: runs/<id>/meta.json, data.js
(prices, generation mix, solve status, map geometry) and one file per month with the hourly map
data. Real data comes from that repo's reference/ folder, so no raw OMIE/ENTSO-E downloads are
needed. The big CSVs never leave this PC.

    python scripts/publish_run.py results/2024_by_month/2024-08 --name "August, baseline" --note "first August run"
    python scripts/publish_run.py results/my_run --name "..." --push      # also commit and push the package

The run is labelled from results/<run>/run_info.json, which run_market_chain.jl writes. For runs
made before that existed, give --ran-by and --commit; the package then says the info was filled
in by hand. Options: --id (folder name; default from the name and days), --runs-repo (default
../spain-model-runs next to this repo), --force (replace an existing package).

Package format version 1; the viewer reads it with viewer.js in spain-model-runs.
"""
import argparse
import base64
import datetime as dt
import getpass
import json
import re
import subprocess
import sys
from math import cos, radians
from pathlib import Path

import numpy as np
import pandas as pd

SCHEMA = 1
MODEL_REPO = Path(__file__).resolve().parents[1]
STAGES = ["DA", "ID2", "ID3", "CID", "BAL"]
CHUNK = 500_000
KX, KY = 111.32 * cos(radians(40.0)), 111.32       # map projection in km; the same as the viewer

# model (fuel, technology) -> OMIE's day-ahead technology groups
OMIE_CATS = ["Nuclear", "Coal", "CCGT", "Hydro", "Wind", "Solar", "CHP group", "Imports"]
# Who set the price (market_prices.csv price_setter, "<fuel> (<technology>)" from da.jl
# price_setters), grouped for the viewer. Reservoir hydro sets it at its water value.
# indices are shared with the website and omie_conversion/build_price_setter.py; 6 (wind, solar and
# run-of-river together) stays for packages published before 2 Nov 2026, and for real hours where they tie;
# 10 ("Demand bid"), 13 ("Other renewables") and 14 ("Generator buy-back") occur on the real side only;
# 1 ("Storage", both directions together) stays for packages published before 2 Nov 2026
SETTER_GROUPS = ["Hydro (water value)", "Storage", "CCGT", "Gas turbine & oil", "Coal", "Nuclear",
                 "Wind, solar, run-of-river", "CHP group", "Imports", "Shortage / unclear", "Demand bid",
                 "Wind", "Solar, run-of-river", "Other renewables", "Generator buy-back",
                 "Pumped storage, generating", "Pumped storage, pumping", "Battery, discharging", "Battery, charging"]


def setter_group(label):
    """Index into SETTER_GROUPS for a price_setter label."""
    label = str(label) if isinstance(label, str) else ""
    fuel, _, rest = label.partition(" (")
    tech = rest.rstrip(")").lower()
    if fuel == "Imports":
        return 8
    if fuel == "Hydro":
        if tech.startswith("pumped_storage"):   # da.jl adds ", charging" when the unit pumps
            return 16 if "charging" in tech else 15
        return {"reservoir": 0, "run_of_river": 12}.get(tech, 7)   # mini_hydro: CHP group
    if fuel == "Battery":
        return 18 if "charging" in tech else 17
    if fuel == "Gas":
        return 2 if tech == "combined_cycle" else 7 if tech == "chp" else 3
    if fuel == "Oil":
        return 3
    if fuel in ("Coal", "Lignite"):
        return 4
    if fuel == "Nuclear":
        return 5
    if fuel == "Wind":   # wind bids 0.18 EUR/MWh, solar and run-of-river 0.0036 (tied with each other)
        return 11
    if fuel == "Solar":
        return 12
    if fuel in ("Biomass", "Waste", "Bio"):
        return 7
    return 9
OMIE_OF = {
    ("Nuclear", "Nuclear"): "Nuclear", ("Coal", "Coal"): "Coal",
    ("Gas", "Combined_cycle"): "CCGT", ("Gas", "Gas_turbine"): "CCGT", ("Oil", "Combined_cycle"): "CCGT",
    ("Hydro", "reservoir"): "Hydro", ("Hydro", "run_of_river"): "Hydro", ("Hydro", "pumped_storage"): "Hydro",
    ("Wind", "Onshore"): "Wind", ("Wind", "Offshore"): "Wind",
    ("Solar", "PV"): "Solar", ("Solar", "Solar Thermal"): "Solar",
    ("Gas", "CHP"): "CHP group", ("Biomass", "CHP_Waste"): "CHP group", ("Biomass", "Biomass"): "CHP group",
    ("Hydro", "mini_hydro"): "CHP group", ("CrossBorder", "Interconnector"): "Imports",
}
# model (fuel, technology) -> ENTSO-E's fuel types (CHP gas is gas, mini-hydro is hydro)
PHYS_CATS = ["Nuclear", "Coal", "Gas", "Hydro", "Wind", "Solar", "Bio & other", "Imports"]
PHYS_OF = {
    ("Nuclear", "Nuclear"): "Nuclear", ("Coal", "Coal"): "Coal",
    ("Gas", "Combined_cycle"): "Gas", ("Gas", "Gas_turbine"): "Gas", ("Gas", "CHP"): "Gas",
    ("Oil", "Combined_cycle"): "Bio & other",
    ("Hydro", "reservoir"): "Hydro", ("Hydro", "run_of_river"): "Hydro",
    ("Hydro", "pumped_storage"): "Hydro", ("Hydro", "mini_hydro"): "Hydro",
    ("Wind", "Onshore"): "Wind", ("Wind", "Offshore"): "Wind",
    ("Solar", "PV"): "Solar", ("Solar", "Solar Thermal"): "Solar",
    ("Biomass", "Biomass"): "Bio & other", ("Biomass", "CHP_Waste"): "Bio & other",
    ("CrossBorder", "Interconnector"): "Imports",
}
# plant map groups; the synthetic CHP/waste/mini-hydro blocks, load shedding and the slack are left out
PLANT_OF = {
    ("Nuclear", "Nuclear"): "Nuclear", ("Coal", "Coal"): "Coal",
    ("Gas", "Combined_cycle"): "Gas", ("Gas", "Gas_turbine"): "Gas", ("Oil", "Combined_cycle"): "Gas",
    ("Hydro", "reservoir"): "Hydro", ("Hydro", "run_of_river"): "Hydro", ("Hydro", "pumped_storage"): "Hydro",
    ("Wind", "Onshore"): "Wind", ("Wind", "Offshore"): "Wind",
    ("Solar", "PV"): "Solar", ("Solar", "Solar Thermal"): "Solar",
    ("Biomass", "Biomass"): "Biomass", ("CrossBorder", "Interconnector"): "Imports",
}
TECH_NAME = {"Combined_cycle": "combined cycle", "Gas_turbine": "gas turbine", "reservoir": "reservoir",
             "run_of_river": "run-of-river", "pumped_storage": "pumped storage", "Onshore": "onshore",
             "Offshore": "offshore", "PV": "PV", "Solar Thermal": "solar thermal", "Interconnector": "interconnector",
             "Nuclear": "nuclear", "Coal": "coal", "Biomass": "biomass"}


def proj(lon, lat):
    return round(float(lon) * KX, 1), round(-float(lat) * KY, 1)


def b64(a):
    return base64.b64encode(np.ascontiguousarray(a).tobytes()).decode()


def r1(values):
    return [None if v is None or not np.isfinite(v) else round(float(v), 1) for v in values]


def git(repo, *args, check=False):
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and p.returncode != 0:
        sys.exit(f"git {' '.join(args)} failed:\n{p.stderr.strip()}")
    return p.stdout.strip()


# ---------------------------------------------------------------- reading the run
class Hours:
    """Maps (date, hour) of the run's study days to 0..H-1."""

    def __init__(self, days):
        self.days = list(days)
        self.day_i = {d: k for k, d in enumerate(self.days)}
        self.H = 24 * len(self.days)

    def of(self, frame):
        return frame["date"].map(self.day_i).to_numpy() * 24 + frame["hour"].to_numpy()


IPOPT_PATTERNS = {
    "iterations": re.compile(r"^Number of Iterations\.*:\s*(\d+)", re.M),
    "violation": re.compile(r"^Constraint violation\.*:\s*\S+\s+(\S+)", re.M),
    "seconds": re.compile(r"^Total (?:CPU )?seconds in IPOPT[^=]*=\s*([\d.]+)", re.M),
    "exit": re.compile(r"^EXIT:\s*(.+)$", re.M),
}


def fail_info(rdir, summ, hours):
    """Why each failed AC hour failed, for the viewer: Ipopt's status (summary.csv), the end of
    its log (ipopt_logs/<date>_hHH.log: iterations, time, how far from feasible, exit message),
    and, for runs made after 2026-10-19, where the last point breaks limits (ac_failures.csv,
    written by run_market_chain.jl). Keyed by the hour's index in the run."""
    failed = summ[summ.status != "LOCALLY_SOLVED"]
    where = {}
    if (rdir / "ac_failures.csv").exists():
        af = pd.read_csv(rdir / "ac_failures.csv")
        where = {(r.date, int(r.hour)): str(r.summary) for r in af.itertuples()}
    out = {}
    for r, i in zip(failed.itertuples(), hours.of(failed)):
        f = {"status": str(r.status)}
        log = rdir / "ipopt_logs" / f"{r.date}_h{int(r.hour):02d}.log"
        if log.exists():
            text = log.read_text(encoding="utf-8", errors="replace")[-6000:]
            m = {k: p.findall(text) for k, p in IPOPT_PATTERNS.items()}
            parts = []
            if m["exit"]:
                parts.append(m["exit"][-1].strip().rstrip("."))
            if m["iterations"]:
                parts.append(f"{m['iterations'][-1]} iterations")
            if m["seconds"]:
                parts.append(f"{float(m['seconds'][-1]):.0f} s")
            if m["violation"]:
                parts.append(f"constraint violation {float(m['violation'][-1]):.3g} pu at the end")
            if parts:
                f["ipopt"] = ", ".join(parts)
        if (r.date, int(r.hour)) in where:
            f["where"] = where[(r.date, int(r.hour))]
        out[str(int(i))] = f
    print(f"  {len(out)} failed AC hours; {sum('ipopt' in f for f in out.values())} with an Ipopt log, "
          f"{sum('where' in f for f in out.values())} with a location (ac_failures.csv)")
    return out


DAY_BY_DAY_COMMIT = "b1f4b55"   # "Day-by-day market chain" (branch day-by-day-chain, 2026-10-15)


def stage_order(commit):
    """"day" if the run's code has the day-by-day market chain (the commit descends from
    DAY_BY_DAY_COMMIT), "stage" if not, None if the commit is unknown here."""
    if not commit:
        return None
    r = subprocess.run(["git", "-C", str(MODEL_REPO), "merge-base", "--is-ancestor", DAY_BY_DAY_COMMIT, commit],
                       capture_output=True)
    return {0: "day", 1: "stage"}.get(r.returncode)


def detect_features(rdir):
    """Which model changes the run used, for the viewer's filters (meta.features), read from the
    config the run saved: config_used_market.toml (split runs: the market stages) or else
    config_used.toml. None if neither exists. The same keys as scripts/make_run_config.jl sets:
    res = [run].res_input (model change §12); xb = [redispatch].crossborder_split = "country_total"
    (§11); gas = [unit_commitment].enabled, i.e. --gas on (§13, §14, §16); markup =
    [costs.markup].enabled (§17); hydro = [bellman] files from Data/hydro_state/ (§15);
    pumping = [run].remove_pumping, the real 2024 pumping taken out of the load; pump_limits =
    [da].pump_limits, pumped storage pumping with its own pumping power; hydro_topup =
    [bellman].hydro_budget_topup, a short stage after the DA gets extra hydro; intraday_starts =
    [unit_commitment].intraday_starts, CCGT/coal starts in ID2/ID3."""
    import tomllib
    path = next((p for p in (rdir / "config_used_market.toml", rdir / "config_used.toml") if p.exists()), None)
    if path is None:
        return None
    c = tomllib.loads(path.read_text(encoding="utf-8"))

    def sec(*keys):
        d = c
        for k in keys:
            d = d.get(k, {}) if isinstance(d, dict) else {}
        return d if isinstance(d, dict) else {}

    return dict(
        res=str(sec("run").get("res_input", "accepted")),
        xb=sec("redispatch").get("crossborder_split") == "country_total",
        gas=bool(sec("unit_commitment").get("enabled", False)),
        markup=bool(sec("costs", "markup").get("enabled", False)),
        hydro="hydro_state" in str(sec("bellman").get("volume_file", "")),
        pumping=bool(sec("run").get("remove_pumping", False)),
        pump_limits=bool(sec("da").get("pump_limits", False)),
        hydro_topup=bool(sec("bellman").get("hydro_budget_topup", False)),
        intraday_starts=bool(sec("unit_commitment").get("intraday_starts", False)),
        # [bess] on: the values used, so sensitivity runs can be told apart; False when off
        bess=(dict(eff=float(sec("bess").get("round_trip_eff", 0.85)),
                   wear=float(sec("bess").get("wear_eur_mwh", 10.0)),
                   soc=[float(sec("bess").get("soc_min", 0.0)), float(sec("bess").get("soc_max", 1.0))])
              if bool(sec("bess").get("enabled", False)) else False),
    )


def detect_trading_features(rdir):
    """The newer run settings for the viewer's run header (meta.features), from the same saved
    config as detect_features: participation = [participation] shares (§23; all 1.0 = "active",
    the default; all 0.0 in ID2/ID3/CID = "passive"; only CID below 1.0 = "measured"; ID2 or ID3
    below 1.0 as well = "measured_all"); balancing =
    [balancing].eligible ("qualified" when it lists units, §23); rd = [redispatch.phase1].enabled
    ("ree" = the redispatch the REE way, branch redispatch-realism §20, else "ac"). {} if no config."""
    import tomllib
    path = next((p for p in (rdir / "config_used_market.toml", rdir / "config_used.toml") if p.exists()), None)
    if path is None:
        return {}
    c = tomllib.loads(path.read_text(encoding="utf-8"))
    part = c.get("participation", {})
    shares = [float(v) for st in ("id2", "id3", "cid") for v in (part.get(st) or {}).values()]
    auctions = [float(v) for st in ("id2", "id3") for v in (part.get(st) or {}).values()]
    participation = ("active" if all(v == 1.0 for v in shares)
                     else "passive" if all(v == 0.0 for v in shares)
                     else "measured_all" if any(v != 1.0 for v in auctions) else "measured")
    phase1 = c.get("redispatch", {}).get("phase1", {})
    return dict(
        participation=participation,
        balancing="qualified" if c.get("balancing", {}).get("eligible") else "all",
        rd="ree" if phase1.get("enabled", False) else "ac",
    )


def phase1_in_chain(rdir):
    """True if the run's redispatch phase I ran inside the market chain ([redispatch.phase1].in_chain), or if real time
    was replayed on such a run (replay_saved, 10 Nov 2026: in_chain is off in the replay's config, but phase I's changes
    are in bal_dispatch.csv all the same; without this the overall redispatch left phase I out, 5.6 instead of 14.3 TWh
    up in y24rule_rt). Same rule as redispatch_realism/settle.py."""
    import tomllib
    path = next((p for p in (rdir / "config_used_market.toml", rdir / "config_used.toml") if p.exists()), None)
    if path is None:
        return False
    c = tomllib.loads(path.read_text(encoding="utf-8"))
    p1 = c.get("redispatch", {}).get("phase1", {})
    return bool(p1.get("in_chain", False)) or bool(p1.get("replay_saved", False))


def read_run_info(rdir, args, hours, status):
    path = rdir / "run_info.json"
    if path.exists():
        info = json.loads(path.read_text(encoding="utf-8"))
        info["reconstructed"] = False
    else:
        print("  no run_info.json (run made before it existed): using --ran-by/--commit, marked as filled in by hand")
        info = dict(ran_by=args.ran_by or "", commit=args.commit or "", branch=args.branch or "",
                    commit_message="", uncommitted_files=[], reconstructed=True)
    info.setdefault("ac_hours_solved", int(status.sum()))
    info.setdefault("ac_hours_total", hours.H)
    return info


def stream_dispatch(path, unit_col, hours, unit_index, n_units):
    """Hourly MW per unit (clipped at 0 for output, signed for changes) from a dispatch CSV."""
    out = np.zeros((n_units, hours.H))
    signed = np.zeros((n_units, hours.H))
    seen = np.zeros(hours.H, dtype=bool)
    for ch in pd.read_csv(path, chunksize=CHUNK, usecols=["date", "hour", unit_col, "dispatch_mw"]):
        ch = ch[ch.date.isin(hours.day_i)]
        hi = hours.of(ch)
        seen[np.unique(hi)] = True
        ui = ch[unit_col].map(unit_index)
        ok = ui.notna().to_numpy()
        u, h, v = ui.to_numpy()[ok].astype(int), hi[ok], ch.dispatch_mw.to_numpy()[ok]
        np.add.at(signed, (u, h), v)
        np.add.at(out, (u, h), np.clip(v, 0, None))
    return out, signed, seen


def stream_rd_cost(path, hours, unit_index, n_units):
    """Marginal cost (EUR/MWh) of every unit in every redispatch hour, from gen_dispatch.csv."""
    cost = np.zeros((n_units, hours.H))
    for ch in pd.read_csv(path, chunksize=CHUNK, usecols=["date", "hour", "unit_name", "cost_eur_per_mwh"]):
        ch = ch[ch.date.isin(hours.day_i)]
        ui = ch.unit_name.map(unit_index)
        ok = ui.notna().to_numpy()
        cost[ui.to_numpy()[ok].astype(int), hours.of(ch)[ok]] = ch.cost_eur_per_mwh.to_numpy()[ok]
    return cost


def balancing_ledger(units, keys, delta, market, both, gap, runs_repo):
    """Who left the gap the balancing stage covers and who covered it (the viewer's Balancing page).
    gap = (load, wind, solar) BAL - CID from the profiles: in the model only these three miss their
    plan, one national change per source. delta = BAL - CID per responding unit (rows of `market`),
    summed per fuel:technology for `cover`. Units that ever move by 1 MW or more are listed with code,
    fuel:technology, grid node, capacity and the site name from reference/sites.json; their hourly
    moves go sparse into the month files (ledger_month). Returns (ledger, unit rows, moves)."""
    dl, dw, ds = gap
    rows = np.flatnonzero(market)
    cover = {}
    for k in sorted({keys[i] for i in rows}):
        sel = [j for j, i in enumerate(rows) if keys[i] == k]
        v = delta[sel].sum(axis=0)
        if np.any(np.abs(v[both]) >= 1):
            cover[f"{k[0]}:{k[1]}"] = r1(np.where(both, v, np.nan))
    moves = np.where(both[None, :], np.rint(delta), 0)
    moves[np.abs(moves) < 1] = 0
    moving = np.flatnonzero(np.any(moves != 0, axis=1))
    site_of = {}
    sites_file = runs_repo / "reference" / "sites.json"
    if sites_file.exists():
        for s in json.loads(sites_file.read_text(encoding="utf-8"))["sites"]:
            for u in s["model_units"]:
                site_of[u] = s["name"]
    ulist = []
    for j in moving:
        u = units.iloc[rows[j]]
        ulist.append(dict(code=u.unit_name, t=f"{u.fuel}:{u.technology}",
                          bus=None if pd.isna(u.bus_i) else int(u.bus_i),
                          cap=round(float(u.capacity_mw), 1), site=site_of.get(u.unit_name)))
    ledger = dict(gap=dict(wind=r1(dw), solar=r1(ds), load=r1(dl)), cover=cover, units=ulist)
    return ledger, moves[moving]


def ledger_month(moves, hcols):
    """One month of the ledger's plant moves, sparse: hour offset in the month (uint16), index into
    ledger.units (uint16) and MW (int16, + = up), for every unit and hour that moved 1 MW or more."""
    m = moves[:, hcols]
    u, h = np.nonzero(m)
    order = np.lexsort((u, h))
    u, h = u[order], h[order]
    mw = np.clip(m[u, h], -32767, 32767)
    return dict(h=b64(h.astype("<u2")), u=b64(u.astype("<u2")), mw=b64(mw.astype("<i2")))


def traded_volume(rdir, hours):
    """Volume traded in each intraday stage (MW in each hour, one side), the model's counterpart of
    the energy OMIE reports per auction. Every participant has a position, output minus consumption:
    each unit of the market schedule (load shedding included) and the consumers (minus the stage's
    load forecast). The balance makes the changes from the previous stage sum to zero, so what is
    sold (positions up) equals what is bought (positions down); the sold side is reported. ID3 only
    trades hours 12-23: in hours 0-11 it carries ID2's positions (the model keeps ID2's schedule there
    and CID's forecast in those hours is blended on ID2's, participation.jl), so CID is measured from
    ID2 in hours 0-11. With phase I in the chain (phase1_in_chain), ID2 starts from the DA schedule plus
    phase I/II's changes (REE's PDVP, rd_phase1.csv), not from da_dispatch.csv: phase I is redispatch,
    not trading (11 Nov 2026: it was 31 of the 39 GWh/day "traded" in ID2 in the 2024 Passive run).
    rd_phase1.csv leaves out changes below 0.5 MW, so those still count in ID2. Returns None for runs
    without the intraday schedules."""
    stages = [("DA", "da"), ("ID2", "id2"), ("ID3", "id3"), ("CID", "cid")]
    if not all((rdir / f"{f}_{k}.csv").exists() for _, f in stages for k in ("dispatch", "profiles")):
        return None
    print("  reading the intraday schedules for the traded volume ...")
    for ch in pd.read_csv(rdir / "da_dispatch.csv", chunksize=20_000, usecols=["date", "hour", "gen_id"]):
        ids = ch[(ch.date == ch.date.iloc[0]) & (ch.hour == ch.hour.iloc[0])].gen_id.tolist()
        break
    mid = {g: i for i, g in enumerate(ids)}
    morning = np.arange(hours.H) % 24 < 12
    traded, prev = {}, None
    for name, f in stages:
        _, pos, seen = stream_dispatch(rdir / f"{f}_dispatch.csv", "gen_id", hours, mid, len(ids))
        prof = pd.read_csv(rdir / f"{f}_profiles.csv")
        prof = prof[prof.date.isin(hours.day_i)]
        load = np.full(hours.H, np.nan)
        load[hours.of(prof)] = prof.load_mw.to_numpy()
        pos = np.vstack([pos, -np.nan_to_num(load)])
        ok = seen & np.isfinite(load)
        if name == "ID3":
            pos[:, morning], ok[morning] = prev[0][:, morning], prev[1][morning]
        if name == "DA" and phase1_in_chain(rdir) and (rdir / "rd_phase1.csv").exists():
            for ch in pd.read_csv(rdir / "rd_phase1.csv", chunksize=CHUNK, usecols=["date", "hour", "unit", "da_mw", "phase1_mw"]):
                ch = ch[ch.date.isin(hours.day_i)]
                ui = ch.unit.map(mid)
                m = ui.notna().to_numpy()
                np.add.at(pos, (ui.to_numpy()[m].astype(int), hours.of(ch)[m]), (ch.phase1_mw - ch.da_mw).to_numpy()[m])
            # with [redispatch.phase1].ac_check the rows also hold the AC check's own changes, made after the
            # markets (rd_phase1_ac.csv; real time's anchor): take them out, ID2 started from the DC part only
            # (2024 Passive: the AC check's +123 MW/h, mostly losses, looked like a surplus ID2 removed)
            if (rdir / "rd_phase1_ac.csv").exists():
                for ch in pd.read_csv(rdir / "rd_phase1_ac.csv", chunksize=CHUNK, usecols=["date", "hour", "unit", "ac_mw"]):
                    ch = ch[ch.date.isin(hours.day_i)]
                    ui = ch.unit.map(mid)
                    m = ui.notna().to_numpy()
                    np.add.at(pos, (ui.to_numpy()[m].astype(int), hours.of(ch)[m]), -ch.ac_mw.to_numpy()[m])
            print("  traded volume: ID2 measured from the DA schedule plus phase I's DC part (in the chain)")
        if prev is not None:
            sold = np.clip(pos - prev[0], 0, None).sum(axis=0)
            ok_both = ok & prev[1]
            if name == "ID3":
                ok_both &= np.arange(hours.H) % 24 >= 12
            traded[name] = r1(np.where(ok_both, sold, np.nan))
        prev = (pos, ok)
    return traded


def unit_table(rdir):
    """Units as the redispatch reports them (name, fuel, technology, bus, capacity)."""
    for ch in pd.read_csv(rdir / "gen_dispatch.csv", chunksize=20_000):
        first = ch[(ch.date == ch.date.iloc[0]) & (ch.hour == ch.hour.iloc[0])]
        return first[["unit_name", "fuel", "technology", "bus_i", "capacity_mw"]].reset_index(drop=True)


def bus_ids(rdir):
    """PowerModels bus number -> bus id, from the branch results."""
    bf = pd.read_csv(rdir / "branch_flows.csv", nrows=5000, usecols=["from_bus", "to_bus", "from_bus_id", "to_bus_id"])
    return dict(zip(bf.from_bus, bf.from_bus_id)) | dict(zip(bf.to_bus, bf.to_bus_id))


def corridors(rdir):
    """Grid lines and transformers, merged per substation pair (parallel circuits together)."""
    bus = pd.read_csv(MODEL_REPO / "Data/Bus_Data.csv", encoding="utf-8-sig").set_index("bus_id")
    lines = pd.read_csv(MODEL_REPO / "Data/lines.csv").set_index("line_id")
    trafos = pd.read_csv(MODEL_REPO / "Data/transformers_reactance.csv").set_index("transformer_id")
    first = pd.read_csv(rdir / "branch_flows.csv", nrows=5000)
    first = first[(first.date == first.date.iloc[0]) & (first.hour == first.hour.iloc[0])]
    corr, of, key_idx = [], {}, {}
    for b in first.itertuples(index=False):
        trafo = b.branch_name.startswith("TR_")
        a, z = sorted([b.from_bus_id, b.to_bus_id])
        key = (a, z, trafo)
        if key not in key_idx:
            key_idx[key] = len(corr)
            if trafo:
                kv = f"{int(trafos.loc[b.branch_name, 'voltage_bus0'])}/{int(trafos.loc[b.branch_name, 'voltage_bus1'])}"
                km = 0.0
            else:
                known = b.branch_name in lines.index
                kv = int(lines.loc[b.branch_name, "voltage"]) if known else None
                km = round(float(lines.loc[b.branch_name, "length"]), 1) if known else None
            corr.append(dict(names=[], kv=kv, km=km, a=proj(bus.loc[a, "x"], bus.loc[a, "y"]),
                             b=proj(bus.loc[z, "x"], bus.loc[z, "y"]), ab=[a, z], cls=b.asset_class,
                             t="trafo" if trafo else "line", lim=0.0))
        i = key_idx[key]
        corr[i]["names"].append(b.branch_name)
        corr[i]["lim"] += float(b.limit_mw)
        of[b.branch_name] = i
    for c in corr:
        c["lim"] = round(c["lim"])
    xs = [c["a"][0] for c in corr] + [c["b"][0] for c in corr]
    ys = [c["a"][1] for c in corr] + [c["b"][1] for c in corr]
    pad = 25
    frame = [round(min(xs) - pad, 1), round(min(ys) - pad, 1), round(max(xs) - min(xs) + 2 * pad, 1), round(max(ys) - min(ys) + 2 * pad, 1)]
    return corr, of, frame


def line_loading(rdir, hours, corr_of, n):
    """Highest loading (%) per corridor and hour; 255 = no result (failed AC hour)."""
    load = np.full((n, hours.H), -1.0)
    skipped = 0
    for ch in pd.read_csv(rdir / "branch_flows.csv", chunksize=CHUNK, usecols=["date", "hour", "branch_name", "loading_pct"]):
        ch = ch[ch.date.isin(hours.day_i)]
        # a malformed line (a row cut in two when the file was written; seen once in y24pas, week of 12 Feb
        # 2024) is skipped and counted instead of stopping the whole package
        hr = pd.to_numeric(ch.hour, errors="coerce")
        ci = ch.branch_name.map(corr_of)
        lp = pd.to_numeric(ch.loading_pct, errors="coerce")
        ok = hr.notna() & (hr == hr.round()) & (hr >= 0) & (hr < 24) & ci.notna() & lp.notna()
        skipped += int((~ok).sum())
        ch = ch[ok].assign(hour=hr[ok].astype(int))
        np.maximum.at(load, (ci[ok].astype(int).to_numpy(), hours.of(ch)), lp[ok].to_numpy())
    if skipped:
        print(f"  branch_flows.csv: {skipped} malformed row(s) skipped")
    return np.where(load >= 0, np.clip(np.rint(load), 0, 254), 255).astype(np.uint8)


def scenario_of(rdir, info):
    """Scenario runs (run_info label other than "2024", e.g. Trinity): their study days carry 2024
    calendar dates, but the system is the scenario year's, so no real data may be set next to them.
    Returns None for the 2024 path, else label, EMPIRE period and weather years from the run's own
    config_used.toml and week key file."""
    label = str(info.get("label") or "2024")
    if label == "2024":
        return None
    sc = dict(label=label, period=None, weather_years=[])
    try:
        import tomllib
        cfg = tomllib.loads((rdir / "config_used.toml").read_text(encoding="utf-8"))
        sc["period"] = cfg.get("scenario", {}).get("period")
        key = MODEL_REPO / cfg.get("weeks", {}).get("key_file", "")
        if cfg.get("weeks", {}).get("enabled") and key.is_file():
            sc["weather_years"] = sorted(int(y) for y in pd.read_csv(key).climate_year.unique())
    except Exception as e:                       # the package is still fine without these details
        print(f"  scenario details not read ({e})")
    return sc


def real_reference(runs_repo, hours):
    ref = runs_repo / "reference"
    idx = pd.MultiIndex.from_tuples([(d, h) for d in hours.days for h in range(24)], names=["date", "hour"])
    real = pd.read_csv(ref / "real_hourly_2024.csv.gz").set_index(["date", "hour"]).reindex(idx)
    real_sites = pd.read_csv(ref / "real_sites_2024.csv.gz").set_index(["date", "hour"]).reindex(idx)
    sites = json.loads((ref / "sites.json").read_text(encoding="utf-8"))
    return real, real_sites, sites


# ---------------------------------------------------------------- building the package
def build(rdir, runs_repo, args):
    summ = pd.read_csv(rdir / "summary.csv")
    hours = Hours(sorted(summ.date.unique()))
    H = hours.H
    status = np.zeros(H, dtype=np.uint8)
    shed = np.full(H, np.nan)
    hi = hours.of(summ)
    status[hi] = (summ.status == "LOCALLY_SOLVED").to_numpy()
    shed[hi] = summ.load_shed_mw.to_numpy()
    info = read_run_info(rdir, args, hours, status)
    print(f"  {len(hours.days)} days ({hours.days[0]} to {hours.days[-1]}), {int(status.sum())}/{H} AC hours solved")

    prices = pd.read_csv(rdir / "market_prices.csv")
    price = {}
    for st in STAGES:
        p = np.full(H, np.nan)
        s = prices[(prices.stage == st) & prices.date.isin(hours.day_i)]
        p[hours.of(s)] = s.price_eur_mwh.to_numpy()
        price[st] = r1(p)

    # who set the price, per stage and hour: group index and plant (-1 = no price that hour)
    setter = None
    if "price_setter" in prices.columns:
        sp = prices[prices.date.isin(hours.day_i)]
        units = sorted({u for u in sp.setter_unit if isinstance(u, str) and u})
        uix = {u: i for i, u in enumerate(units)}
        stages = {}
        for st in STAGES:
            s = sp[sp.stage == st]
            if s.empty:
                continue
            grp, unit = np.full(H, -1, dtype=int), np.full(H, -1, dtype=int)
            hi = hours.of(s)
            grp[hi] = [setter_group(x) for x in s.price_setter]
            unit[hi] = [uix.get(u, -1) if isinstance(u, str) else -1 for u in s.setter_unit]
            stages[st] = dict(group=grp.tolist(), unit=unit.tolist())
        setter = dict(groups=SETTER_GROUPS, units=units, stages=stages)

    units = unit_table(rdir)
    to_bus = bus_ids(rdir)
    units["bus_id"] = units.bus_i.map(to_bus)
    keys = list(zip(units.fuel, units.technology))
    uidx = {n: i for i, n in enumerate(units.unit_name)}
    U = len(units)

    print("  reading dispatch (day-ahead, balancing, redispatch) ...")
    mix, phys = {}, {}
    per_unit = {}
    for st, fname, col in (("DA", "da_dispatch.csv", "gen_id"), ("BAL", "bal_dispatch.csv", "gen_id"),
                           ("RD", "gen_dispatch.csv", "unit_name")):
        out, signed, seen = stream_dispatch(rdir / fname, col, hours, uidx, U)
        per_unit[st] = (out, signed, seen)
        for cats, table, dest in ((OMIE_CATS, OMIE_OF, mix), (PHYS_CATS, PHYS_OF, phys)):
            dest[st] = {}
            for c in cats:
                rows = [i for i, k in enumerate(keys) if table.get(k) == c]
                v = out[rows].sum(axis=0) if rows else np.zeros(H)
                dest[st][c] = r1(np.where(seen, v, np.nan))

    # 4-zone runs (2035 weeks mode): the joint day-ahead clears the France/Portugal exchange and the
    # network takes it as fixed border injections, not as CrossBorder units, so the loop above finds
    # no imports. Take it from xb_flows.csv (+ = import to Spain); later stages keep the day-ahead
    # exchange, so every stage gets the same imports. The signed flows go in the package so the
    # viewer can show exports too.
    exchange = None
    # (xb_flows.csv is written only by the 4-zone runs; their CrossBorder units exist in the AC
    # redispatch only, never in the market stages, so they cannot be used for the imports)
    if (rdir / "xb_flows.csv").exists():
        xb = pd.read_csv(rdir / "xb_flows.csv")
        xb = xb[xb.date.isin(hours.day_i)]
        fr, pt = np.full(H, np.nan), np.full(H, np.nan)
        fr[hours.of(xb)] = xb.fr_mw.to_numpy()
        pt[hours.of(xb)] = xb.pt_mw.to_numpy()
        imp = np.clip(fr, 0, None) + np.clip(pt, 0, None)
        for st, (_, _, seen) in per_unit.items():
            for dest in (mix, phys):
                dest[st]["Imports"] = r1(np.where(seen, imp, np.nan))
        exchange = dict(FR=r1(fr), PT=r1(pt))
        print(f"  4-zone exchange (xb_flows.csv): imports {np.nansum(imp) / 1e6:.2f} TWh, exports "
              f"{np.nansum(np.clip(-fr, 0, None) + np.clip(-pt, 0, None)) / 1e6:.2f} TWh")

    # balancing stage: what BAL moved relative to CID, summed up and down over the responding units
    # (wind, solar and the fixed cross-border injections left out), and the forecast change it had
    # to cover (CID -> BAL
    # load minus wind minus solar; positive = the system needs more energy). Compared with REE's
    # balancing energy and imbalance on the viewer's REE (e·sios) tab.
    balancing = ledger = ledger_moves = None
    if (rdir / "cid_dispatch.csv").exists() and (rdir / "cid_profiles.csv").exists():
        print("  reading the continuous-intraday schedule for the balancing volume ...")
        _, cid_signed, cid_seen = stream_dispatch(rdir / "cid_dispatch.csv", "gen_id", hours, uidx, U)
        _, bal_s, bal_seen = per_unit["BAL"]
        # the plants that respond; wind and solar changing with their forecast are the cause, not balancing
        market = np.array([f not in ("CrossBorder", "Wind", "Solar") for f, _ in keys])
        d = (bal_s - cid_signed)[market]
        both = bal_seen & cid_seen
        up = np.where(both, np.clip(d, 0, None).sum(axis=0), np.nan)
        down = np.where(both, np.clip(-d, 0, None).sum(axis=0), np.nan)
        prof = {}
        for st in ("cid", "bal"):
            f = pd.read_csv(rdir / f"{st}_profiles.csv")
            f = f[f.date.isin(hours.day_i)]
            a = np.full((3, H), np.nan)
            a[:, hours.of(f)] = f[["load_mw", "wind_mw", "solar_mw"]].to_numpy().T
            prof[st] = a
        dl, dw, ds = prof["bal"] - prof["cid"]
        balancing = dict(up=r1(up), down=r1(down), need=r1(dl - dw - ds))
        ledger, ledger_moves = balancing_ledger(units, keys, d, market, both, (dl, dw, ds), runs_repo)

    traded = traded_volume(rdir, hours)

    # redispatch: change from the balancing schedule per unit, summed up and down, and its cost at
    # the model's marginal costs (more paid for what goes up, saved on what goes down) — the same
    # structure as REE's cost of technical constraints. The cross-border injections are left out
    # (their split is not plant redispatch). The AC stage also covers grid losses that the
    # copper-plate markets do not see; that is about up minus down, reported as `losses`.
    print("  reading the redispatch costs ...")
    rd_cost_mwh = stream_rd_cost(rdir / "gen_dispatch.csv", hours, uidx, U)
    _, rd_s, rd_sn = per_unit["RD"]
    _, bal_s2, bal_sn = per_unit["BAL"]
    plant = np.array([f != "CrossBorder" for f, _ in keys])
    dlt = (rd_s - bal_s2)[plant]
    # REE-way redispatch inside the market chain ([redispatch.phase1].in_chain, §30): phase I changes the
    # day-ahead schedule before ID2, so its changes are already in the balancing schedule and the AC
    # stage only adds real time. Add phase I's own change (rd_phase1.csv, phase1_mw - da_mw per unit and
    # hour), as REE pools phases I + II + real time. Losses stay the AC stage's.
    if phase1_in_chain(rdir) and (rdir / "rd_phase1.csv").exists():
        ph1 = np.zeros((U, H))
        for ch in pd.read_csv(rdir / "rd_phase1.csv", chunksize=CHUNK, usecols=["date", "hour", "unit", "da_mw", "phase1_mw"]):
            ch = ch[ch.date.isin(hours.day_i)]
            ui = ch.unit.map(uidx)
            ok = ui.notna().to_numpy()
            np.add.at(ph1, (ui.to_numpy()[ok].astype(int), hours.of(ch)[ok]),
                      (ch.phase1_mw - ch.da_mw).to_numpy()[ok])
        # with [redispatch.phase1].ac_check the rows also hold the AC check's own changes, which real time's
        # anchor (and so rd_s - bal_s2) already contains: take them out, as traded_volume() does, or they count
        # twice in the split by type (review 29 Nov 2026, R8-2/C8: 2024 "up by wind and solar" about 3x too high)
        if (rdir / "rd_phase1_ac.csv").exists():
            for ch in pd.read_csv(rdir / "rd_phase1_ac.csv", chunksize=CHUNK, usecols=["date", "hour", "unit", "ac_mw"]):
                ch = ch[ch.date.isin(hours.day_i)]
                ui = ch.unit.map(uidx)
                ok = ui.notna().to_numpy()
                np.add.at(ph1, (ui.to_numpy()[ok].astype(int), hours.of(ch)[ok]), -ch.ac_mw.to_numpy()[ok])
        dlt = dlt + ph1[plant]
        print(f"  phase I in the chain: {np.clip(ph1, 0, None).sum() / 1e3:.0f} GWh up, "
              f"{np.clip(-ph1, 0, None).sum() / 1e3:.0f} GWh down added to the redispatch")
    okh = rd_sn & bal_sn & (status == 1)
    redispatch = dict(
        up=r1(np.where(okh, np.clip(dlt, 0, None).sum(axis=0), np.nan)),
        down=r1(np.where(okh, np.clip(-dlt, 0, None).sum(axis=0), np.nan)),
        losses=r1(np.where(okh, (rd_s - bal_s2).sum(axis=0), np.nan)),
        cost=r1(np.where(okh, (rd_cost_mwh[plant] * dlt).sum(axis=0), np.nan)),
    )
    # the same split by type, to show on the viewer's REE tab who the model moves
    RD_TYPE = {"pumped_storage": "Pumped storage"}
    def rd_type(f, tech):
        if f == "Hydro":
            return RD_TYPE.get(tech, "Hydro")
        return {"Gas": "Gas", "Oil": "Gas", "Wind": "Wind and solar", "Solar": "Wind and solar"}.get(f, "Other")
    types = np.array([rd_type(f, tech) for f, tech in keys])[plant]
    redispatch["up_by"], redispatch["down_by"] = {}, {}
    for ty in ("Pumped storage", "Hydro", "Gas", "Wind and solar", "Other"):
        sel = types == ty
        redispatch["up_by"][ty] = r1(np.where(okh, np.clip(dlt[sel], 0, None).sum(axis=0), np.nan))
        redispatch["down_by"][ty] = r1(np.where(okh, np.clip(-dlt[sel], 0, None).sum(axis=0), np.nan))
    # REE-way runs: phase I/II and real time apart, each as REE's extra cost over the market (P.O. 14.4), for the
    # viewer's per-phase charts and costs (redispatch_realism/rd_phases.py, 6 Nov 2026)
    if (rdir / "rd_phase1_summary.csv").exists():
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "redispatch_realism"))
        from rd_phases import phase_frames, phase_series
        redispatch["phases"] = phase_series(*phase_frames(rdir), hours)
        print(f"  redispatch by phase: {', '.join(redispatch['phases'])}")

    # plant map groups: units of one fuel at one substation
    bus = pd.read_csv(MODEL_REPO / "Data/Bus_Data.csv", encoding="utf-8-sig").set_index("bus_id")
    units["group"] = [PLANT_OF.get(k) for k in keys]
    groups, group_rows = [], []
    for (b, g), u in units.dropna(subset=["group", "bus_id"]).groupby(["bus_id", "group"], sort=False):
        # scenario runs scale retired units to 0 MW (a technology EMPIRE no longer has, CCGTs
        # closed oldest first): such a group has nothing to show and no capacity to divide by
        if round(float(u.capacity_mw.sum()), 1) <= 0:      # the map divides by the rounded value
            continue
        techs = u.technology.map(TECH_NAME).value_counts()
        x, y = proj(bus.loc[b, "x"], bus.loc[b, "y"])
        groups.append(dict(bus=b, f=g, x=x, y=y, cap=round(float(u.capacity_mw.sum()), 1), n=len(u),
                           tech=", ".join(k + (f" ×{v}" if v > 1 else "") for k, v in techs.items())))
        group_rows.append(u.index.to_numpy())
    rd_out, rd_signed, rd_seen = per_unit["RD"]
    _, bal_signed, _ = per_unit["BAL"]
    g_out = np.array([rd_out[r].sum(axis=0) for r in group_rows])
    # the model reports an interconnector's fixed hourly flow as its capacity, so use the highest
    # flow in the run instead (output can then never exceed it)
    for i, g in enumerate(groups):
        if g["f"] == "Imports":
            g["cap"] = round(max(g["cap"], float(g_out[i].max())), 1)
    cap = np.array([g["cap"] for g in groups])
    g_chg = np.array([rd_signed[r].sum(axis=0) - bal_signed[r].sum(axis=0) for r in group_rows])
    plant_out = np.where(rd_seen, np.clip(np.rint(250 * g_out / cap[:, None]), 0, 250), 255).astype(np.uint8)
    plant_chg = np.where(rd_seen, np.clip(np.rint(127 * g_chg / cap[:, None]), -127, 127), -128).astype(np.int8)

    # grid map
    print("  reading line flows ...")
    corr, corr_of, frame = corridors(rdir)
    grid_load = line_loading(rdir, hours, corr_of, len(corr))

    # real data and the ENTSO-E sites (left empty for scenario runs: their dates are 2024's)
    real, real_sites, ref_sites = real_reference(runs_repo, hours)
    scenario = scenario_of(rdir, info)
    if scenario is not None:
        real.loc[:, :] = np.nan
        real_sites.loc[:, :] = np.nan
        print(f"  scenario run ({scenario['label']}, period {scenario['period']}, weather {scenario['weather_years']}): "
              "no real data in the package")
    site_rows = [[uidx[u] for u in s["model_units"] if u in uidx] for s in ref_sites["sites"]]
    site_model = np.array([rd_out[r].sum(axis=0) if r else np.zeros(H) for r in site_rows])
    NA = 65535
    site_model16 = np.where(rd_seen, np.clip(np.rint(site_model), 0, NA - 1), NA).astype("<u2")
    rs = real_sites.to_numpy().T
    site_real16 = np.where(np.isfinite(rs), np.clip(np.rint(np.nan_to_num(rs)), 0, NA - 1), NA).astype("<u2")

    data = dict(
        schema=SCHEMA, days=hours.days, price=price, scenario=scenario,
        real_price=r1(real["price"].to_numpy()),
        status=status.tolist(), shed=r1(shed), fail_info=fail_info(rdir, summ, hours),
        categories=OMIE_CATS, categories_phys=PHYS_CATS,
        real_mix={c: r1(real[f"omie_{c}"].to_numpy()) for c in OMIE_CATS},
        real_phys={c: r1(real[f"phys_{c}"].to_numpy()) for c in PHYS_CATS},
        mix=mix, mix_phys=phys,
        balancing=balancing, redispatch=redispatch, traded=traded, exchange=exchange, setter=setter,
        grid=dict(frame=frame, corridors=corr),
        plants=dict(groups=groups),
        sites=dict(sites=[{k: v for k, v in s.items() if k != "model_units"} | {"model_units": len(s["model_units"])}
                          for s in ref_sites["sites"]], coverage=ref_sites["coverage"]),
    )
    data["ledger"] = ledger
    months = sorted({d[:7] for d in hours.days})
    month_parts = {}
    for m in months:
        hsel = np.array([k for k, d in enumerate(hours.days) if d.startswith(m)])
        hcols = (hsel[:, None] * 24 + np.arange(24)).ravel()
        # hour-major (hour by hour), so months can simply be joined in the viewer
        month_parts[m] = dict(h0=int(hcols[0]), hours=len(hcols),
                              grid_load=b64(grid_load[:, hcols].T), plant_out=b64(plant_out[:, hcols].T),
                              plant_chg=b64(plant_chg[:, hcols].T), site_model=b64(site_model16[:, hcols].T),
                              site_real=b64(site_real16[:, hcols].T))
        if ledger_moves is not None:
            month_parts[m]["ledger"] = ledger_month(ledger_moves, hcols)
    return hours, info, status, data, months, month_parts


def slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:40] or "run"


def write_manifest(runs_repo):
    metas = []
    for f in sorted((runs_repo / "runs").glob("*/meta.json")):
        metas.append(json.loads(f.read_text(encoding="utf-8")))
    metas.sort(key=lambda m: m.get("published", ""), reverse=True)
    (runs_repo / "runs" / "manifest.js").write_text(
        "// Written by scripts/publish_run.py in the model repo. Lists every published run.\n"
        "window.RUN_MANIFEST = " + json.dumps(metas, ensure_ascii=False, indent=1) + ";\n", encoding="utf-8")
    return len(metas)


def main():
    ap = argparse.ArgumentParser(description="Publish a finished run to the results viewer (spain-model-runs).")
    ap.add_argument("results", help="the run's results folder, e.g. results/2024_by_month/2024-08")
    ap.add_argument("--name", required=True, help='short name shown in the menu, e.g. "August, coal floor"')
    ap.add_argument("--note", default="", help="one or two sentences: what the run tests")
    ap.add_argument("--id", help="folder name in runs/ (default: from the days and the name)")
    ap.add_argument("--runs-repo", default=str(MODEL_REPO.parent / "spain-model-runs"))
    ap.add_argument("--ran-by", help="who ran it (only for runs without run_info.json)")
    ap.add_argument("--commit", help="code version it ran on (only for runs without run_info.json)")
    ap.add_argument("--branch", help="branch it ran on (only for runs without run_info.json)")
    ap.add_argument("--force", action="store_true", help="replace an existing package with the same id")
    ap.add_argument("--push", action="store_true", help="commit the package in spain-model-runs and push it")
    args = ap.parse_args()

    rdir = Path(args.results).resolve()
    runs_repo = Path(args.runs_repo).resolve()
    if not (rdir / "summary.csv").exists():
        sys.exit(f"{rdir} has no summary.csv; is it a finished run's results folder?")
    if not (runs_repo / "reference" / "sites.json").exists():
        sys.exit(f"{runs_repo} is not a clone of spain-model-runs (reference/ missing). "
                 "Clone it next to this repo or pass --runs-repo.")

    print(f"Publishing {rdir}")
    hours, info, status, data, months, parts = build(rdir, runs_repo, args)
    run_id = args.id or f"{hours.days[0]}_{slug(args.name)}"
    out = runs_repo / "runs" / run_id
    if out.exists() and not args.force:
        sys.exit(f"runs/{run_id} already exists; use --force to replace it or --id to choose another name")
    old_meta = json.loads((out / "meta.json").read_text(encoding="utf-8")) if (out / "meta.json").exists() else {}
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.js"):
        old.unlink()

    data["id"] = run_id
    data["months"] = months
    (out / "data.js").write_text("VIEWER.addRun(" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ");\n",
                                 encoding="utf-8")
    for m, part in parts.items():
        (out / f"{m}.js").write_text(f"VIEWER.addMonth({json.dumps(run_id)}, {json.dumps(m)}, "
                                     + json.dumps(part, separators=(",", ":")) + ");\n", encoding="utf-8")
    size_mb = sum(f.stat().st_size for f in out.glob("*.js")) / 1e6
    meta = dict(schema=SCHEMA, id=run_id, name=args.name, note=args.note,
                published=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                published_by=git(MODEL_REPO, "config", "user.name") or getpass.getuser(),
                first_day=hours.days[0], last_day=hours.days[-1], n_days=len(hours.days),
                ac_solved=int(status.sum()), ac_total=hours.H, months=months, size_mb=round(size_mb, 1),
                info={k: info.get(k) for k in ("ran_by", "branch", "commit", "commit_message", "uncommitted_files",
                                               "started", "finished", "runtime_min", "power_flow", "linear_solver",
                                               "label", "reconstructed")})
    if data.get("scenario"):
        meta["scenario"] = data["scenario"]
    # model changes for the viewer's filters: from the run's config, else kept from the package
    # being replaced (runs published before configs were saved were tagged by hand)
    features = detect_features(rdir)
    if features is not None:
        features.update(detect_trading_features(rdir))
    if features is None and old_meta.get("features"):
        features = old_meta["features"]
    if features is not None and stage_order(info.get("commit")):
        features["chain"] = stage_order(info.get("commit"))
    if features is not None:
        meta["features"] = features
        print(f"  model changes: {features}")
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    n = write_manifest(runs_repo)
    print(f"  wrote runs/{run_id}/ ({size_mb:.1f} MB, {len(months)} month file(s)); the menu now lists {n} run(s)")

    if args.push:
        git(runs_repo, "add", f"runs/{run_id}", "runs/manifest.js", check=True)
        git(runs_repo, "commit", "-m", f"Publish run: {args.name} ({hours.days[0]} to {hours.days[-1]})", check=True)
        git(runs_repo, "pull", "--rebase", check=True)
        write_manifest(runs_repo)                    # another run may have arrived with the pull
        if git(runs_repo, "status", "--porcelain", "runs/manifest.js"):
            git(runs_repo, "add", "runs/manifest.js", check=True)
            git(runs_repo, "commit", "-m", "Update run list", check=True)
        git(runs_repo, "push", check=True)
        print("  pushed: teammates get it with git pull")
    else:
        print(f"  not pushed. To share it: cd {runs_repo} ; git add runs ; git commit -m \"Publish run\" ; git push")


if __name__ == "__main__":
    main()
