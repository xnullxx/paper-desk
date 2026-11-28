"""Ejemplo de estrategia en Python para Paper Desk: cruce de dos medias exponenciales, solo a favor de la tendencia de
los últimos días. Cópialo a privado/python/ con otro nombre para hacer el tuyo (ver qqqbots/plugins.py)."""

NAME = "Cruce de medias con tendencia (Python)"
DESCRIPTION = ("Compra cuando la EMA rápida cruza por encima de la lenta si el índice está sobre su media de 50 días; "
               "apuesta a la baja en el cruce contrario si está por debajo. Cierra en el cruce opuesto.")
PARAMS = {"rapida": 9, "lenta": 21, "tendencia": 50}
USES = [{"kind": "d_sma", "n": 50}]  # media de 50 días (velas diarias): hay que pedirla para tenerla en ctx


def decide(ctx, i, pos, p):
    if i < 1:
        return None
    fast, slow = ctx.at("ema", i, n=p["rapida"]), ctx.at("ema", i, n=p["lenta"])
    fast0, slow0 = ctx.at("ema", i - 1, n=p["rapida"]), ctx.at("ema", i - 1, n=p["lenta"])
    if None in (fast, slow, fast0, slow0):
        return None
    up = fast0 <= slow0 and fast > slow
    down = fast0 >= slow0 and fast < slow
    if pos:
        if (pos["side"] == "CALL" and down) or (pos["side"] == "PUT" and up):
            return "close", "cruce en contra"
        return None
    trend = ctx.at("d_sma", i, n=p["tendencia"])
    price = ctx.c[i]
    if up and (trend is None or price > trend):
        return "long", "cruce al alza a favor de la tendencia"
    if down and (trend is None or price < trend):
        return "short", "cruce a la baja a favor de la tendencia"
    return None
