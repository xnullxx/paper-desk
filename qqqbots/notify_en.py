"""Avisos e informes en inglés. Los mensajes se escriben en español en todo el programa y se traducen justo antes de salir
(Telegram, Discord, correo y push), frase a frase. Lo que no tenga traducción sale en español: nunca se pierde un aviso."""
from __future__ import annotations

import re

from . import config

DAYS = {"lun": "Mon", "mar": "Tue", "mié": "Wed", "jue": "Thu", "vie": "Fri", "sáb": "Sat", "dom": "Sun"}
MONTHS = {"enero": "January", "febrero": "February", "marzo": "March", "abril": "April", "mayo": "May", "junio": "June", "julio": "July",
          "agosto": "August", "septiembre": "September", "octubre": "October", "noviembre": "November", "diciembre": "December"}
PERIOD = {"diaria": "daily", "semanal": "weekly", "mensual": "monthly"}
REASONS = {"cierre del día": "end of day", "stop de pérdida": "stop loss", "objetivo de ganancia": "take profit", "stop que sigue al precio": "trailing stop",
           "tiempo máximo": "time limit", "volvió a la zona": "back in its zone", "cruzó el VWAP": "VWAP cross", "se dio la vuelta": "reversed",
           "regla de cierre": "exit rule", "cierre manual": "manual close", "señal de TradingView": "TradingView signal",
           "stop a precio de compra": "breakeven stop", "venta parcial con ganancia": "partial sale at a profit"}
UNTIL = {"Hoy ya no abre(?:n)? más operaciones": "No more trades today", "Esta semana ya no abre(?:n)? más operaciones": "No more trades this week",
         "Este mes ya no abre(?:n)? más operaciones": "No more trades this month"}


def _r(pat: str, rep) -> tuple:
    return re.compile(pat, re.M), rep


_reasons = "|".join(sorted(map(re.escape, REASONS), key=len, reverse=True))
RULES = [
    _r(r"La actualización a la versión (\S+) no funciona en este ordenador: he vuelto a la (\S+)\.", r"The update to version \1 doesn't work on this computer: I've gone back to \2."),
    _r(r"La versión (\S+) se caía al arrancar: he vuelto a la (\S+)\.", r"Version \1 crashed on start: I've gone back to \2."),
    _r(r"Conectado a la cuenta nueva\.", "Connected to the new account."),
    _r(r"Tu panel de Paper Desk:", "Your Paper Desk panel:"), _r(r"Abre Tailscale en el móvil y entra con tu código de acceso\.", "Open Tailscale on your phone and enter with your access code."),
    _r(r"la orden límite no llegó a entrar", "the limit order didn't fill"),
    _r(r"el stop puesto en Alpaca vendió (\S+) (\S+) a (\S+) con el programa apagado", r"the stop left at Alpaca sold \1 \2 at \3 while the program was off"),
    _r(r"la orden límite vendió (\S+) (\S+) a (\S+) con el programa apagado", r"the limit order sold \1 \2 at \3 while the program was off"),
    _r(r"Alpaca rechazó la orden límite de (\S+)", r"Alpaca rejected the limit order for \1"),
    _r(r"entró una orden límite de (\S+) con otra operación abierta\. Revísalo en Alpaca", r"a limit order for \1 filled with another trade open. Check it at Alpaca"),
    # operaciones
    _r(r"<b>SEÑAL · compraría</b>", "<b>SIGNAL · would buy</b>"), _r(r"<b>SEÑAL · vendería</b>", "<b>SIGNAL · would sell</b>"),
    _r(r"<b>COMPRA</b>", "<b>BOUGHT</b>"), _r(r"<b>VENTA</b>", "<b>SOLD</b>"), _r(r"(?<=</b>) ([\d.]+ \S+) a (~?\$)", r" \1 at \2"), _r(r"^(🔴.*?) a (\$)", r"\1 at \2"), _r(r"(vender|sell</b> \S+) a (~\$)", r"\1 at \2"),
    _r(r"Apuesta a que el índice sube", "Betting the index rises"), _r(r"Apuesta a que el índice baja", "Betting the index falls"),
    _r(r"\b(lun|mar|mié|jue|vie|sáb|dom) (\d+/\d+) · (\S+) \(Nueva York\)", lambda m: f"{DAYS[m[1]]} {m[2]} · {m[3]} (New York)"),
    _r(r"modo solo avisar: no se ha enviado ninguna orden", "alerts-only mode: no order was sent"), _r(r" · modo solo avisar", " · alerts-only mode"), _r(r", virtual (?=[+-]\$)", ", virtual "),
    _r(rf" · ({_reasons})(?= ·|</i>)", lambda m: " · " + REASONS[m[1]]), _r(r"(\d+ (?:h|min)) dentro</i>", r"\1 in</i>"), _r(r"(\d+ min|\d+ h) dentro", r"\1 in"),
    # resumen y estado
    _r(r"</b> hoy: (\d+) operaci(?:ón|ones) ·", r"</b> today: \1 trade(s) ·"), _r(r"Capital para la próxima sesión:", "Capital for the next session:"), _r(r" \(reinvierte\)", " (compounding)"),
    _r(r"<b>Tus bots</b>", "<b>Your bots</b>"), _r(r"⏸ en pausa", "⏸ paused"), _r(r"^(\s+)capital (\$\S+) · hoy ", r"\1capital \2 · today "), _r(r"^(\s+)tiene (\S+ \S+) desde (\$)", r"\1holds \2 from \3"), _r(r"<b>Hoy en total: ", "<b>Today in total: "),
    # comandos
    _r(r"<b>En pausa\.</b> Ningún bot abre operaciones nuevas; las abiertas siguen con sus stops\. /reanudar para volver\.", "<b>Paused.</b> No bot opens new trades; open ones keep their stops. /resume to go back."),
    _r(r"<b>Reanudado\.</b> Los bots pueden volver a abrir operaciones\.", "<b>Resumed.</b> The bots can open trades again."),
    _r(r"Bots en pausa\. Pido vender lo abierto: cada bot te dirá ahora cómo ha quedado\. /reanudar para volver a operar\.", "Bots paused. I'm asking to sell what's open: each bot will tell you how it went. /resume to trade again."),
    _r(r"¿Seguro\? Esto vende ya todo lo abierto y pausa los bots\. Para confirmarlo escribe: <b>/cerrar si</b>", "Are you sure? This sells everything open now and pauses the bots. To confirm, type: <b>/close yes</b>"),
    _r(r"No conozco /(\S+)\. Prueba /ayuda", r"I don't know /\1. Try /help"),
    _r(r"^/estado · Cómo va cada bot hoy", "/status · How each bot is doing today"), _r(r"^/pausa · Ningún bot abre operaciones nuevas", "/pause · No bot opens new trades"),
    _r(r"^/reanudar · Los bots vuelven a abrir operaciones", "/resume · The bots open trades again"), _r(r"^/cerrar · Vender ya todo lo abierto y pausar \(pide confirmación\)", "/close · Sell everything open now and pause (asks to confirm)"), _r(r"^/ayuda · Lista de comandos", "/help · List of commands"),
    _r(r"</b>: no tenía ninguna posición abierta", "</b>: it had no open position"), _r(r"(🧯 <b>.*</b>): vendido", r"\1: sold"), _r(r"el mercado está cerrado: no se ha podido vender nada", "the market is closed: nothing could be sold"), _r(r"la venta no ha entrado: míralo en Alpaca", "the sale didn't go through: check it in Alpaca"),
    _r(r"en marcha \(cuenta paper\)\. Escribe /ayuda para ver los comandos\.", "running (paper account). Type /help to see the commands."),
    _r(r"conectado\. Aquí llegarán las operaciones, los avisos y el resumen del día\. Escribe /ayuda para ver los comandos\.", "connected. Trades, alerts and the daily summary will arrive here. Type /help to see the commands."),
    _r(r"Mensaje de prueba desde el panel: Telegram funciona\.", "Test message from the panel: Telegram works."), _r(r"A partir de ahora te llegarán aquí los avisos importantes.*", "From now on the important alerts will arrive here."), _r(r"Mensaje de prueba de Paper Desk: los avisos push funcionan\.", "Paper Desk test message: push alerts work."), _r(r"correo conectado", "email connected"),
    # resumen del día
    _r(r"<b>Resumen de hoy: lo que hizo y lo que se esperaba</b>", "<b>Today's summary: what it did and what was expected</b>"), _r(r"</b>: real (\S+ \$) \((\d+) op\.\) · simulado (\S+ \$) \((\d+) op\.\)", r"</b>: real \1 (\2 tr.) · simulated \3 (\4 tr.)"), _r(r"</b>: sin informe \(", "</b>: no report ("),
    _r(r"Misma operación: ", "Same trade: "), _r(r"entró un (\S+) % más caro", r"entered \1 % more expensive"), _r(r"entró un (\S+) % más barato", r"entered \1 % cheaper"), _r(r"vendió un (\S+) % más caro", r"sold \1 % higher"), _r(r"vendió un (\S+) % más barato", r"sold \1 % lower"),
    _r(rf"salió por ({_reasons}) y la simulación por ({_reasons})", lambda m: f"exited on {REASONS[m[1]]} and the simulation on {REASONS[m[2]]}"), _r(r"(?<=%) y (?=(?:exited|sold|entered))", " and "),
    _r(r"La simulación compró (\S+) a las (\S+) y el bot no tiene ninguna decisión apuntada a esa hora: el programa no estaba en marcha o no le llegaron velas\.", r"The simulation bought \1 at \2 and the bot has no decision recorded then: the program wasn't running or got no candles."),
    _r(r"La simulación compró (\S+) a las (\S+) y el bot no", r"The simulation bought \1 at \2 and the bot didn't"), _r(r"El bot compró (\S+) a las (\S+) y lo cerraste a mano\.", r"The bot bought \1 at \2 and you closed it by hand."),
    _r(r"El bot compró (\S+) a las (\S+) y la simulación no: .*", r"The bot bought \1 at \2 and the simulation didn't: that minute's live price isn't identical to the historical one."),
    _r(r"El bot compró (\S+) y la simulación (\S+): a esa hora el precio en directo y el histórico cayeron en lados distintos\.", r"The bot bought \1 and the simulation \2: at that time the live and historical prices fell on different sides."),
    _r(r": el bot estaba en pausa\.", ": the bot was paused."), _r(r": la orden no entró: el precio se movió antes\.", ": the order didn't fill: the price moved first."), _r(r": no había cotización en ese momento\.", ": there was no quote then."), _r(r": Alpaca rechazó la orden\.", ": Alpaca rejected the order."),
    _r(r": estaba demasiado cerca del cierre\.", ": it was too close to the close."), _r(r": ya tenía otra operación\.", ": it already had another trade."), _r(r": le faltaban días de historia\.", ": it lacked days of history."), _r(r": su capital no llegaba a la orden mínima\.", ": its capital was below the minimum order."),
    _r(r": había saltado un límite de pérdida\.", ": a loss limit had been hit."), _r(r": se habría pasado del dinero máximo invertido\.", ": it would have exceeded the maximum invested."), _r(r": con los precios en directo estaba dentro de su zona\.", ": with live prices it was inside its zone."), _r(r": con los precios en directo no se cumplían las reglas\.", ": with live prices the rules weren't met."), _r(r": esperaba un retroceso que no llegó\.", ": it was waiting for a pullback that didn't come."),
    # informes
    _r(r"<b>Informe semanal</b>", "<b>Weekly report</b>"), _r(r"<b>Informe mensual</b>", "<b>Monthly report</b>"), _r(r"semana del (\d+/\d+) al (\d+/\d+)", r"week of \1 to \2"), _r(r"· (" + "|".join(MONTHS) + r") de (\d{4})", lambda m: f"· {MONTHS[m[1]]} {m[2]}"),
    _r(r"</b>: sin operaciones", "</b>: no trades"), _r(r"% del capital\)", "% of capital)"), _r(r"(\d+) operaciones · (\d+) % ganadoras · mejor (\S+) · peor (\S+)", r"\1 trades · \2 % winners · best \3 · worst \4"), _r(r"(\d+) señales en modo solo avisar \(sin dinero\)", r"\1 alerts-only signals (no money)"), _r(r"</b> en (\d+) operaciones", r"</b> in \1 trades"),
    # avisos
    _r(r": error \(los demás bots siguen\): ", ": error (the other bots keep going): "), _r(r": abre una apuesta repetida\. (.+) ya tiene (\S+) y es la misma apuesta \(el mismo mercado\): si va mal, pierden los dos a la vez\.", r": opens a repeated bet. \1 already holds \2 and it's the same bet (the same market): if it goes wrong, both lose at once."),
    _r(r": abre una apuesta repetida\. (.+) ya tiene (\S+) y es la misma apuesta \((\S+) y (\S+) se mueven casi igual\): si va mal, pierden los dos a la vez\.", r": opens a repeated bet. \1 already holds \2 and it's the same bet (\3 and \4 move almost the same): if it goes wrong, both lose at once."),
    _r(r"Límite de pérdida (diaria|semanal|mensual) de la cuenta alcanzado \((\S+) \$; máximo (\S+) \$\): vendo todo lo abierto y pauso todos los bots\. (.+?); después, reactívalos en Ajustes o con /reanudar\.", lambda m: f"Account {PERIOD[m[1]]} loss limit reached ({m[2]} $; maximum {m[3]} $): selling everything open and pausing all bots. {_until(m[4])}; after that, turn them back on in Settings or with /resume."),
    _r(r": límite de pérdida (diaria|semanal|mensual) alcanzado \((\S+) \$; máximo (\S+) \$\): vendo lo que tenga y lo pauso\. Los demás bots siguen\. (.+?)\.$", lambda m: f": {PERIOD[m[1]]} loss limit reached ({m[2]} $; maximum {m[3]} $): selling what it holds and pausing it. The other bots keep going. {_until(m[4])}."),
    _r(r": lo pauso porque se aleja de su simulación\. En los últimos (\d+) días con operaciones lleva (\S+) \$ y la simulación (\S+) \$ \((\S+) % del capital; máximo (\S+) %\)\. Mira el resumen de cada día en Historial antes de reactivarlo\.", r": pausing it because it drifts from its simulation. Over the last \1 days with trades it made \2 $ and the simulation \3 $ (\4 % of capital; maximum \5 %). Check the day-by-day summary in History before turning it back on."),
    _r(r"No cuadra la posición de (\S+): en Alpaca hay (\S+) y los bots suman (\S+)\. Revísalo en Alpaca\.", r"Position mismatch on \1: Alpaca has \2 and the bots add up to \3. Check it in Alpaca."), _r(r"Las posiciones vuelven a cuadrar con Alpaca\.", "Positions match Alpaca again."),
    _r(r": no cuadra la posición de (\S+): en Alpaca hay (\S+) y el bot cree que (\S+)\. Revísalo en Alpaca\.", r": position mismatch on \1: Alpaca has \2 and the bot thinks \3. Check it in Alpaca."),
    _r(r"Recuperado: el programa vuelve a funcionar con normalidad\.", "Recovered: the program is working normally again."), _r(r"(\d+) errores seguidos en el programa \(¿Alpaca\?\)\. Último: ", r"\1 errors in a row in the program (Alpaca?). Latest: "),
    _r(r"No llegan velas nuevas desde hace (\d+) min \(última: (\S+) Nueva York\)\.", r"No new candles for \1 min (last: \2 New York)."), _r(r"Todavía no hay velas de hoy \((\d+) min después de la apertura\)\.", r"No candles yet today (\1 min after the open)."), _r(r"Las velas vuelven a llegar\.", "Candles are arriving again."),
    _r(r"Al arrancar: cancelé (\d+) orden\(es\) que habían quedado abiertas\.", r"On startup: cancelled \1 order(s) that had been left open."), _r(r"Conectado a la cuenta de Alpaca nueva\.", "Connected to the new Alpaca account."), _r(r"No pude hacer la copia de seguridad diaria: ", "The daily backup failed: "),
    _r(r": (\S+) (\S+) del (\S+) siguen en Alpaca\. Revísalo\.", r": \1 \2 from \3 are still in Alpaca. Check it."), _r(r": Alpaca rechazó la compra de (\S+) \(", r": Alpaca rejected the purchase of \1 ("), _r(rf": no pude vender (\S+) (\S+) \(({_reasons})\)\. Lo vuelvo a intentar\.", lambda m: f": couldn't sell {m[1]} {m[2]} ({REASONS[m[3]]}). Trying again."),
    _r(r": Alpaca no aceptó la orden de stop \((.*)\)\. El programa sigue vigilando el stop\.", r": Alpaca didn't accept the stop order (\1). The program keeps watching the stop."),
    _r(r"La vela diaria de (\S+) \((\S+)\) no coincide con la sesión de 9:30 a 16:00 \((\S+)\)\. Los bots con reglas de días anteriores pueden decidir distinto que en la simulación\.", r"The daily candle of \1 (\2) doesn't match the 9:30 to 16:00 session (\3). Bots with rules on previous days may decide differently from the simulation."),
    _r(r"Paper Desk se cerró con un error \(código (\S+)\)\. Lo vuelvo a arrancar en (\d+) s \(reinicio nº (\d+)\)\.", r"Paper Desk closed with an error (code \1). Restarting it in \2 s (restart no. \3)."), _r(r"Paper Desk no da señales de vida desde hace (\d+) min\. Lo vuelvo a arrancar en (\d+) s \(reinicio nº (\d+)\)\.", r"Paper Desk has been unresponsive for \1 min. Restarting it in \2 s (restart no. \3)."),
]
COMMANDS = [("status", "How each bot is doing today"), ("pause", "No bot opens new trades"), ("resume", "The bots open trades again"),
            ("close", "Sell everything open now and pause (asks to confirm)"), ("help", "List of commands")]
ALIASES = {"status": "estado", "pause": "pausa", "resume": "reanudar", "close": "cerrar", "help": "ayuda"}


def _until(s: str) -> str:
    for k, v in UNTIL.items():
        if re.fullmatch(k, s):
            return v
    return s


def english() -> bool:
    return config.NOTIFY_LANG == "en"


def translate(text: str) -> str:
    for rx, rep in RULES:
        text = rx.sub(rep, text)
    return text


def out(text: str) -> str:
    """El mensaje tal como sale: en el idioma elegido."""
    return translate(text) if english() else text
