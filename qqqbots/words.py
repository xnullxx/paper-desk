"""Crear un bot escribiendo lo que tiene que hacer (español o inglés). Todo en este ordenador, sin servicios de IA: busca
frases conocidas, dice qué ha entendido y qué no, y devuelve reglas normales que se pueden revisar y cambiar.

    parse("Compra el Nasdaq cuando el RSI baje de 30 y cierra cuando suba de 55, con un stop del 3 %")
"""
from __future__ import annotations

import copy
import re
import unicodedata

from . import custom_rules as CR
from . import noise_rules as R

NUMS = {"uno": 1, "una": 1, "un": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "quince": 15,
        "veinte": 20, "treinta": 30, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30}
MARKETS = [  # (expresión, símbolo); las más concretas antes
    (r"nasdaq(?:[- ]?100)?|qqq|tqqq", "QQQ"), (r"s&p(?: ?500)?|sp ?500|\bspy\b|spxl", "SPY"), (r"russell(?: ?2000)?|small caps?|\biwm\b", "IWM"), (r"dow(?: jones)?|\bdia\b(?! \d)", "DIA"),
    (r"semiconductor(?:es|s)?|\bchips\b|\bsoxx\b|\bsoxl\b", "SOXX"), (r"sector tecnologico|tecnologicas|\bxlk\b|tech sector", "XLK"), (r"financier[ao]s|bancos|\bxlf\b|financials", "XLF"),
    (r"energia|petroleras|\bxle\b|energy", "XLE"), (r"biotec\w*|biotech|\bxbi\b", "XBI"), (r"\bchina\b|\bfxi\b", "FXI"), (r"\boro\b|\bgold\b|\bgld\b", "GLD"), (r"\bbonos\b|\bbonds\b|treasur\w+|\btlt\b", "TLT"),
    (r"nvidia|\bnvda\b", "NVDA"), (r"tesla|\btsla\b", "TSLA"), (r"\bapple\b|\baapl\b", "AAPL"), (r"microsoft|\bmsft\b", "MSFT"), (r"amazon|\bamzn\b", "AMZN"), (r"\bmeta\b|facebook", "META"),
    (r"google|alphabet|\bgoogl?\b", "GOOGL"), (r"\bamd\b", "AMD"), (r"bitcoin|\bbtc\b", "BTC/USD"), (r"\bether(?:eum)?\b|\beth\b", "ETH/USD")]
DAYS = {"lunes": 1, "martes": 2, "miercoles": 3, "jueves": 4, "viernes": 5, "mondays?": 1, "tuesdays?": 2, "wednesdays?": 3, "thursdays?": 4, "fridays?": 5}
DAYS_RE = "|".join(DAYS)
MIRROR = {"zone_high": "zone_low", "or_high": "or_low", "bb_upper": "bb_lower", "pd_high": "pd_low", "nd_high": "nd_low", "day_high": "day_low", "pre_high": "pre_low"}
MIRROR.update({v: k for k, v in list(MIRROR.items())})
FLIP = {">": "<", "<": ">", ">=": "<=", "<=": ">=", "crosses_above": "crosses_below", "crosses_below": "crosses_above"}
N = r"(\d+(?:\.\d+)?)"
STOP_WORDS = set("""a al algo ahora ante aqui bot con como cosa cual cuando de del desde donde e el ella en entonces entre es esa ese eso esta este esto estar estrategia haga hazme hacer haya hay
 la las le lo los mas me mi mis mercado mucho muy no nos o para pero por porque pues que quiero regla reglas se sea ser si sin sobre solo su sus tal tambien te tiene tengan todo todos tu un una uno unos y ya
 the a an and or of to in on at is it its be by for from i want my me with when if then that this please bot strategy rule rules market trade trading operacion operaciones opera opere operar posicion position dia day
 etf indice index precio price hora compra venta crea crear create make un bot que opere usando use usa utiliza cada vez siempre siga sigue favor gracias nueva york new york vale ok tarde manana""".split())


class Words:
    def __init__(self, text: str):
        self.raw = text
        self.t = normalize(text)
        self.ok: list[str] = []
        self.notes: list[str] = []
        self.r = CR.default_rules()
        self.given: set[str] = set()
        self.extra: dict = {}

    def take(self, pattern: str, fn, text=None, many: bool = False) -> bool:
        """Busca `pattern`; si fn(m) no devuelve False, lo da por entendido y lo borra del texto."""
        hit, pos = False, 0
        while True:
            m = re.search(pattern, self.t[pos:] if pos else self.t)
            if not m:
                return hit
            a, b = m.start() + pos, m.end() + pos
            if fn(m) is False:
                pos = b
            else:
                hit = True
                if text:
                    s = text(m) if callable(text) else text
                    if s and s not in self.ok:
                        self.ok.append(s)
                self.t = self.t[:a] + " § " + self.t[b:]
                pos = 0
            if not many and hit:
                return hit


def normalize(s: str) -> str:
    s = str(s).lower().replace("’", "'").replace("“", '"').replace("”", '"').replace("×", "x")
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    s = re.sub(r"(\d),(\d)", r"\1.\2", s)
    s = re.sub(r"(\d)\s*(?:por ?ciento|percent|per cent)\b", r"\1 %", s)
    s = re.sub(r"\bmedia hora\b|\bhalf an hour\b", "30 minutos", s)
    s = re.sub(r"\b(?:una|1) hora y media\b", "90 minutos", s)
    s = re.sub(r"\b(" + "|".join(NUMS) + r")(?= (?:%|minutos?|min|horas?|dias?|sesiones|noches|veces|velas|operaciones?|minutes?|hours?|days?|trades?|times|nights?|compras?))", lambda m: str(NUMS[m[1]]), s)
    s = re.sub(r"(\d+(?:\.\d+)?) ?(?:horas?|hours?|h)\b", lambda m: f"{float(m[1]) * 60:g} minutos", s)
    s = re.sub(r"[\s]+", " ", s)
    return " " + s.strip() + " "


def hhmm(s: str) -> str | None:
    m = re.fullmatch(r"(\d{1,2})(?::?(\d{2}))?", s.strip())
    if not m:
        return None
    h, mi = int(m[1]), int(m[2] or 0)
    if h < 9:
        h += 12  # "3:30" es por la tarde
    t = f"{h:02d}:{mi:02d}"
    return t if mi < 60 and "09:30" <= t <= "16:00" else None


HH = r"(\d{1,2}(?::\d{2})?)"


# ============================================================================= ajustes que no son condiciones

def settings(w: Words) -> None:
    r, p, li = w.r, w.r["protect"], w.r["limits"]

    def pct(d, key, lo, hi):
        def f(m):
            v = next((float(x) for x in m.groups() if x), None)
            if v is None or not lo <= v / 100 <= hi:
                return False
            d[key] = round(v / 100, 4)
            w.given.add(key)
        return f
    a = r"(?: de perdidas?)?(?:,| (?:del?|al|a|en|of|at|el|un|una|the|a))*"
    # ---- avisar / dinero
    w.take(r"\bsolo (?:me )?avis\w+(?: (?:sin operar|y no oper\w+))?|\balerts? only\b|\bsin operar\b", lambda m: w.extra.update(signals_only=True), "Solo avisa, no opera")
    w.take(r"(?:\bcon|\bcapital(?: de| of)?|\bwith|\binvirtiendo)(?: un capital de)? (?:\$ ?)?(\d[\d.]*) ?(?:\$|dolares|dollars|usd)", lambda m: w.extra.update(capital=float(m[1])), lambda m: f"Capital: ${m[1]}")
    # ---- no operar ciertos días
    def skip(m):
        frag, got = m[0], []
        for key, rx, name in (("skip_fomc", r"\bfed\b|fomc|reserva federal", "días de la Fed"), ("skip_cpi", r"\bipc\b|\bcpi\b|inflacion|inflation", "días del IPC"),
                              ("skip_nfp", r"\bempleo\b|\bnfp\b|nominas|jobs report|payrolls", "días del informe de empleo"), ("skip_earnings", r"resultados|earnings", "días de resultados")):
            if re.search(rx, frag):
                r["filters"][key] = True
                got.append(name)
        for rx, n in DAYS.items():
            if re.search(rf"\b(?:{rx})\b", frag):
                w.extra.setdefault("not_days", set()).add(n)
                got.append(f"los {['lunes', 'martes', 'miércoles', 'jueves', 'viernes'][n - 1]}")
        if not got:
            return False
        w.ok.append("No opera " + ", ".join(got))
    keys = r"fed|fomc|reserva federal|ipc|cpi|inflacion|inflation|empleo|nfp|nominas|jobs report|payrolls|resultados|earnings|" + DAYS_RE
    w.take(rf"\b(?:no (?:oper|abr|compr|entr|trad)\w*|no\b(?= (?:los|el|en) (?:dias?|lunes|martes|miercoles|jueves|viernes))|evit\w+|salt\w+|excepto|menos(?= los)|don'?t trade|do not trade|skip|avoid|except)\b[^.;§]*?\b(?:{keys})\b(?:(?:,| y| ni| o| and| or| nor)+(?: (?:los|el|la|las|de|del|en|on|the|dias?|days?))* (?:{keys})\b)*(?: days?)?", skip, many=True)

    def only(m):
        ns = {n for rx, n in DAYS.items() if re.search(rf"\b(?:{rx})\b", m[0])}
        w.extra["only_days"] = ns
        w.ok.append("Solo opera " + ", ".join(["lunes", "martes", "miércoles", "jueves", "viernes"][n - 1] for n in sorted(ns)))
    w.take(rf"\b(?:solo|unicamente|only)(?: (?:oper\w+|trade))?(?: (?:los|on))? (?:{DAYS_RE})\b(?:(?:,| y| and)+(?: (?:los|on))? (?:{DAYS_RE})\b)*", only)
    # ---- de un día para otro
    w.take(r"\b(?:no|nunca|never|don'?t) (?:mant\w+|aguant\w+|dej\w+|hold)\b[^.;,§]*(?:un dia para otro|de noche|por la noche|overnight)|\bsin (?:mantener|dejar)[^.;,§]*(?:un dia para otro|de noche|overnight)", lambda m: p.update(overnight=False), "No mantiene operaciones de un día para otro")

    def night(m):
        n = next((int(x) for x in m.groups() if x), 3)
        p.update(overnight=True, max_days=min(20, max(1, n)))
        w.given.add("overnight")
    nt = lambda m: f"Puede mantener la operación hasta {min(20, next((int(x) for x in m.groups() if x), 3))} día(s)"  # noqa: E731
    w.take(r"\b(?:manten\w*|aguant\w*|hold)(?: (?:la|the|it|cada))?(?: (?:operacion|posicion|compra|position|trade))?(?: (?:hasta|como maximo|un maximo de|up to|for|at most))* (\d+) (?:dias?|days?|sesiones|noches|nights?)(?: (?:como maximo|maximo|max))?", night, nt)
    w.take(r"(?:(?:manten|aguant|dej|hold)\w*[^.;§]{0,40})?(?:de un dia para otro|overnight|varios dias|several days)(?:[^.;§]{0,25}?(?:hasta|maximo(?: de)?|up to|max) (\d+) (?:dias?|days?|noches|sesiones))?", night, nt)
    # ---- cuándo se queda sin la operación
    w.take(rf"\b(?:cierr\w+|cerrar|vend\w+|sal\w*|close|sell|exit)(?: (?:todo|everything|all|la operacion|the trade))* (\d+) min\w* (?:antes del cierre|before the close|antes de cerrar)|(\d+) min\w* (?:antes del cierre|before the close)",
           lambda m: p.update(close_before_min=min(30, max(1, int(m[1] or m[2])))), lambda m: f"Vende {m[1] or m[2]} min antes del cierre")

    def hold(m):
        p["max_hold_min"] = min(390, int(float(next(x for x in m.groups() if x))))
    ht = lambda m: f"Tiempo máximo dentro: {int(float(next(x for x in m.groups() if x)))} min"  # noqa: E731
    w.take(rf"\b(?:cierr\w+|cerrar|vend\w+|sal\w*|close|sell|exit)(?: (?:todo|la operacion|the trade|it))* (?:a los|tras|despues de|pasados|al cabo de|after) {N} min\w*(?: (?:dentro|en la operacion))?", hold, ht)
    w.take(rf"\b(?:maximo|como maximo|max|no mas de|at most|tiempo maximo)(?: de| dentro)*:? {N} min\w* (?:dentro|abierta?|en la operacion|por operacion|per trade|in the trade|en cada operacion)|\btiempo maximo(?: de| dentro)*:? {N} min\w*", hold, ht)
    # ---- protecciones
    w.take(rf"\bstop(?: loss)?{a} {N} ?(?:x|veces|times)?(?: el| the)? atr(?: diario| daily)?", lambda m: p.update(stop_mode="atr", stop_atr_mult=min(10.0, max(0.2, float(m[1])))) or w.given.add("stop_loss"), lambda m: f"Stop a {m[1]} × ATR diario")
    w.take(rf"\b(?:trailing(?: stop)?|stop (?:dinamico|movil|deslizante|que sig\w+(?: al| el)? precio))(?:,| (?:del?|al|a|of|at|un))* {N} ?%|{N} ?% (?:de |of )?trailing(?: stop)?", pct(p, "trailing", 0.001, 0.5), lambda m: f"Stop que sigue al precio: {m[1] or m[2]} %")
    w.take(rf"\b(?:pon\w*|mueve|mover|sube|subir|move|put)?(?: el| the)? ?stop (?:a|en|al|to) (?:la entrada|precio de (?:compra|entrada)|breakeven|break even|entry|cero)(?:,| (?:cuando|si|al|tras|when|if|after|gan\w+|llev\w+|suba|up|un|el|mas|de|of|it|is|gains?))* {N} ?%|\bbreak ?even(?:,| (?:al|a|en|cuando|gane|at|un|el))* {N} ?%", pct(p, "breakeven_at", 0.001, 2.0), lambda m: f"Stop a la entrada al ganar {m[1] or m[2]} %")

    def part(m):
        frac = 0.5 if re.search(r"mitad|half", m[0]) else 0.33 if re.search(r"tercio|third", m[0]) else float(m[1]) / 100
        p.update(partial_frac=min(0.9, max(0.1, frac)), partial_tp=round(float(m[2]) / 100, 4))
    w.take(rf"\b(?:vend\w+|sell)(?: (?:la|un|el|a|the))* (?:mitad|half|tercio|third|{N} ?%)(?: (?:de la (?:posicion|operacion)|of (?:the )?(?:position|trade)))?(?:,| (?:al|cuando|si|a|con|when|if|at|gan\w+|llev\w+|suba|up|un|una|el|mas|de|of|it|is|ganancia|gain|profit|\+))* ?\+?{N} ?%", part, lambda m: f"Vende una parte al ganar {m[2]} %")
    w.take(rf"\b(?:cort\w+|limit\w+|cierr\w+|cerrar|vend\w+|sal\w*|close|sell|exit)(?: (?:todo|las?|it|the trade|la operacion))*(?: (?:perdidas|losses))?(?:,| (?:al|a|en|cuando|si|when|if|at|un|el))* (?:perd\w+|pierd\w+|baj\w+|lose\w*|losing|down)(?:,| (?:mas|de|del|un|el|more|than))* {N} ?%|\b(?:cort\w+|limit\w+|cut)(?: las| the)? (?:perdidas|losses)(?:,| (?:al|a|en|at|un|el))* {N} ?%",
           pct(p, "stop_loss", 0.001, 0.5), lambda m: f"Stop de pérdida: {m[1] or m[2]} %")
    w.take(rf"\bstop(?: loss)?{a} {N} ?%|{N} ?% (?:de |of )?stop(?: loss)?|\bstop{a} {N} ?%", pct(p, "stop_loss", 0.001, 0.5), lambda m: f"Stop de pérdida: {next(x for x in m.groups() if x)} %")
    if w.take(r"\b(?:sin|no|without|ningun) stop(?: loss)?\b", lambda m: p.update(stop_loss=0.0) or w.given.add("stop_loss"), "Sin stop de pérdida"):
        pass
    w.take(rf"\b(?:objetivo|take profit|\btp\b|target|beneficio)(?: de (?:ganancia|beneficio))?(?: (?:con orden limite|as a limit order))?(?:,| (?:del?|al|a|of|at|un|el|en))* ?\+?{N} ?%|{N} ?% (?:de |of )?(?:objetivo|take profit|beneficio|target)|\bobjetivo{a} {N} ?%", pct(p, "take_profit", 0.001, 2.0), lambda m: f"Objetivo: +{next(x for x in m.groups() if x)} %")
    w.take(rf"\b(?:cierr\w+|cerrar|vend\w+|sal\w*|recog\w+|close|sell|exit)(?: (?:todo|it|the trade|la operacion|beneficios))*(?:,| (?:al|a|en|cuando|si|when|if|at|with|con|un|el))* (?:gan\w+|llev\w+ (?:ganado|un)|up|profit|beneficio|ganancias?)(?:,| (?:mas|de|del|un|el|of|reaches|is|ganado))* ?\+?{N} ?%", pct(p, "take_profit", 0.001, 2.0), lambda m: f"Objetivo: +{m[1]} %")
    w.take(r"\b(?:objetivo|take profit|target|venta|vend\w+|sell)[^.;§]{0,30}(?:con orden limite|con una orden limite|limit order)|\bobjetivo con orden limite", lambda m: p.update(tp_limit=True), "Objetivo con orden límite de venta")
    # ---- órdenes de entrada
    en = r["entry"]

    def lim(m):
        v = next((float(x) for x in m.groups() if x), 0.2)
        en.update(mode="limit", limit_pct=min(0.05, max(0.0005, v / 100)))
    lt = lambda m: f"Compra con orden límite {next((x for x in m.groups() if x), '0.2')} % por debajo"  # noqa: E731
    w.take(rf"\b(?:con |una |using |with |a |en )*(?:orden(?:es)? limite|limit orders?)(?:,| (?:de compra|a|un|una|al|el|at|of|puesta))* {N} ?%(?: (?:por debajo|mas barato|below|debajo|menos|lower|por debajo del precio))*", lim, lt)
    w.take(rf"\b(?:compra\w*|buy)(?: (?:un|a))? {N} ?% (?:por debajo del precio|mas barato|below the price|below market)", lim, lt)
    w.take(r"\b(?:con |una |using |with |a )*(?:orden(?:es)? limite|limit orders?)\b", lim, lt)

    def pull(m):
        o = operand(m[1])
        if not o or CR.unit_of(o) != "price":
            return False
        en.update(mode="pullback", level=o)
        if m[2]:
            en["max_wait"] = min(120, max(1, int(m[2])))
        w.ok.append(f"Espera a que el precio vuelva a {CR.operand_text(o)} para entrar")
    w.take(r"\b(?:espera\w*|esperando|wait)(?: (?:a que|for|el precio|the price|to|it|vuelva|retroceda|toque|retroceso|un retroceso|pull ?back|come back|return|a|al|hasta|la|el|the))+ ([a-z0-9 ]{3,30}?)(?: (?:para entrar|antes de (?:entrar|comprar)|before (?:buying|entering)))?(?: (?:maximo|como maximo|hasta|up to|max)? ?(\d+) min\w*)?(?=[ ]*[.;,§]| y | and | $)", pull)
    # ---- límites
    w.take(r"\b(?:maximo|como maximo|max|maximum|at most|no mas de|hasta)(?: de)? (\d+) (?:operacion(?:es)?|compras?|entradas?|trades?|veces|times)(?: (?:al|por|a|per|each|cada))? (?:dia|day)|(\d+) (?:operacion(?:es)?|trades?|veces|times)(?: (?:al|por|a|per))? (?:dia|day)(?: (?:como maximo|maximo|max|at most))?",
           lambda m: li.update(max_trades_day=min(20, int(m[1] or m[2]))), lambda m: "Una operación al día" if int(m[1] or m[2]) == 1 else f"Máximo {m[1] or m[2]} operaciones al día")
    w.take(r"\b(?:solo )?(?:una|1|un|one|once|a single)(?: (?:sola|unica))?(?: (?:vez|operacion|trade|time))?(?: (?:al|por|a|per)) (?:dia|day)\b", lambda m: li.update(max_trades_day=1), "Una operación al día")
    w.take(rf"\b(?:usa|usando|invierte|invirtiendo|arriesga|con|use|using|invest)(?: (?:solo|el|un|only|just))* {N} ?% (?:del (?:capital|dinero|saldo)|of (?:the |my )?(?:capital|money|balance|account))", pct(li, "size_pct", 0.05, 1.0), lambda m: f"Usa el {m[1]} % del capital")
    w.take(r"\b(?:usa|invierte|use|invest)(?: solo| only)? (?:la mitad|half)(?: (?:del (?:capital|dinero)|of (?:the |my )?(?:capital|money)))", lambda m: li.update(size_pct=0.5), "Usa la mitad del capital")
    w.take(r"\b(?:espera|descansa|pausa|wait|rest|pause)(?: de| for)? (\d+) min\w* (?:entre (?:operaciones|una y otra)|tras (?:cerrar|vender)|despues de (?:cerrar|vender)|between trades|after (?:closing|selling))", lambda m: li.update(cooldown_min=min(390, int(m[1]))), lambda m: f"Espera {m[1]} min entre operaciones")
    w.take(r"\bno (?:vuelv\w+ a (?:entrar|comprar)|reentr\w+|repit\w+)[^.;,§]*stop|\b(?:don'?t|do not|no) re-?ent\w+[^.;,§]*stop", lambda m: li.update(reenter_after_stop=False), "No vuelve a entrar tras un stop")
    # ---- cuándo mira
    w.take(r"\b(?:con |en |usando |using |on )*(?:velas|candles|bars) (?:de|of) (\d+) ?min\w*|(?:con |en |on |using )*(\d+)[- ]?min\w* (?:candles|bars|chart)",
           lambda m: r.update(timeframe=int(m[1] or m[2])) if int(m[1] or m[2]) in CR.TIMEFRAMES else w.notes.append(f"Velas de {m[1] or m[2]} min no existen aquí (1, 5 o 15): uso 1 min."), lambda m: f"Velas de {m[1] or m[2]} min" if int(m[1] or m[2]) in CR.TIMEFRAMES else None)

    def every(m):
        n = int(float(next((x for x in m.groups() if x), 1)))
        ok = min((1, 2, 5, 10, 15, 30, 60), key=lambda x: abs(x - n))
        r["eval"].update(mode="every", every_min=ok)
        w.given.add("eval")
        w.ok.append(f"Mira las reglas cada {ok} min")
        if ok != n:
            w.notes.append(f"«Cada {n} minutos» no existe: uso {ok}.")
    w.take(r"\b(?:mir\w+ |comprob\w+ |revis\w+ |check\w* |every )?(?:cada|every|each) (?:(\d+) )?min\w*", every)

    def span(m):
        x, y = hhmm(m[1]), hhmm(m[2])
        if not x or not y or x >= y:
            return False
        r["entry_start"], r["entry_end"] = max(x, "09:31"), min(y, "15:59")
        w.ok.append(f"Abre operaciones de {r['entry_start']} a {r['entry_end']} (Nueva York)")
    w.take(rf"\b(?:solo |only )?(?:entre|de|desde|between|from)(?: las| the)? {HH}(?: h)?(?: (?:y|a|hasta|to|and|until))(?: las)? {HH}(?: h)?(?![\d%]| ?%| ?min| dias| velas)", span)

    def times(m):
        got = [hhmm(x) for x in re.findall(r"\d{1,2}:\d{2}|\d{1,2}", m[0])]
        good = [x for x in got if x in [f"{h:0>5}" for h in R.CHECK_TIMES]]
        good = [x.lstrip("0") if x.lstrip("0") in R.CHECK_TIMES else x for x in good]
        if not good:
            return False
        r["eval"].update(mode="times", times=good)
        w.given.add("eval")
        w.ok.append("Mira las reglas a las " + ", ".join(good))
        if len(good) < len(got):
            w.notes.append("Solo se puede mirar a horas en punto o y media, de 10:00 a 15:30: las demás horas no valen.")
    w.take(r"\b(?:mir\w+|comprob\w+|revis\w+|decid\w+|check\w*)?(?: las reglas| the rules)? ?(?:a las|at) (\d{1,2}(?::\d{2})?)(?:(?:,| y| and)+(?: a)?(?: las| at)? \d{1,2}(?::\d{2})?)*(?! ?%| ?min| dias)", times)

    def after(m):
        x = hhmm(m[1])
        if not x:
            return False
        r["entry_start"] = max(x, "09:31")
        w.ok.append(f"Abre operaciones desde las {r['entry_start']}")

    def before(m):
        x = hhmm(m[1])
        if not x:
            return False
        r["entry_end"] = min(x, "15:59")
        w.ok.append(f"Abre operaciones hasta las {r['entry_end']}")
    w.take(rf"\b(?:solo )?(?:a partir de|despues de|desde|pasadas|after|from)(?: las| the)? {HH}(?: h)?(?![\d%]| ?%| ?min| dias| velas)", after)
    w.take(rf"\b(?:solo )?(?:antes de|hasta|before|until)(?: las| the)? {HH}(?: h)?(?![\d%]| ?%| ?min| dias| velas| operaciones| veces)", before)
    # ---- apalancamiento y mercado
    def lev(m):
        w.extra["leverage"] = 1 if re.search(r"sin apalanc|unleveraged|no leverage", m[0]) else 3 if "triple" in m[0] else 2 if "doble" in m[0] else int(m[1] or m[2])
        w.ok.append(f"ETF {w.extra['leverage']}x")
    w.take(r"\b(?:con )?(?:etf )?(?:apalanc\w+ )?(?:x ?([123])|([123]) ?x)\b|\bsin apalanc\w*|\bunleveraged\b|\bno leverage\b|\btriple apalanc\w*|\bdoble apalanc\w*", lev)


def trend_filters(w: Words) -> None:
    """«solo si el S&P está en tendencia alcista»: condición de otro mercado, para abrir."""
    def f(m):
        sym = None
        for rx, s in MARKETS:
            if re.search(rx, m[0]) and s in CR.MARKET_SYMS:
                sym = s
                break
        up = bool(re.search(r"alcista|uptrend|al alza|bullish", m[0]))
        num = lambda v: {"kind": "number", "value": v}  # noqa: E731
        if sym:
            c = {"left": {"kind": "mkt_trend", "sym": sym, "n": 50}, "op": ">" if up else "<", "right": num(0)}
        else:
            c = {"left": {"kind": "price"}, "op": ">" if up else "<", "right": {"kind": "d_sma", "n": 50}}
        w.extra.setdefault("filters", []).append(c)
        w.ok.append(f"Solo si {CR.cond_text(c)}")
    mk = "|".join(rx for rx, s in MARKETS if s in CR.MARKET_SYMS)
    w.take(rf"\b(?:solo |only )?(?:si|cuando|if|when|con|with)(?: (?:la|el|the|hay|una|an?))* (?:tendencia (?:(?:del?|of) )?(?:(?:el|la|the) )?(?:(?:{mk}|mercado|market) )?(?:es |sea |esta |este )?(?:alcista|bajista|al alza|a la baja)|(?:(?:{mk}|mercado|market) )?(?:esta |este |is )?(?:en |in )?(?:(?:an?|una) )?(?:tendencia (?:alcista|bajista)|uptrend|downtrend|alcista|bajista|bullish|bearish))", f, many=True)


# ============================================================================= condiciones

def operand(s: str) -> dict | None:
    """Lo que nombra un trozo de texto: «la media de 50», «máximo de ayer», «VWAP», «30»…"""
    s = " " + s.strip() + " "
    hl = lambda m: "high" if re.search(r"maximo|high", m) else "low"  # noqa: E731
    m = re.search(r"\b(?:senal|signal)(?: line)?(?: (?:del?|of) (?:la |el |the )?macd)?\b|\bmacd (?:senal|signal)", s)
    if m:
        return {"kind": "macd_signal"}
    if re.search(r"\bhistogram\w*", s):
        return {"kind": "macd_hist"}
    if re.search(r"\bmacd\b", s):
        return {"kind": "macd"}
    m = re.search(r"\brsi ?\(? ?(\d{1,3})\b(?! ?%)|\brsi (?:de|of) (\d{1,3}) (?:velas|periodos|periods|bars)|\b(\d{1,2})[- ]period rsi", s)
    if m:
        return {"kind": "rsi", "n": int(next(x for x in m.groups() if x))}
    if re.search(r"\brsi\b", s):
        return {"kind": "rsi", "n": 14}
    if re.search(r"bollinger|\bbanda (?:superior|inferior|alta|baja)|\b(?:upper|lower) band", s):
        return {"kind": "bb_upper" if re.search(r"superior|alta|arriba|upper|top", s) else "bb_lower"} if re.search(r"superior|alta|arriba|upper|top|inferior|baja\b|abajo|lower|bottom", s) else None
    if re.search(r"\bvwap\b", s):
        return {"kind": "vwap"}
    m = re.search(r"(?:maximo|minimo|high|low)s?(?: (?:de|of))?(?: (?:los|las|the))?(?: (?:ultimos|ultimas|last))? (\d+) (?:dias|sesiones|days)|(\d+)[- ]day (?:high|low)", s)
    if m:
        return {"kind": "nd_" + hl(s), "n": int(m[1] or m[2])}
    if re.search(r"(?:maximo|minimo) de ayer|yesterday'?s (?:high|low)|previous day'?s? (?:high|low)", s):
        return {"kind": "pd_" + hl(s)}
    if re.search(r"pre ?-?(?:apertura|market)", s) and re.search(r"maximo|minimo|high|low", s):
        return {"kind": "pre_" + hl(s)}
    m = re.search(r"(?:maximo|minimo)(?: de| en)?(?: los)? primeros (\d+) min|(?:high|low) of the first (\d+) min", s)
    if m:
        return {"kind": "or_" + hl(s), "n": int(m[1] or m[2])}
    m = re.search(r"rango (?:de |inicial ?)?(?:la )?(?:apertura)?(?: de(?: los primeros)? (\d+) min)?|opening range(?: of (\d+) min)?", s)
    if m and re.search(r"rango (?:de (?:la )?apertura|inicial)|opening range|rango de los primeros", s):
        n = re.search(r"(\d+) ?-?min", s)
        k = int(n[1]) if n else 15
        return {"kind": "or_" + hl(s), "n": k} if re.search(r"maximo|minimo|high|low", s) else {"kind": "or_range", "n": k}
    if re.search(r"techo(?: de la zona)?\b", s):
        return {"kind": "zone_high"}
    if re.search(r"suelo(?: de la zona)?\b", s):
        return {"kind": "zone_low"}
    if re.search(r"zona(?: de ruido)?\b|noise (?:zone|area)", s):
        return {"kind": "zone_range"}
    if re.search(r"(?:maximo|minimo) (?:de hoy|del dia|diario)|(?:today'?s|day'?s?) (?:high|low)|(?:high|low) of (?:the )?day", s):
        return {"kind": "day_" + hl(s)}
    if re.search(r"cierre (?:de ayer|anterior|previo)|yesterday'?s close|(?:previous|prior) close", s):
        return {"kind": "prev_close"}
    m = re.search(r"(?:media|sma|ma|promedio)(?: movil)?(?: simple)?(?: (?:de|of))?(?: (?:los|the))?(?: (?:ultimos|last))? \(?(\d+)\)? (?:dias|sesiones|days)|(\d+)[- ]day (?:simple )?(?:moving average|ma|sma|average)|(\d+) day (?:moving average|ma|sma)", s)
    if m:
        return {"kind": "d_sma", "n": int(next(x for x in m.groups() if x))}
    m = re.search(r"\bema ?(?:de |of )?\(?(\d+)\)?|media (?:movil )?exponencial(?: de)? \(?(\d+)|exponential (?:moving )?average (?:of )?(\d+)|\b(\d+)(?:[- ]period)? ema\b", s)
    if m:
        return {"kind": "ema", "n": int(next(x for x in m.groups() if x))}
    if re.search(r"\bema\b|media (?:movil )?exponencial", s):
        return {"kind": "ema", "n": 20}
    m = re.search(r"\b(?:sma|media(?: movil)?(?: simple)?|promedio|moving average|ma) ?(?:de |of )?\(?(\d+)\)?|\b(\d+)(?:[- ]period)? (?:sma|moving average|ma)\b", s)
    if m:
        return {"kind": "sma", "n": int(m[1] or m[2])}
    if re.search(r"\b(?:sma|media|moving average)\b", s):
        return {"kind": "sma", "n": 20}
    if re.search(r"hueco|\bgap\b", s):
        return {"kind": "gap"}
    m = re.search(r"volumen|volume", s)
    if m:
        n = re.search(r"(\d+) min", s)
        return {"kind": "relvol", "n": int(n[1]) if n else 15}
    if re.search(r"volatilidad|volatility", s):
        return {"kind": "d_vol", "n": 20}
    if re.search(r"\bvix\b", s):
        return {"kind": "mkt_vol", "sym": "SPY", "n": 20}
    if re.search(r"\bapertura\b|\bopening price\b|today'?s open|\bthe open\b", s):
        return {"kind": "open"}
    m = re.fullmatch(r" *(?:un |el |the |los |las |a )*(-?\d+(?:\.\d+)?) ?%? *(?:puntos|points)? *", s)
    if m:
        return {"kind": "number", "value": float(m[1])}
    if re.search(r"\bprecio\b|\bprice\b|cotizacion|\bindice\b|\bindex\b|\bmercado\b|\baccion\b", s) or any(re.search(rx, s) for rx, _ in MARKETS):
        return {"kind": "price"}
    return None


SUBJ = r"(?:(?:el|la|los|las|the|su|its|it|se|lo) )*"
UP_V = r"(?:cru[zc]\w+|cross\w*|romp\w+|break\w*|super\w+|rebas\w+|sub\w+|pas\w+|vuelv\w+|volv\w+|go\w*|ris\w+|move\w*|clos\w+|cierr\w+)"
OPS_RE = [  # (expresión, comparación, ¿es un cruce dicho sin más?)
    (rf"\b(?:{UP_V}|alza\w*) (?:por encima|hacia arriba|al alza|above|over|out of|up through|por arriba)(?: (?:de|del|of|a|al))?", "up"),
    (r"\b(?:cru[zc]\w+|cross\w*|romp\w+|break\w*|ca\w+|baj\w+|pas\w+|vuelv\w+|volv\w+|drop\w*|fall\w*|go\w*|move\w*|clos\w+|cierr\w+) (?:por debajo|hacia abajo|a la baja|below|under|por abajo|down through)(?: (?:de|del|of|a|al))?", "down"),
    (r"\b(?:pierd\w+|perd\w+|loses?)\b", "down"),
    (r"\b(?:este |esta |es |sea |sigue |siga |is |be |stays? |se mantiene |mantenga )*(?:por encima|above|over|mayor(?: o igual)?(?: que)?|mas alto que|superior(?= a)|greater than|higher than|more than|mas (?:de|que))(?: (?:de|del|of|a|al|than))?", "gt"),
    (r"\b(?:este |esta |es |sea |sigue |siga |is |be |stays? |se mantiene |mantenga )*(?:por debajo|below|under|menor(?: o igual)?(?: que)?|mas bajo que|inferior(?= a)|less than|lower than|menos (?:de|que))(?: (?:de|del|of|a|al|than))?", "lt"),
    (r">=|>", "gt"), (r"<=|<", "lt"),
    (r"\b(?:super[aeo]\w*|rebas\w+|exceed\w*|pas\w+ del?|sub\w+ del?|sub\w+ al?|rises? to|goes above)\b", "up"),
    (r"\b(?:baj\w+ del?|baj\w+ al?|ca\w+ al?|ca\w+ del?|drops? to|falls? to)\b", "down"),
    (r"\b(?:lleg\w+ al?|alcan\w+|toc\w+|toque|reach\w*|touch\w*|hits?)\b", "touch"),
    (r"\b(?:vuelv\w+ al?|volv\w+ al?|regres\w+ al?|returns? to|back (?:to|inside|in|into)|entra en|dentro de)\b", "back"),
    (r"\b(?:cru[zc]\w+|cross\w*|romp\w+|break\w*|ruptura|sal\w+ de|leaves?)(?: (?:con|de|del|with|of|a|al))?\b", "cross"),
    (r"\b(?:es|sea|esta en|is|=)\b", "eq"),
]


def to_op(kind: str, right: dict, group: str, left: dict) -> str:
    level = right["kind"] != "number" or left["kind"] in ("macd", "macd_hist")
    bull = group in ("long", "exit_short")
    if kind == "up":
        return "crosses_above" if level else ">"
    if kind == "down":
        return "crosses_below" if level else "<"
    if kind in ("gt", "lt"):
        return ">" if kind == "gt" else "<"
    if kind == "touch":
        if right["kind"] in ("bb_lower", "pd_low", "nd_low", "day_low", "or_low", "zone_low", "pre_low"):
            return "<="
        if right["kind"] in ("bb_upper", "pd_high", "nd_high", "day_high", "or_high", "zone_high", "pre_high"):
            return ">="
        if right["kind"] == "number":
            return ">=" if group in ("exit_long", "short") else "<="
        return ">=" if group == "exit_long" else "<="
    return "crosses_above" if bull else "crosses_below"


def change_cond(s: str, group: str) -> dict | None:
    """«sube más del 1 % en 15 minutos», «cae un 0,5 % desde la apertura», «hueco al alza de más del 1 %»."""
    if re.search(r"hueco|\bgap\b", s):
        m = re.search(N + r" ?%", s)
        down = bool(re.search(r"a la baja|bajista|negativ\w+|down", s))
        less = bool(re.search(r"menos (?:de|del|que)|menor|less than|smaller|under", s))
        v = float(m[1]) if m else 0.0
        if less:
            return {"left": {"kind": "gap"}, "op": "<", "right": {"kind": "number", "value": v}}
        return {"left": {"kind": "gap"}, "op": "<" if down else ">", "right": {"kind": "number", "value": -v if down else v}}
    m = re.search(rf"\b(sub\w+|ca[ei]\w*|baj\w+|gan\w+|pierd\w+|rise\w*|ris\w+|gain\w*|fall\w*|drop\w*|is up|up|is down|down)(?:,| (?:mas|de|del|un|una|el|al menos|by|more|than|at least|over|about))* {N} ?%(?: (?:desde|from|since) (?:la |the )?(?:apertura|open))?(?: (?:en|in|durante|over|de)(?: (?:los|las|the))?(?: (?:ultimos|last))? (\d+) ?min\w*)?", s)
    if not m:
        return None
    down = bool(re.match(r"ca|baj|pierd|fall|drop|is down|down", m[1]))
    v = float(m[2])
    left = {"kind": "chg_n", "n": int(m[3])} if m[3] else {"kind": "chg_open"}
    return {"left": left, "op": "<" if down else ">", "right": {"kind": "number", "value": -v if down else v}}


def cross_pair(s: str, group: str) -> dict | None:
    """«cruce alcista de las medias 9 y 21», «la EMA 9 cruza la EMA 21», «golden cross»."""
    if re.search(r"golden cross|cruce dorado", s):
        return {"left": {"kind": "ema", "n": 50}, "op": "crosses_above", "right": {"kind": "ema", "n": 200}}
    if re.search(r"death cross|cruce de la muerte", s):
        return {"left": {"kind": "ema", "n": 50}, "op": "crosses_below", "right": {"kind": "ema", "n": 200}}
    m = re.search(r"\b(?:cruce|cross(?:over)?)\b[^.]*?\b(emas?|smas?|medias?(?: moviles)?(?: exponenciales)?|moving averages?)(?: (?:de|of))? (\d+)(?: ?(?:y|/|con|and|with|-))+ ?(?:(?:la|las|ema|sma|de) )*(\d+)", s)
    if not m:
        return None
    kind = "sma" if m[1].startswith("sma") else "ema"
    down = bool(re.search(r"bajista|a la baja|bearish|down", s)) or (group in ("short", "exit_long") and not re.search(r"alcista|al alza|bullish", s))
    return {"left": {"kind": kind, "n": int(m[2])}, "op": "crosses_below" if down else "crosses_above", "right": {"kind": kind, "n": int(m[3])}}


def one_cond(s: str, group: str, prev: dict | None) -> dict | None:
    s = " " + re.sub(r"^\s*(?:y|e|o|u|and|or|ademas|tambien|que|cuando|si|when|if|en cuanto|siempre que|,)+\s+", "", s.strip()) + " "
    s = re.sub(r"^ (?:cuando|si|when|if|que|en cuanto|siempre que|once) ", " ", s)
    c = cross_pair(s, group) or change_cond(s, group)
    if c:
        return c
    dur = re.search(r"\b(?:durante|for|por)(?: (?:al menos|at least))? (\d+) min\w*", s)
    if dur:
        s = s[:dur.start()] + " " + s[dur.end():]
    best = None
    for rx, kind in OPS_RE:
        m = re.search(rx, s)
        if m:
            best = (m, kind)
            break
    if not best:
        return None
    m, kind = best
    if kind == "eq":
        return None
    lt, rt = s[:m.start()], s[m.end():]
    left = operand(lt)
    if left and left["kind"] == "number":
        return None
    said = left is not None
    if left is None:
        if re.sub(r"\b(?:el|la|lo|los|las|the|it|se|no|se)\b|[\s,]", "", lt):
            return None  # nombra algo que no conozco: mejor decirlo que inventar
        left = copy.deepcopy(prev) if prev and prev["kind"] not in ("or_range", "zone_range") else {"kind": "price"}
    off = re.search(rf"\b(?:un |el |al menos |a |by )*{N} ?% *$", lt) or None
    pre = re.match(rf"\s*(?:(?:un|el|la|the|a|al|mas|de|del) )*{N} ?%(?: (?:de|del|of|por encima de|por debajo de|above|below|respecto a(?:l)?) (?:la |el |the )?)(.+)", rt)
    scale = None
    if pre and operand(pre[2]):
        scale, rt = float(pre[1]), pre[2]
    right = operand(rt)
    if right is None:
        num = re.search(r"(?<![\w.])(-?\d+(?:\.\d+)?)", rt)
        if num and left["kind"] not in ("price",) and not re.search(r"[a-z]{5,}", rt.replace("puntos", "").replace("points", "").replace("veces", "").replace("times", "").replace("normal", "").replace("media", "")):
            right = {"kind": "number", "value": float(num[1])}
    if right is None:
        return None
    if not said and right["kind"] != "number" and left["kind"] not in ("price", right["kind"], "macd", "ema", "sma"):
        left = {"kind": "price"}  # «y está por encima del VWAP» habla del precio aunque antes se hablara del RSI
    if left["kind"] == "price" and right["kind"] == "number" and right["value"] < 5:
        return None
    if kind == "back":
        if right["kind"] == "zone_range":
            return {"left": left, "op": "<" if group == "exit_long" else ">", "right": {"kind": "zone_high" if group in ("exit_long", "short") else "zone_low"}}
        if right["kind"] == "or_range":
            return {"left": left, "op": "<" if group == "exit_long" else ">", "right": {"kind": "or_high" if group in ("exit_long", "short") else "or_low", "n": right["n"]}}
        op = "<=" if group in ("exit_long", "short") and left["kind"] == "price" else ">="
        if left["kind"] == "rsi":
            op = ">=" if group in ("exit_long", "long") else "<="
        return {"left": left, "op": op, "right": right}
    op = to_op(kind, right, group, left)
    if left["kind"] == "rsi" and right["kind"] == "number" and kind == "cross":
        op = "crosses_above" if group in ("long", "exit_short") else "crosses_below"
    for rng in ("or", "zone"):
        if right["kind"] == f"{rng}_range":
            up = op in (">", ">=", "crosses_above")
            right = {k: v for k, v in right.items() if k != "kind"} | {"kind": f"{rng}_{'high' if up else 'low'}"}
    k = scale if scale is not None else float(off[1]) if off else None
    if k and right["kind"] != "number" and CR.unit_of(right) == "price":
        sign = 1 if op in (">", ">=", "crosses_above") else -1
        right = {"kind": "expr", "a": right, "op": "*", "b": {"kind": "number", "value": 1}, "m": round(1 + sign * k / 100, 4)}
    out = {"left": left, "op": op, "right": right}
    if dur and op in (">", "<", ">=", "<="):
        out["for_n"] = int(dur[1])
    return out


def conds(text: str, group: str, prev: dict | None = None) -> tuple[list, str, list[str]]:
    """(condiciones, "all"/"any", trozos que no se entienden). `prev`: de qué hablaba la frase anterior."""
    text = re.sub(r"\s+", " ", text.replace("§", " ")).strip(" ,.;:")
    if not text:
        return [], "all", []
    ors = [x for x in re.split(r"\s+(?:o bien|o si|o cuando|o|or|or when|or if)\s+", text) if x.strip()]
    groups, bad = [], []
    for part in ors:
        bits = [x for x in re.split(r"\s*,\s*(?:y |and )?|\s+(?:y ademas|y que|y si|y cuando|ademas|y|and|e|siempre que|con)\s+", part) if x and x.strip()]
        got, i = [], 0
        while i < len(bits):
            for j in range(len(bits), i, -1):  # «de 9 y 21» no son dos condiciones: se prueba primero el trozo más largo con sentido
                frag = " y ".join(bits[i:j])
                c = one_cond(frag, group, prev) if j == i + 1 or cross_pair(" " + frag + " ", group) else None
                if c:
                    got.append(c)
                    prev = c["left"]
                    i = j
                    break
            else:
                if meaningful(bits[i]):
                    bad.append(bits[i].strip())
                i += 1
        if got:
            groups.append(got)
    if not groups:
        return [], "all", bad
    if len(groups) == 1:
        return groups[0], "all", bad
    return [g[0] if len(g) == 1 else {"group": {"logic": "all", "conds": g}} for g in groups], "any", bad


def meaningful(s: str) -> list[str]:
    return [x for x in re.findall(r"[a-z0-9ñ%$&.-]+", s) if x.strip(".-") and x.strip(".-") not in STOP_WORDS and not (len(x) < 2 and not x.isdigit())]


def mirror_operand(o: dict) -> dict:
    o = copy.deepcopy(o)
    o["kind"] = MIRROR.get(o["kind"], o["kind"])
    if o["kind"] == "expr":
        o["a"], o["b"] = mirror_operand(o["a"]), mirror_operand(o["b"])
        if o["op"] == "*" and o["b"].get("kind") == "number":
            o["m"] = round(2 - o["m"], 4)
    return o


def mirror(c: dict) -> dict:
    """La misma condición al revés (para la apuesta contraria)."""
    if "group" in c:
        return {"group": {"logic": c["group"]["logic"], "conds": [mirror(x) for x in c["group"]["conds"]]}}
    if c["left"]["kind"] in ("relvol", "time", "weekday", "d_vol", "mkt_vol", "atr_pct", "d_atr"):
        return copy.deepcopy(c)
    out = {**copy.deepcopy(c), "left": mirror_operand(c["left"]), "op": FLIP[c["op"]], "right": mirror_operand(c["right"])}
    if out["right"]["kind"] == "number":
        u = CR.unit_of(out["left"])
        v = out["right"]["value"]
        out["right"]["value"] = 100 - v if u == "0-100" else -v
    return out


SENT = r"[;\n]|\.(?!\d)"  # fin de frase (el punto de un decimal no)
LONG = r"\b(?:compra(?:r|s)?|compre|entra(?:r)? (?:al alza|largo|en largo)|ponte largo|abre (?:una )?(?:compra|largo)|abrir (?:una )?(?:compra|largo)|apuesta(?:r)? (?:al alza|a (?:que )?(?:sube|suba|subida|la subida))|buy|go long|enter long|long when|entra(?:r)?(?= (?:cuando|si|when)))\b"
SHORT = r"\b(?:apuesta(?:r)? (?:a la baja|a (?:que )?(?:baja|baje|cae|caiga|la bajada|la caida))|vend\w+ en corto|ponte corto|entra(?:r)? (?:a la baja|en corto|corto)|abre (?:un )?corto|corto(?= (?:cuando|si))|go short|sell short|enter short|short(?= (?:when|if))|bet (?:on a fall|it falls|against))\b"
CLOSE = (r"\b(?:cierra(?:n|s)?|cerrar|cierre(?= (?:la|el|cuando|si|todo))|sal(?:ir|te)?(?= (?:cuando|si|de|al|con|del|en cuanto))|vende(?:r|s)?|deshaz|close|exit|sell)\b"
         r"(?: (?:todo|everything|it|the trade|la operacion|la posicion|the position))*"
         r"(?: (?:(?:la|las|el|los|the|una?|de) )*(?:(?P<L>compras?|largos?|alza|longs?|apuestas? al alza)|(?P<S>apuestas? a la baja|cortos?|bajas?|shorts?))\b)?")
OPPOSITE = r"\b(?:y )?(?:lo contrario|al reves|viceversa|a la inversa|y la contraria|the opposite|vice versa|inversely|the reverse)(?: (?:para|for|en|with|con|al|a)(?: (?:la|las|los|el|the|apostar|apuestas?|bajas?|bajar|cortos?|shorts?|a|baja|going|short|sell|side))+)?"


def parse(text: str) -> dict:
    """{"rules", "name", "capital", "signals_only", "ok": [...], "unknown": [...], "notes": [...], "describe", "issues"}"""
    w = Words(str(text or "")[:4000])
    r = w.r
    trend_filters(w)
    settings(w)
    opposite = w.take(OPPOSITE, lambda m: None, "Y al revés para apostar a la baja")
    # ---- mercados (varios): el primero es el principal
    found: list[tuple[int, str]] = []
    for rx, sym in MARKETS:
        m = re.search(rx, w.t)
        if m:
            found.append((m.start(), sym))
    found.sort()
    syms = list(dict.fromkeys(s for _, s in found))
    if syms:
        r["und"] = syms[0]
        w.ok.append("Mercado: " + ", ".join(CR.UNDERLYINGS[s]["label"] for s in syms))
    pairs = CR.UNDERLYINGS[r["und"]]["pairs"]
    lev = w.extra.get("leverage", 3)
    if lev not in pairs:
        near = min(pairs, key=lambda x: (abs(x - lev), x))
        if "leverage" in w.extra:
            w.notes.append(f"{r['und']} no tiene ETF {lev}x: uso {near}x.")
        lev = near
    r["leverage"] = lev
    # ---- cláusulas: compra / apuesta a la baja / cierra
    marks = sorted([(m.start(), m.end(), "short") for m in re.finditer(SHORT, w.t)] + [(m.start(), m.end(), "long") for m in re.finditer(LONG, w.t)]
                   + [(m.start(), m.end(), "exit_long" if m["L"] else "exit_short" if m["S"] else "close") for m in re.finditer(CLOSE, w.t)])
    clean: list[tuple[int, int, str]] = []
    for a, b, k in marks:  # «vende en corto» no es «vende»; «cierra por debajo de la media» es una condición, no una orden
        if clean and a < clean[-1][1]:
            continue
        after = w.t[b:b + 24]
        if k == "close" and re.match(r" (?:por (?:encima|debajo)|above|below|over|under|en corto|la mitad)", after):
            continue
        clean.append((a, b, k))
    unknown: list[str] = []
    first = w.t[:clean[0][0]] if clean else w.t
    pre = first if not clean else None
    got_any, last, rsi_n = False, None, None
    for i, (a, b, k) in enumerate(clean):
        end = clean[i + 1][0] if i + 1 < len(clean) else len(w.t)
        body = w.t[b:end]
        body, rest = (re.split(SENT, body, maxsplit=1) + [""])[:2]
        targets = [k]
        if k == "close":
            has_s, has_l = any(x[2] == "short" for x in clean), any(x[2] == "long" for x in clean)
            near = next(((x[2], x[1]) for x in reversed(clean[:i]) if x[2] in ("long", "short")), ("long", a))
            same_sentence = not re.search(SENT, w.t[near[1]:a])
            if has_s and has_l and same_sentence:
                targets = ["exit_short" if near[0] == "short" else "exit_long"]  # en la misma frase, cada cierre va con su apuesta
            else:
                targets = [g for g, yes in (("exit_long", has_l or not has_s), ("exit_short", has_s or opposite)) if yes]
        body = re.sub(r"^\s*(?:(?:el|la|los|las|the|al|a|en|un|una|" + "|".join(rx for rx, _ in MARKETS) + r")\b\s*)+(?=(?:cuando|si|when|if|en cuanto|siempre que|y\b|,|$|§|con))", " ", body)
        m = re.search(r"\b(?:cuando|si|en cuanto|siempre que|when|if|once|al(?= (?:romper|cruzar|superar|perder|tocar|llegar))|tras|after)\b", body)
        lead, cond_txt = (body[:m.start()], body[m.end():]) if m else ("", body)
        if lead and meaningful(re.sub("|".join(rx for rx, _ in MARKETS), " ", lead)):
            unknown.append(lead.strip(" ,"))
        for g in targets:
            cs, logic, bad = conds(cond_txt, g, last)
            if cs:
                got_any = True
                for c in CR.iter_conds(cs):
                    if c["left"]["kind"] == "rsi":  # «RSI(2)… cuando el RSI pase de 60»: es el mismo
                        if c["left"]["n"] == 14 and rsi_n and "rsi" in cond_txt and not re.search(r"rsi ?\(? ?14", cond_txt):
                            c["left"]["n"] = rsi_n
                        rsi_n = c["left"]["n"]
                    last = c["left"]
                if r[g]["conds"]:
                    if logic == r[g]["logic"]:
                        r[g]["conds"] += cs
                    else:
                        r[g]["conds"].append({"group": {"logic": logic, "conds": [c for c in cs if "group" not in c]}})
                else:
                    r[g].update(enabled=True, logic=logic, conds=cs)
                j = " Y " if logic == "all" else " O "
                w.ok.append(f"{CR.GROUPS[g]}: {j.join(CR.cond_text(c) for c in CR.validate({**r, g: {'enabled': True, 'logic': logic, 'conds': cs}})[g]['conds'])}")
            if g == targets[0]:
                unknown += bad
        if meaningful(re.sub("|".join(rx for rx, _ in MARKETS), " ", rest.replace("§", " "))):
            unknown += [x.strip(" ,") for x in re.split(SENT, rest.replace("§", " ")) if meaningful(x)]
    if pre is not None or (clean and meaningful(re.sub("|".join(rx for rx, _ in MARKETS), " ", first.replace("§", " ")))):
        unknown += [x.strip(" ,") for x in re.split(SENT, first.replace("§", " ")) if meaningful(re.sub("|".join(rx for rx, _ in MARKETS), " ", x))]
    # ---- una estrategia conocida dicha por su nombre
    if not r["long"]["conds"] and not r["short"]["conds"]:
        n = normalize(text)
        tpl = ("orb" if re.search(r"ruptura|rango de apertura|opening range|breakout|\borb\b", n) else "noise" if re.search(r"zona de ruido|noise (?:zone|area)", n)
               else "ema" if re.search(r"cruce de (?:las )?medias|moving average cross", n) else "rsi" if re.search(r"\brsi\b|rebote|sobrevend|oversold|mean reversion", n) else "vwap" if re.search(r"\bvwap\b", n) else None)
        if tpl:
            t = CR.from_template(tpl, r["und"])
            for g in ("long", "short", "exit_long", "exit_short"):
                if not r[g]["conds"]:
                    r[g] = t[g]
            if "eval" not in w.given:
                r["eval"] = t["eval"]
            got_any = True
            w.ok.append(f"Estrategia conocida: {CR.TEMPLATES[tpl]['label']}")
            unknown = [u for u in unknown if not re.search(r"ruptura|rango|opening|breakout|orb\b|zona|noise|cruce|medias?|rsi|rebote|vwap|sobrevend|oversold", u)]
    if opposite:
        if r["long"]["conds"] and not r["short"]["conds"]:
            r["short"].update(enabled=True, logic=r["long"]["logic"], conds=[mirror(c) for c in r["long"]["conds"]])
        if r["exit_long"]["conds"] and not r["exit_short"]["conds"]:
            r["exit_short"].update(enabled=True, logic=r["exit_long"]["logic"], conds=[mirror(c) for c in r["exit_long"]["conds"]])
    extra = list(w.extra.get("filters", []))
    num = lambda v: {"kind": "number", "value": v}  # noqa: E731
    if w.extra.get("only_days"):
        ds = sorted(w.extra["only_days"])
        one = lambda n: {"group": {"logic": "all", "conds": [{"left": {"kind": "weekday"}, "op": ">=", "right": num(n)}, {"left": {"kind": "weekday"}, "op": "<=", "right": num(n)}]}}  # noqa: E731
        if len(ds) == 1:
            extra += one(ds[0])["group"]["conds"]
        elif ds == list(range(ds[0], ds[-1] + 1)):
            extra += [{"left": {"kind": "weekday"}, "op": ">=", "right": num(ds[0])}, {"left": {"kind": "weekday"}, "op": "<=", "right": num(ds[-1])}]
        else:  # sueltos: se quitan los que no
            extra += [{"group": {"logic": "any", "conds": [{"left": {"kind": "weekday"}, "op": "<", "right": num(n)}, {"left": {"kind": "weekday"}, "op": ">", "right": num(n)}]}} for n in range(1, 6) if n not in ds]
    for n in sorted(w.extra.get("not_days", ())):
        extra.append({"group": {"logic": "any", "conds": [{"left": {"kind": "weekday"}, "op": "<", "right": num(n)}, {"left": {"kind": "weekday"}, "op": ">", "right": num(n)}]}})
    for g in ("long", "short"):
        if r[g]["conds"] and extra:
            if r[g]["logic"] == "any" and len(r[g]["conds"]) > 1:
                flat = [c for c in r[g]["conds"] if "group" not in c]
                if len(flat) < len(r[g]["conds"]):
                    w.notes.append("Con condiciones unidas por «o» y más filtros, revisa las reglas de abrir.")
                r[g]["conds"] = [{"group": {"logic": "any", "conds": flat or r[g]["conds"][0]["group"]["conds"]}}]
            r[g]["logic"] = "all"
            r[g]["conds"] += copy.deepcopy(extra)
    r["long"]["enabled"], r["short"]["enabled"] = bool(r["long"]["conds"]), bool(r["short"]["conds"])
    crossing = any(c["op"].startswith("crosses") for g in ("long", "short", "exit_long", "exit_short") for c in CR.iter_conds(r[g]["conds"]))
    if "eval" not in w.given and got_any:
        r["eval"].update(mode="every", every_min=max(1 if crossing else 5, r["timeframe"]))
        if crossing:
            w.notes.append("Mira las reglas cada minuto: los cruces se ven en la vela en que pasan.")
    if "stop_loss" not in w.given:
        w.notes.append(f"No has dicho un stop de pérdida: pongo el {r['protect']['stop_loss'] * 100:g} %.")
    if not got_any:
        w.notes.append("No he entendido ninguna regla para abrir operaciones. Prueba con frases como «compra cuando el RSI baje de 30».")
    if r["short"]["conds"] and not CR.UNDERLYINGS[r["und"]]["pairs"][r["leverage"]][1]:
        w.notes.append(f"{r['und']} no tiene ETF inverso con ese apalancamiento: solo compras.")
    rules = CR.validate(r)
    if rules["entry"]["mode"] != r["entry"]["mode"] or (r["protect"]["tp_limit"] and not rules["protect"]["tp_limit"]):
        w.notes.append("Con cripto no hay órdenes límite aquí: compra y vende como siempre.")
    unknown = list(dict.fromkeys(re.sub(r"\s+", " ", u.replace("§", " ")).strip(" ,.;:") for u in unknown))
    return {"rules": rules, "markets": syms[1:1 + 7], "capital": w.extra.get("capital"), "signals_only": bool(w.extra.get("signals_only")), "ok": list(dict.fromkeys(w.ok)),
            "unknown": [u for u in unknown if u], "notes": w.notes, "found": got_any, "describe": CR.describe(rules), "issues": CR.issues(rules),
            "name": ("Bot " + CR.UNDERLYINGS[rules["und"]]["label"].split(" (")[0])[:40]}
