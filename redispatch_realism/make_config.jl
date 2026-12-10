# Write the config for a redispatch-realism run on top of an existing run's
# market results (standalone redispatch, [redispatch] from_saved = "BAL").
#
#     julia redispatch_realism/make_config.jl <out.toml> [--source <config of the source run>]
#                                             [--n1 on] [--bids <bids.toml>] [--no-realism]
#                                             [--ac-check] [--no-zones] [--hydro-budget]
#                                             [--res-mvar <total Mvar>] [--dedup-ab] [--sync-q <frac>]
#                                             [--no-rt-zones] [--sync-reserve] [--down-only] [--biomass-down] [--unit-req] [--rt-reserve-e2] [--rt-markup]
#                                             [--uprate <csv of line_id,factor>] [--offers <csv>] [--sweep-a]
#
# The redispatch has to run with the market-side settings of the run whose
# schedules it reads (e.g. a GAS=on run frees coal and takes the islands out),
# so the source run's config (its config_redispatch.toml or config_used.toml) is
# laid over this branch's config.toml — the branch supplies the new keys the
# source config predates — and then the redispatch-realism switches are set:
#   RD2 loss_share 0.0101 · RD3 q_requires_online · RD4 renewable_power_factor 0.98
#   (RD 413/2014 art. 7 e) and Annex III: 0.98 inductive to 0.98 capacitive; was 1.0 until 22 Oct)
#   RD9 startups · RD5 mustrun · RD7 reserve · RD8 phase1 · RD10/11 objective "ree"
#   with the fitted bids from bids_fitted.csv (up, net of start-ups, RD10b, I90 Jan–Jun 2024: CCGT
#   0.451, coal 0.403; storage 0.59, full year; down: phase II's accepted prices / p_DA, I90 Jan–Jun,
#   down_refund = "bid_da", RD12; pumped storage kept out until phase I has a state of charge), tie-break 5
#   generator-bus voltage band 0.975–1.05 pu, and REE's band per voltage level at generator
#   buses (P.O. 1.4: 400 kV 0.975–1.05, 220 kV 0.932–1.114)
# --n1 on adds RD6 (preventive N-1 in phase I) with P.O. 1.1's rules: one circuit or
# transformer per outage (n1_outage = "element") and seasonal post-outage limits
# (RD6b).  --in-chain runs phase I inside the market chain (needs the markets, so
# from_saved = "").  --ac-check adds step C (AC voltage check of every hour in phase I, with
# RD5's zones there); --no-zones turns RD5 off, in real time and in the AC check (the voltage
# need then comes from the grid alone); --hydro-budget adds RD13 (no extra hydro energy per
# unit and day); --res-mvar X adds X Mvar of capacitive connection networks at the
# wind/solar buses ([reactors].res_connection_mvar, a sensitivity); --dedup-ab counts the a/b
# duplicate rows of Data/lines.csv once ([network].dedup_ab_lines); --sync-q F limits synchronous
# units to |Q| ≤ F × installed MW ([generators].sync_q_frac; P.O. 7.4: 0.15).  The local week runs: C4 = --ac-check --hydro-budget,
# C2b = --ac-check --no-zones --hydro-budget.  Written with TOML.print: comments are not kept.
using TOML

const REPO = normpath(joinpath(@__DIR__, ".."))

"Lay `src` over `base` (recursively for tables; other values, arrays included, replaced)."
function overlay!(base::AbstractDict, src::AbstractDict)
    for (k, v) in src
        if v isa AbstractDict && get(base, k, nothing) isa AbstractDict
            overlay!(base[k], v)
        else
            base[k] = v
        end
    end
    return base
end

function set!(cfg, path::String, value)
    keys = split(path, ".")
    t = cfg
    for k in keys[1:end-1]
        t = get!(t, String(k), Dict{String,Any}())
    end
    t[String(keys[end])] = value
end

# Mark-ups per fuel:technology from bids_fitted.csv: up (RD10, REE's 2024 phase I prices) and
# down (RD12, phase II's down bids as a share of the day-ahead price, fit_phase2_bids.py).
const BIDS = let rows = Dict{String,Any}[]
    lines = readlines(joinpath(@__DIR__, "bids_fitted.csv"))
    for l in lines[2:end]
        f, t, u, d = split(strip(l), ",")
        push!(rows, Dict("type" => "$f:$t", "up_markup" => parse(Float64, u), "down_markup" => parse(Float64, d)))
    end
    rows
end

function main(args)
    isempty(args) && (println(read(@__FILE__, String)[1:1200]); return)
    out = args[1]
    opt(name) = (i = findfirst(==(name), args); i === nothing ? nothing : args[i + 1])
    cfg = TOML.parsefile(joinpath(REPO, "config.toml"))
    src = opt("--source")
    src === nothing || overlay!(cfg, TOML.parsefile(src))
    set!(cfg, "redispatch.enabled", true)
    set!(cfg, "redispatch.from_saved", "BAL")
    set!(cfg, "redispatch.only", "")
    if !("--no-realism" in args)
        # Each run's own AC loss share (losses ÷ unscaled redispatch load, solved hours of the final runs y24rule,
        # y35tri_act, y35necp_act; code review 29 Nov 2026, C7/C8). Demand of both years is taken as busbar demand
        # that already holds the losses (2024: OMIE, Orden ITC/3353/2010; 2035: assumption, EMPIRE's period-1
        # demand 232.6 TWh = REE's busbar demand). Was 0.0101 for every run (the December 2024 share on an older grid).
        lbl = String(get(get(cfg, "scenario", Dict()), "label", "2024"))
        set!(cfg, "redispatch.loss_share", Dict("2024" => 0.0222, "Trinity" => 0.0187, "NECPEssentials" => 0.0275)[lbl])
        set!(cfg, "redispatch.q_requires_online", true)
        set!(cfg, "redispatch.objective", "ree")
        set!(cfg, "redispatch.power_flow", "AC")
        set!(cfg, "redispatch.water_value", "constant")
        set!(cfg, "generators.renewable_power_factor", 0.98)
        set!(cfg, "network.gen_bus_vmin", 0.975)
        set!(cfg, "network.gen_bus_vmax", 1.05)
        set!(cfg, "network.voltage_limits_by_kv", Dict("400" => [0.975, 1.05], "220" => [0.932, 1.114]))
        set!(cfg, "network.voltage_limits_scope", "generator")
        for t in ("startups", "mustrun", "reserve", "phase1")
            set!(cfg, "redispatch.$t.enabled", true)
        end
        set!(cfg, "redispatch.startups.candidate_min_mw", 100.0)
        set!(cfg, "redispatch.bids.tie_break_eur_mwh", 5.0)
        set!(cfg, "redispatch.bids.by_type", BIDS)
        set!(cfg, "redispatch.bids.down_refund", "bid_da")      # RD12: phase II's down bids
        set!(cfg, "redispatch.phase1.ramp_limits", true)        # the markets' ramp limits in phase I too
        set!(cfg, "redispatch.islands_load_to_link", true)      # Balearic load held to the HVDC link
        set!(cfg, "redispatch.unit_bus_override", "redispatch_realism/data/unit_bus_override.csv")  # REE connection voltages
        set!(cfg, "redispatch.junction_rating_mw", 2000.0)      # 220/225 kV label junctions (PyPSA-Eur convention)
        set!(cfg, "redispatch.startups.min_load_1x1", 0.39)     # REE's started CCGTs, I90 Jan-Jun 2024 median
        set!(cfg, "redispatch.startups.min_load_2x1", 0.18)
        # AC stages: an off CCGT/coal unit gives 0 MW unless started, a running one stays at or above its minimum load
        # (su_apply_min_load!; 5 Nov 2026, after off CCGTs ran at 4-20 % of capacity without a start in real time)
        set!(cfg, "redispatch.startups.enforce_min_load", true)
        set!(cfg, "redispatch.phase1.n1", opt("--n1") == "on")
        if opt("--n1") == "on"
            set!(cfg, "redispatch.phase1.n1_outage", "element")
            set!(cfg, "redispatch.phase1.n1_seasonal_ratings", true)
        end
        if "--in-chain" in args
            set!(cfg, "redispatch.phase1.in_chain", true)
            set!(cfg, "redispatch.from_saved", "")
            # REE's security limits on phase I's changes in ID2–BAL (off only with --no-security-limits)
            set!(cfg, "redispatch.phase1.security_limits", !("--no-security-limits" in args))
            # ... and in real time (off with --no-rt-limits)
            set!(cfg, "redispatch.phase1.security_limits_rt", !("--no-security-limits" in args) && !("--no-rt-limits" in args))
        end
        if "--ac-check" in args                                 # step C
            set!(cfg, "redispatch.phase1.ac_check", true)
            set!(cfg, "redispatch.phase1.ac_check_zones", !("--no-zones" in args))
        end
        "--no-zones" in args && set!(cfg, "redispatch.mustrun.enabled", false)
        # --zone-rule: RD5's zone needs from the zone rule and the run's own DA demand, not REE's 2024 hours (9 Nov 2026;
        # the 2024 rule runs and 2035). Fitted Jan-Jun 2024 on the model's demand: Jul-Dec r = 0.71, 7.1 vs 6.9 units/h
        if "--zone-rule" in args
            set!(cfg, "redispatch.mustrun.rule_file", "redispatch_realism/data/zone_need_rule_model_load.csv")
            set!(cfg, "redispatch.mustrun.rule_p_min", 0.4)
        end
        "--no-rt-zones" in args && set!(cfg, "redispatch.mustrun.realtime", false)   # zones in phase I only
        if "--down-only" in args                                # may turn down; nuclear also up (5 Nov 2026: REE raised
            set!(cfg, "redispatch.down_only", ["CHP", "CHP_Waste"])            # 3.0 TWh of nuclear in 2024's phase I, I90)
            set!(cfg, "redispatch.both_ways", ["Nuclear"])
        end
        # --biomass-down (2035): biomass may also be turned down in the redispatch, to down_only_min_frac of
        # installed. P.O. 3.2 §6.1 (CNMC resolution 2024) reduces programmes for technical constraints by
        # contribution factor and, among equal ones, ranks "instalaciones renovables gestionables" (RD 413/2014
        # annex XV: biomass) third, after conventional units and high-efficiency CHP. NECP puts its biomass
        # growth (493 -> 5,114 MW) on the 11 existing plants (50 MW Sogama -> 407 MW, Ence Puertollano -> 880 MW
        # behind 786 MW), and frozen they made phase I infeasible on ~75 % of NECP days (IIS, 23 Sep 2024).
        if "--biomass-down" in args
            d = String.(get(get(cfg, "redispatch", Dict()), "down_only", String[]))
            "Biomass" in d || push!(d, "Biomass")
            set!(cfg, "redispatch.down_only", d)
        end
        "--unit-req" in args && set!(cfg, "redispatch.phase1.unit_requirement_file",                   # fix 2
                                     "redispatch_realism/data/phase1_unit_requirement.csv")
        if "--sync-reserve" in args || "--sync-reserve-hours" in args   # E1 tertiary held by synchronised units only
            set!(cfg, "redispatch.reserve.tertiary", true)
            set!(cfg, "redispatch.reserve.offline_hydro_counts", false)
            # -hours: a running unit's whole headroom counts (reserve for the coming hours, which is why
            # REE starts CCGTs for it), not only what it reaches in 15 minutes
            "--sync-reserve-hours" in args && set!(cfg, "redispatch.reserve.tertiary_ramp15", false)
        end
        if "--rt-reserve-e2" in args                            # step E2: real-time reserve, best-effort rule (5 Nov)
            set!(cfg, "redispatch.reserve.rule", "e2")
            set!(cfg, "redispatch.reserve.tertiary", false)
            # --rt-reserve-po15: the requirement from P.O. 1.5's terms instead of REE's 2024 series (runs without it,
            # 2035; build_rt_reserve_formula.py, 9 Nov): Jul-Dec 2024 size 0.99x, hourly r 0.36 (FAILED the 0.50 mark:
            # the forecast-gap part's timing is REE's forecast noise, r 0.25; mFRR r 0.96)
            "--rt-reserve-po15" in args && set!(cfg, "redispatch.reserve.e2_requirement", "po15")
            # fix A (10 Nov): a unit is started for reserve only if its bus can export its minimum load (on from now)
            set!(cfg, "redispatch.reserve.e2_deliverable", !("--rt-undeliverable" in args))
        end
        "--dedup-ab" in args && set!(cfg, "network.dedup_ab_lines", true)   # a/b duplicate lines once
        up = opt("--uprate")                                    # thermal uprate of listed lines/transformers
        up === nothing || set!(cfg, "redispatch.extra_line_scale_file", up)   # (absolute fraction of nominal)
        # step 7 (a): the plant-connection sweep's corrections (19 + Sagunto, Arrubal at 400 kV); off by default
        "--sweep-a" in args && set!(cfg, "redispatch.unit_bus_override", "redispatch_realism/data/unit_bus_override_sweep.csv")
        of = opt("--offers")                                    # step 4: phase II from REE's buy-back offers
        of === nothing || set!(cfg, "redispatch.bids.offers_file", of)        # (build_phase2_offers.py)
        if "--rt-markup" in args                                # F2: real time's own up mark-ups (data/rt_bids.csv,
            # fit_rt_upmarkup.py: CCGT 1.387, REE real-time I90). Tested 6 Nov, NOT adopted: it overshoots REE's
            # real-time cost per MWh by 28-45 % because the model's day-ahead price is too low (README, F2)
            rows = Dict{String,Any}[]
            for l in readlines(joinpath(@__DIR__, "data", "rt_bids.csv"))[2:end]
                f, t, u = split(strip(l), ",")
                push!(rows, Dict("type" => "$f:$t", "up_markup" => parse(Float64, u)))
            end
            set!(cfg, "redispatch.bids.rt_by_type", rows)
        end
        orl = opt("--offer-rule")                               # runs without REE's offers (2035): the rule
        orl === nothing || set!(cfg, "redispatch.bids.offers_rule", orl)       # (build_offer_rule.py)
        # --p1-time-limit S: phase I's MIP time limit in s (default 600). 2035 Trinity 8 Jan 2024 passed 600 s with no
        # solution on a busy node (378 s on a quiet PC), which left the day without phase I and shed 15 GWh in real time
        tl = opt("--p1-time-limit")
        tl === nothing || set!(cfg, "redispatch.phase1.time_limit_s", parse(Float64, tl))
        # --ntc-only: compute the weeks' hourly NTC cache (hourly_ntc.csv) and stop (run_market_chain.jl NTC_ONLY);
        # the year runner's NTC_ONLY=1 uses it to precompute every week in parallel (11 Nov 2026)
        "--ntc-only" in args && set!(cfg, "weeks.ntc.only", true)
        sq = opt("--sync-q")                                    # synchronous reactive band (P.O. 7.4: 0.15)
        sq === nothing || set!(cfg, "generators.sync_q_frac", parse(Float64, sq))
        r = opt("--res-mvar")                                   # renewables' connection networks
        r === nothing || set!(cfg, "reactors.res_connection_mvar", parse(Float64, r))
        if "--hydro-budget" in args                             # RD13
            set!(cfg, "redispatch.hydro_budget.enabled", true)
            set!(cfg, "redispatch.hydro_budget.tolerance_mwh", 0.0)
        end
    end
    b = opt("--bids")
    b === nothing || overlay!(cfg, TOML.parsefile(b))
    mkpath(dirname(abspath(out)))
    open(out, "w") do io
        println(io, "# Written by redispatch_realism/make_config.jl from config.toml",
                src === nothing ? "" : " + $src", "; comments are not kept.")
        TOML.print(io, cfg; sorted = true)
    end
    println("wrote $out")
end

main(ARGS)
