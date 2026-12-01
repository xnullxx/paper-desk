"""Panel → investigación: optimizador walk-forward y cartera de bots (tareas en segundo plano).

    GET  /api/v2/research/params/{mode}        números de la estrategia que se pueden optimizar
    POST /api/v2/research/walkforward/{mode}   {params: [i, j], costs, config? | rules?}  -> {job}
    POST /api/v2/research/portfolio            {modes: [...], period, costs}               -> {job}
    GET  /api/v2/jobs/{id}                     estado, progreso y resultado de una tarea
"""
from __future__ import annotations

from fastapi import Body, FastAPI, HTTPException

from . import custom_bots as CB
from . import custom_rules as CR
from . import noise_rules as R
from . import research


def register(app: FastAPI, st) -> None:
    from . import lab
    from .costs import Costs
    from .noise_live import SPECS
    from .web_noise import _sim_data

    def target(mode: str, body: dict):
        """(params, run(valores elegidos o None, params elegidos, inicio, fin, capital), etiqueta, capital, color)."""
        s = st(mode)
        costs = Costs(lab.costs_model(body))
        if mode in SPECS:
            spec = SPECS[mode]
            cfg = R.validate(body.get("config") or R.load(s, spec["config"]).to_dict(), spec["pairs"])
            q, etf, bull, bear = _sim_data(spec, cfg.leverage)
            lab.prepare_costs(costs.model, [bull, bear])
            params = R.param_space(cfg)

            def run(values, sel, a, b, cap):
                c = R.with_values(cfg, sel, values) if values else cfg
                return R.simulate(q, etf, bull, bear, a, b, c, capital=cap, compound=False, costs=costs)
            return params, run, spec["name"], float(s.get_desk().capital), spec["color"], sorted(q)
        bot = CB.get(mode)
        if not bot or bot.get("archived"):
            raise HTTPException(404, "Ese bot no existe")
        rules = CR.validate(body.get("rules") or bot["rules"])
        if rules.get("source") == "webhook":
            raise HTTPException(400, "Este bot recibe señales de TradingView: no se puede simular aquí.")
        q, etf, bull, bear = _sim_data({"und": rules["und"], "pairs": CR.UNDERLYINGS[rules["und"]]["pairs"]}, rules["leverage"])
        dd = CR.daily_data(rules)
        lab.prepare_costs(costs.model, [bull, bear])
        params = CR.param_space(rules)

        def run(values, sel, a, b, cap):
            r = CR.with_values(rules, sel, values) if values else rules
            return CR.simulate(q, etf, r, a, b, capital=cap, compound=False, costs=costs, daily=dd)
        return params, run, bot["name"], float(s.get_desk().capital), bot["color"], sorted(q)

    @app.get("/api/v2/research/params/{mode}")
    def params(mode: str):
        p = target(mode, {})[0]
        return [{"i": i, "label": x["label"], "base": x["base"]} for i, x in enumerate(p)]

    @app.post("/api/v2/research/walkforward/{mode}")
    def walkforward(mode: str, body: dict = Body(...)):
        ps, run, name, cap, _, days = target(mode, body)
        idx = [i for i in (body.get("params") or [0, 1]) if isinstance(i, int) and 0 <= i < len(ps)][:2]
        if not idx:
            raise HTTPException(400, "Esta estrategia no tiene números que optimizar.")
        sel = [ps[i] for i in idx]
        train = int(body.get("train_months") or 24)
        test = int(body.get("test_months") or 6)

        def job(progress):
            return research.walk_forward(lambda vals: run(vals, sel, days[0], days[-1], cap), sel, progress,
                                         train_months=max(6, min(60, train)), test_months=max(1, min(24, test)))
        return {"job": research.start_job(job, f"walk-forward de {name}")}

    @app.post("/api/v2/research/portfolio")
    def portfolio(body: dict = Body(...)):
        modes = [m for m in (body.get("modes") or []) if isinstance(m, str)][:8]
        if not modes:
            raise HTTPException(400, "Elige al menos un bot.")
        targets = [(m, target(m, {"costs": body.get("costs")})) for m in modes]

        def job(progress):
            series = {}
            for i, (m, (ps, run, name, cap, color, days)) in enumerate(targets):
                progress(i / len(targets), f"simulando {name}")
                a, b = lab.period_dates(days, body.get("period"), "3y")
                res = run(None, [], a, b, cap)
                series[name] = {"daily": res["daily"], "capital": cap, "color": color}
            return research.portfolio(series)
        return {"job": research.start_job(job, "cartera")}

    @app.get("/api/v2/jobs/{jid}")
    def job_state(jid: str):
        j = research.get_job(jid)
        if not j:
            raise HTTPException(404, "Esa tarea ya no existe (¿se reinició el programa?).")
        return j
