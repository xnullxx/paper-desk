# Paper Desk · el código (qqqbots)

Bots intradía que operan fracciones de ETFs apalancados en la **cuenta paper de Alpaca** (dinero simulado), con
un panel web en `http://127.0.0.1:8050` y avisos y comandos por Telegram. Todas las posiciones se cierran el
mismo día: nunca se mantiene nada de un día para otro.

> Es una herramienta para experimentar con dinero simulado. No es asesoramiento financiero ni promete ganancias:
> la mayoría de estrategias intradía pierden después de costes. Simula y valida antes de fiarte de nada.

## Los bots

**Bots fijos (zona de ruido)**: idea de Zarattini, Aziz y Barbon (2024). Cada día la zona normal del índice es la
apertura (o el cierre de ayer) ± el movimiento medio desde la apertura a esa hora en los últimos N días. En cada
comprobación, si el índice está por encima del techo compra el ETF alcista; si está por debajo del suelo, el
inverso. Siempre vende antes del cierre. Cada bot se configura entero desde **Ajustes → Configurar estrategia**
(cuándo comprar y cerrar, stop, objetivo, stop que sigue al precio, horas, tamaño, apalancamiento…), con
simulación antes de guardar.

**Bots creados**: en la pestaña **Crear bots** se arma un bot desde cero con reglas propias (indicadores,
condiciones de compra a la subida o a la baja, salidas y protecciones) sobre QQQ, SPY, IWM, DIA o SOXX y sus ETFs
1x/2x/3x. Se simula con años de velas reales y se comprueba si las reglas ganan tanto en los años antiguos como en
los 2 últimos. Al activarlo empieza a operar en paper sin reiniciar nada.

## Tus estrategias, solo en tu ordenador

Qué bots fijos hay y su configuración por defecto salen de **`privado/estrategias.json`**, una carpeta que no se
sube nunca al repositorio (está en `.gitignore`). Si no existe, se usa el ejemplo
[`ejemplos/estrategias.json`](ejemplos/estrategias.json): un bot con la configuración neutra del estudio, sin
optimizar. Para tener los tuyos, copia el ejemplo a `privado/estrategias.json` y cámbialo:

```json
{
 "bots": {
  "mi_bot": {"name": "Mi bot", "tab": "QQQ", "und": "QQQ", "color": "#38bdf8", "tag": "🔵 ",
             "config": {"lookback": 20, "checks": ["10:00", "12:00"], "stop_loss": 0.05, "leverage": 3}}
 },
 "templates": {"mi_plantilla": {"label": "Mi plantilla", "help": "…", "rules": {"…": "…"}}}
}
```

- La clave de cada bot (`mi_bot`) es también el nombre de su base de datos: si la cambias, empieza de cero.
- En `config` va cualquier campo de `NoiseConfig` ([noise_rules.py](noise_rules.py)); lo que no pongas toma el
  valor neutro. Esa es la configuración que restaura «Volver a la configuración por defecto» del panel.
- Las plantillas de `templates` aparecen en el creador de bots junto a las públicas.

## Uso

```powershell
.\qqq.cmd run              # bots en vivo (paper) + panel
.\qqq.cmd dashboard        # solo el panel
.\qqq.cmd telegram-setup   # conecta tu chat de Telegram (escribe antes /start a tu bot)
.\qqq.cmd check            # comprueba las claves de Alpaca y la cuenta paper
```

Instalación: `python -m venv .venv` y `.\.venv\Scripts\pip install -r qqqbots\requirements.txt`.

## Conectar tus cuentas (Ajustes → Conexiones)

Cada persona usa sus propias claves. Arranca con `.\qqq.cmd run`, abre el panel y, mientras falte algo, un aviso
arriba lleva a **Ajustes → Conexiones**:

1. **Alpaca** (obligatorio): en alpaca.markets elige *Paper Trading* → *API Keys* → *Generate New Keys* y pega
   la clave (empieza por `PK`) y el secreto. El panel las comprueba contra la cuenta paper antes de guardarlas;
   las claves de una cuenta real (`AK…`) se rechazan. Los bots empiezan a usarlas sin reiniciar. No se puede
   cambiar de cuenta con operaciones abiertas.
2. **Telegram** (opcional): crea un bot con @BotFather (`/newbot`), pega su token, abre tu bot, pulsa *Iniciar*
   y luego *Buscar mi chat*. Desde ese momento solo responde a tu chat.

Las claves se guardan en el `.env` de tu ordenador y nunca vuelven a mostrarse en el panel (solo sus 4 últimos
caracteres). El panel solo escucha en `127.0.0.1` y rechaza cambios que no vengan de su propia página. También
se pueden escribir a mano en `.env`: `ALPACA_API_KEY`, `ALPACA_SECRET_KEY`, `ALPACA_PAPER=true`,
`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, y opcionalmente `DASHBOARD_HOST` / `DASHBOARD_PORT`.

## Telegram

Llega un aviso en cada compra y venta, otro si algo falla, y un resumen al cierre. Comandos (solo responde al
chat de `TELEGRAM_CHAT_ID`):

| Comando | Qué hace |
|---|---|
| `/estado` | Capital, resultado de hoy y posición abierta de cada bot |
| `/pausa` | Ningún bot abre operaciones nuevas (las abiertas siguen con sus stops) |
| `/reanudar` | Vuelven a operar |
| `/cerrar si` | Vende ya todo lo abierto y pausa los bots |
| `/ayuda` | Lista de comandos |

## Archivos

| Archivo | Qué es |
|---|---|
| `engine.py` | Bucle en vivo: velas de cada índice cada minuto, precios cada ~2 s, salud del programa |
| `strategies.py`, `ejemplos/` | Qué bots fijos hay y su configuración: `privado/estrategias.json` o el ejemplo |
| `noise_live.py` | Bot de zona de ruido en vivo (órdenes, posición, stops, estado, avisos) |
| `noise_rules.py` | Configuración y reglas de zona de ruido; las mismas para el bot en vivo y la simulación |
| `custom_rules.py` / `custom_bots.py` | Reglas, simulación y comprobación de los bots creados; su registro y bot en vivo |
| `noise.py` | Velas de 1 min con caché en disco, calendario del mercado, historia reciente |
| `market.py` | Velas diarias ajustadas (caché), volatilidad, tamaño por volatilidad, días de la Fed, comprar y mantener |
| `costs.py` | Modelos de costes de la simulación (simple, realista, pesimista) |
| `metrics.py`, `lab.py` | Sharpe, Sortino, tramos de 6 meses, informe de la simulación y prueba de sensibilidad |
| `data/fomc.json` | Fechas de decisión de la Fed 2017–2027 (federalreserve.gov) |
| `broker_alpaca.py` | Órdenes de fracciones (límite paciente, venta urgente) y precios en Alpaca |
| `store.py` | Una base SQLite por bot: capital, operaciones, velas, decisiones, estado, avisos |
| `telegram.py` | Avisos y comandos |
| `connections.py`, `static/conn.js` | Ajustes → Conexiones: comprobar y guardar las claves de cada persona |
| `web.py`, `web_noise.py`, `web_custom.py`, `static/` | Panel |

Datos en `qqqbots_data/` (no se sube): una base `.db` por bot, `system.db` (salud
del programa), `custom_bots.json` (bots creados), `minute_cache/` (velas para simular) y `calendar.json`.

Pruebas: `.\.venv\Scripts\python.exe -m unittest tests.test_qqqbots -v`
