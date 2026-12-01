# Paper Desk

**Bots de trading intradía de código abierto para ETFs: créalos sin programar, simúlalos con años de datos reales
y ponlos a operar en una cuenta paper de Alpaca, con tan solo $100.**

![Licencia MIT](https://img.shields.io/badge/licencia-MIT-green)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Alpaca paper](https://img.shields.io/badge/Alpaca-cuenta%20paper-yellow)
![Contribuciones bienvenidas](https://img.shields.io/badge/contribuciones-bienvenidas-brightgreen)
[![Pruebas](https://github.com/xnullxx/paper-desk/actions/workflows/tests.yml/badge.svg)](https://github.com/xnullxx/paper-desk/actions/workflows/tests.yml)
![Versión 1.0.0](https://img.shields.io/badge/versi%C3%B3n-1.0.0-informational)

---

## ¿Qué es?

Muchos servicios de bots de trading cobran una suscripción mensual, son una caja negra (no sabes qué reglas siguen)
y no te dejan comprobar si su estrategia habría funcionado en el pasado. **Paper Desk es una alternativa de código
abierto y gratuita**: tú ves y controlas cada regla, la pruebas contra años de datos reales antes de arriesgar nada y
la ejecutas en tu propio ordenador, con tus propias claves.

En concreto, el programa:

1. **Vigila un mercado** (Nasdaq-100, S&P 500, sectores, oro, bonos, acciones grandes o Bitcoin/Ether) minuto a
   minuto durante la sesión de Nueva York.
2. **Decide según tus reglas** si el índice va a seguir subiendo o bajando.
3. **Opera con ETFs**: compra el ETF alcista del índice si cree que sube, o el ETF inverso si cree que baja (así se
   puede "apostar a la baja" sin ventas en corto). Puede usar ETFs sin apalancar, 2x o 3x.
4. **Usa fracciones de acción**, así que funciona con capitales pequeños (desde $1 por orden).
5. **Cierra todo antes del final del día**, salvo que en un bot tuyo elijas mantener de un día para otro.
6. **Te lo cuenta todo** en un panel web (en español o en inglés, también en el móvil) y, si quieres, por Telegram,
   Discord, correo o avisos push.

Todo funciona sobre la **cuenta paper de Alpaca**, que es gratuita y usa dinero simulado con precios reales.

> ⚠️ **Aviso importante.** Es una herramienta para aprender y experimentar con dinero simulado. **No es asesoramiento
> financiero y no promete ganancias.** La mayoría de estrategias intradía pierden dinero después de costes, y que una
> estrategia haya ganado en el pasado no garantiza que vaya a ganar en el futuro. El programa solo opera en la cuenta
> paper y rechaza las claves de una cuenta real.

---

## Índice

- [Qué puedes hacer](#qué-puedes-hacer)
- [Cómo funciona, paso a paso](#cómo-funciona-paso-a-paso)
- [Requisitos](#requisitos)
- [Instalación](#instalación) (Windows, Mac/Linux, Docker)
- [Primer arranque: conectar tus cuentas](#primer-arranque-conectar-tus-cuentas)
- [Uso](#uso)
- [Tus estrategias se quedan en tu ordenador](#tus-estrategias-se-quedan-en-tu-ordenador)
- [Estrategias en Python](#estrategias-en-python)
- [Copias de seguridad, registro y versiones](#copias-de-seguridad-registro-y-versiones)
- [Estructura del proyecto](#estructura-del-proyecto)
- [Preguntas frecuentes](#preguntas-frecuentes)
- [Contribuir](#contribuir)
- [Donaciones](#donaciones)
- [Licencia](#licencia)

---

## Qué puedes hacer

| | |
|---|---|
| 🎬 **Demo** | `qqq.cmd demo` (o el botón del panel): todo el panel con un mercado inventado, sin cuenta ni claves. |
| 🧱 **Crear bots sin código** | Reglas por bloques del tipo *"SI el precio cruza hacia arriba el VWAP Y son más de las 10:00, ENTONCES compra"*. |
| 💬 **O con tus palabras** | Escribes *"compra cuando el RSI baje de 30 y cierra cuando suba de 55"* y te dice qué ha entendido y qué no. Se lee en tu ordenador, sin servicios de IA. |
| 🗺️ **Varios mercados a la vez** | Las mismas reglas en hasta 8 mercados, cada uno con su dinero e historial. |
| 🎯 **Órdenes límite y de un día para otro** | Entrar con una orden límite, dejar el objetivo puesto y, si quieres, mantener la operación varios días. |
| 🌎 **22 mercados** | Índices (QQQ, SPY, IWM, DIA), sectores (semiconductores, tecnología, financieras, energía, biotecnología, China), oro, bonos, 8 acciones grandes con sus ETFs 1x, 2x o 3x, y Bitcoin y Ether (en el horario de la bolsa). |
| 🧩 **Reglas potentes** | Fórmulas (*apertura + 2 × ATR*), grupos *A Y (B O C)*, "hace N minutos", "durante N minutos", stop según el ATR, stop a precio de compra, venta parcial y entrada con retroceso. |
| 🐍 **O tu propio código** | Si las reglas se quedan cortas, una estrategia en Python (`decide()`) que se simula y opera igual. |
| 📡 **TradingView** | Un bot puede operar con las alertas de tu estrategia de TradingView (webhook con clave secreta). |
| 📈 **Simular con datos reales** | Repite el pasado minuto a minuto (desde 2017) con exactamente tus reglas, con costes simples, realistas, pesimistas o **medidos** (horquillas reales de cada ETF y llenado parcial). |
| 📊 **Métricas de verdad** | Ratio de Sharpe y de Sortino, rentabilidad y volatilidad anual, peor caída… y la comparación con **comprar y mantener** el índice. |
| 🔍 **Comprobar si la estrategia aguanta** | Años antiguos frente a los 2 últimos, resultado de cada semestre y **prueba de sensibilidad** para detectar reglas que solo funcionaron por casualidad. |
| 🧪 **Investigación** | Monte Carlo, resultado por tipo de día, por hora y por día de la semana, Sharpe ajustado por el número de pruebas, **optimización walk-forward** y **cartera** de varios bots con correlaciones. |
| 🗓️ **Más datos** | Pre-apertura (4:00–9:15), días de resultados de empresas, IPC y empleo (para no operar esos días) y reuniones de la Fed. |
| ▶️ **Repetir un día** | Cualquier operación simulada se puede ver minuto a minuto, con lo que el bot "veía" en cada momento. |
| 🔁 **Compartir bots** | Exporta un bot a un archivo `.paperdesk.json` e impórtalo en otro ordenador. |
| 🤖 **Operar en vivo (paper)** | Los bots compran y venden solos en tu cuenta paper de Alpaca, con stops vigilados cada ~2 segundos (y, si quieres, también puestos dentro de Alpaca). |
| 📣 **Modo "solo avisar"** | El bot decide igual pero no envía órdenes: te avisa de cada compra y venta que haría. |
| 🛡️ **Riesgo** | Pérdida máxima por día, semana y mes (de la cuenta y de cada bot), dinero invertido a la vez, aviso de apuestas repetidas, reparto del dinero y pausa del bot que se aleja de su simulación. |
| 🕰️ **Versiones** | Cada cambio de reglas queda apuntado con lo que ganó mientras se usó, y se puede volver a cualquiera. |
| 🔄 **Funciona solo** | Supervisor que lo vuelve a arrancar si se cae, arranque al encender el ordenador e informe diario "real frente a simulado". |
| 💰 **Capital propio por bot** | Cada bot tiene su dinero (por ejemplo $100) y puede reinvertir lo ganado cada día. |
| 🖥️ **Panel web** | En español o en inglés, tema oscuro o claro; se instala como app y se puede abrir desde el móvil (con código de acceso). |
| 📒 **Diario e informes** | Notas y etiquetas en cada operación (y cuánto ganas con cada etiqueta); informes semanales y mensuales, PDF y CSV para impuestos. |
| 🔄 **Actualizar con un botón** | Con copia de seguridad, y si la versión nueva no funciona en tu ordenador vuelve sola a la anterior. |
| 🏦 **Otros brókeres** | Además de Alpaca: una cuenta simulada en tu ordenador y Tradier (cuenta de pruebas, sin probar con una cuenta real suya). |
| 📱 **Telegram, push, Discord y correo** | Avisos de cada compra y venta, resumen diario y comandos como `/estado`, `/pausa` o `/cerrar`. |
| 🔒 **Tus claves y estrategias, solo tuyas** | Todo se guarda en tu ordenador; el repositorio no contiene ninguna estrategia privada. |

---

## Cómo funciona, paso a paso

```mermaid
flowchart LR
    A[Alpaca<br/>velas de 1 min] --> B[Motor<br/>cada minuto]
    B --> C{¿Qué dicen<br/>las reglas?}
    C -- comprar --> D[ETF alcista]
    C -- a la baja --> E[ETF inverso]
    C -- nada --> B
    D --> F[Vigilancia cada ~2 s<br/>stops, objetivo, cierre del día]
    E --> F
    F --> G[Venta]
    G --> H[(Base de datos<br/>del bot)]
    H --> I[Panel web]
    H --> J[Telegram]
```

### 1. Los datos

El programa descarga velas de 1 minuto del índice y de sus ETFs desde la API de datos de Alpaca (gratuita con la
cuenta). Para simular guarda una caché en disco con varios años de historia, y usa el calendario oficial del mercado
para saber qué días cierra antes (a las 13:00).

### 2. Las reglas

Hay dos tipos de bots:

**Bots fijos de "zona de ruido".** Se basan en un estudio publicado (Zarattini, Aziz y Barbon, 2024, *"Beat the
Market: An Effective Intraday Momentum Strategy"*). La idea: cada día el índice tiene una **zona normal** alrededor
de la apertura, calculada con cuánto suele moverse desde la apertura hasta cada hora en los últimos días:

```
techo = max(apertura, cierre de ayer) × (1 + movimiento medio a esta hora)
suelo = min(apertura, cierre de ayer) × (1 − movimiento medio a esta hora)
```

Dentro de la zona, el movimiento se considera "ruido" y el bot no hace nada. Si en una de las comprobaciones el
índice está **por encima del techo**, compra el ETF alcista; si está **por debajo del suelo**, el inverso. Todo se
configura desde el panel: horas de comprobación, días de historia, ancho de la zona, stops, objetivo, apalancamiento…

**Bots creados por ti.** Con el creador de bots eliges:

- **Mercado y ETFs**: índices (QQQ, SPY, IWM, DIA), sectores y países (SOXX, XLK, XLF, XLE, XBI, FXI), oro (GLD),
  bonos (TLT) y acciones (NVDA, TSLA, AAPL, MSFT, AMZN, META, GOOGL, AMD), con sus ETFs 1x, 2x o 3x cuando existen.
  Los que no tienen ETF inverso solo pueden comprar.
- **Cuándo comprar** y **cuándo apostar a la baja**: condiciones del tipo `[indicador] [comparación] [indicador o
  valor]`, unidas con "Y" o con "O". Indicadores disponibles:
  - *Del día*: precio, apertura, cierre de ayer, máximo y mínimo del día, VWAP, rango de apertura, techo y suelo de la
    zona de ruido, cambio desde la apertura o en los últimos minutos, hueco de apertura, volumen relativo, hora y día.
  - *Técnicos*: medias EMA y SMA, RSI, bandas de Bollinger, MACD (línea, señal e histograma) y ATR.
  - *Días anteriores*: máximo y mínimo de ayer, máximo y mínimo de los últimos N días, media de N días, volatilidad
    y ATR diario.
  - *Otros mercados*: tendencia (frente a su media de N días) y volatilidad de SPY, QQQ, IWM, DIA, SOXX, TLT o GLD.
    Por ejemplo, "solo comprar si el S&P 500 está por encima de su media de 50 días" o "no operar si la volatilidad
    del mercado pasa del 30 %" (un VIX aproximado).
  - *De la operación abierta*: ganancia y minutos dentro.
- **Velas de 1, 5 o 15 minutos** para los indicadores técnicos.
- **Cuándo cerrar** cada operación (con sus propias condiciones).
- **Cada cuánto decide**: cada N minutos o a horas fijas, y entre qué horas puede abrir operaciones.
- **Protecciones**: stop de pérdida, objetivo de ganancia (si quieres, como orden límite), stop que sigue al precio,
  tiempo máximo en la operación y minutos antes del cierre en los que vende. Opcional: mantenerla hasta N días (con la
  bolsa cerrada ningún stop funciona).
- **Cómo entra**: al momento, esperando un retroceso o con una orden límite por debajo del precio.
- **Límites y tamaño**: operaciones por día, pausa tras cerrar, volver a entrar o no tras un stop, qué parte del
  capital usa y, si quieres, **tamaño según la volatilidad**: los días muy movidos usa menos dinero y los tranquilos
  más, para que el riesgo sea parecido cada día (como en el estudio original).
- **Días sin operar**: los días de reunión de la Fed (calendario oficial 2017–2027 incluido) y las fechas que
  elijas, por ejemplo días de datos de inflación o de empleo.

Hay plantillas para empezar (zona de ruido, ruptura del rango de apertura, cruce del VWAP, cruce de medias y RSI
extremo). Todos los indicadores se calculan **solo con datos pasados**, así que la simulación y el bot en vivo
deciden exactamente igual.

### 3. La simulación y la comprobación

Antes de activar un bot puedes simularlo en el último mes, 3 meses, 6 meses, 1 año, 3 años o 10 años. La simulación:

- Repite cada día minuto a minuto con las mismas reglas que usará el bot en vivo.
- Calcula los costes con el modelo que elijas:
  - **Simple**: un céntimo en contra en cada compra y venta, al momento.
  - **Realista** (por defecto): horquilla según la liquidez del ETF, su precio y la hora (más cara al abrir y al
    cerrar), y la orden se ejecuta en el minuto siguiente a la decisión, como en vivo.
  - **Pesimista**: el doble de horquilla y algo de deslizamiento.
  - **Medido**: la horquilla real de cada ETF según la hora, medida con cotizaciones de las últimas 5 sesiones, y
    llenado parcial (como mucho el 10 % de lo que se negocia en cada minuto).
- Puede reinvertir lo ganado cada día o mantener el capital fijo.
- Te muestra el capital día a día, cada operación, el porcentaje de aciertos, la peor caída, el **ratio de Sharpe y de
  Sortino**, la rentabilidad y la volatilidad anual, los días con operaciones y el mejor y el peor día.
- Lo compara con **comprar y mantener** el índice en el mismo periodo (también dibujado en el gráfico): si la
  estrategia gana menos que no hacer nada, te lo dice.

Después viene la **comprobación**, con toda la historia disponible y capital fijo:

1. **Años antiguos frente a los 2 últimos.** La estrategia **"pasa"** solo si gana en los dos tramos con más
   ganancias que pérdidas. Si gana en uno y pierde en el otro, probablemente fue suerte o dejó de funcionar.
2. **En el tiempo**: el resultado de cada semestre en un gráfico de barras. **"Constante"** si gana en la mayoría de
   semestres y la ganancia está repartida; **"irregular"** o **"inestable"** si depende de unos pocos.
3. **Prueba de sensibilidad** (botón aparte): vuelve a simular cambiando cada número importante (días, medias,
   stops…) un 25 % arriba y abajo. **"Robusta"** si sigue ganando con todos los retoques; **"frágil"** si el resultado
   se hunde con cambios pequeños, que es la señal típica de una estrategia ajustada a la suerte del pasado.

### 4. La ejecución en vivo

Mientras el mercado está abierto, el motor:

1. **Cada minuto** descarga las velas nuevas de cada índice y se las pasa a sus bots para que decidan.
2. **Al comprar**, intenta entrar con paciencia: primero al precio medio entre comprador y vendedor y, por pasos,
   hasta el precio de venta. Si nada entra, no opera.
3. **Cada ~2 segundos** revisa el precio de las posiciones abiertas: stop de pérdida, objetivo, stop que sigue al
   precio, tiempo máximo y la venta antes del cierre.
4. **Al vender**, lo intenta dos veces con orden limitada y, si no entra, con orden a mercado.
5. **Cada 5 minutos** compara las posiciones de Alpaca con las que creen tener los bots y avisa si no cuadran.
6. **Vigila** que lleguen velas y que no haya errores seguidos, y te avisa por Telegram si algo falla.

Si un bot falla, avisa una vez y los demás siguen funcionando. Si reinicias el programa, cada bot recupera la posición
que tenía abierta, con su stop, su máximo y sus órdenes puestas.

### 5. El dinero de cada bot

Cada bot tiene su propio capital inicial. Con **"reinvertir"** activo, el capital de cada día es el inicial más todo
lo ganado o perdido hasta ayer; sin él, opera siempre con el capital inicial. Las órdenes usan fracciones de acción
(con 4 decimales), así que $100 alcanzan para cualquier ETF.

### 6. Seguridad

- **Solo cuenta paper**: el programa rechaza las claves de una cuenta real.
- **Las claves se quedan en tu ordenador**, en el archivo `.env`, y el panel nunca las vuelve a mostrar enteras.
- **El panel solo escucha en tu ordenador** (`127.0.0.1`) y rechaza peticiones que no vengan de su propia página.
  El acceso desde el móvil está apagado por defecto; si lo activas, pide un código de acceso y limita los intentos.
  Desde fuera de casa, cifrado con Tailscale y sin abrir nada en el router.
- **El registro del programa nunca guarda claves**: se cambian por `***`.
- **Telegram solo obedece a tu chat.** Cerrar todas las posiciones pide confirmación.

---

## Requisitos

- **Windows 10 u 11, macOS o Linux** (o cualquier sitio con Docker).
- **Python 3.10 o superior** ([python.org](https://www.python.org/downloads/)). Al instalarlo en Windows, marca
  *"Add Python to PATH"*.
- **Una cuenta gratuita de Alpaca** ([alpaca.markets](https://alpaca.markets)). Solo se usa su cuenta paper.
- **Telegram** (opcional), si quieres avisos en el móvil.
- El ordenador tiene que estar **encendido y con el programa abierto** durante la sesión del mercado (9:30–16:00 de
  Nueva York) para que los bots operen.

---

## Instalación

**La forma fácil en Windows**: cuando haya una versión publicada, baja `PaperDesk-Setup-X.Y.Z.exe` de
[Releases](https://github.com/xnullxx/paper-desk/releases). Trae su propio Python, se instala solo para tu usuario (sin
permisos de administrador) y se actualiza desde el panel. No está firmado con un certificado: Windows avisará la primera
vez (*Más información → Ejecutar de todas formas*); puedes comprobar su suma con `SHA256SUMS.txt`.

**Desde el código** (Windows, Mac y Linux):

**1. Descarga el proyecto.** Con Git:

```powershell
git clone https://github.com/xnullxx/paper-desk.git
cd paper-desk
```

O sin Git: pulsa **Code → Download ZIP** en esta página, descomprímelo y abre una terminal en esa carpeta.

**2. Instálalo.**

- **Windows**: doble clic en **`instalar.cmd`**. Crea el entorno de Python, instala lo necesario y pone un acceso
  **Paper Desk** en el escritorio. Se puede volver a ejecutar sin miedo.
- **Mac o Linux**: `chmod +x instalar.sh qqq.sh && ./instalar.sh`

**3. Arráncalo**: doble clic en **Paper Desk** en el escritorio (o `.\qqq.cmd supervise --open`; en Mac/Linux
`./qqq.sh supervise --open`). Se abre el panel en **http://127.0.0.1:8050**.

`supervise` lo vuelve a arrancar solo si se cae o se cuelga; `run` lo arranca sin supervisor.

<details>
<summary><b>A mano</b> (sin el instalador)</summary>

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r qqqbots\requirements.txt
.\qqq.cmd run
```

En macOS o Linux: `python3 -m venv .venv`, `.venv/bin/pip install -r qqqbots/requirements.txt` y `./qqq.sh run`.
</details>

<details>
<summary><b>Con Docker</b> (servidor, NAS…; experimental)</summary>

```bash
mkdir -p qqqbots_data privado
docker compose up -d
docker compose logs -f      # la primera vez sale aquí el código de acceso al panel
```

Abre http://127.0.0.1:8050 y escribe el código. Los datos, el registro, las copias y el `.env` con tus claves
quedan en `qqqbots_data/` (fuera del contenedor); tus estrategias en `privado/`. Por defecto el panel solo se ve
desde la misma máquina: en `docker-compose.yml` está cómo abrirlo a tu red. Nunca lo abras a internet.
</details>

---

## Primer arranque: conectar tus cuentas

La primera vez, el panel te muestra un aviso para conectar tu cuenta. Ve a **Ajustes → Conexiones**.

### Alpaca (obligatorio)

1. Entra en [alpaca.markets](https://alpaca.markets) y crea una cuenta gratuita.
2. Arriba a la izquierda, cambia a **Paper Trading**.
3. Busca **API Keys** y pulsa **Generate New Keys**.
4. Copia la **clave** (empieza por `PK`) y el **secreto**. El secreto solo se muestra una vez.
5. Pégalos en **Ajustes → Conexiones → Alpaca** y pulsa **Comprobar y guardar**.

El panel comprueba las claves contra tu cuenta paper, te muestra el saldo y los bots empiezan a usarlas al momento,
sin reiniciar.

### Telegram (opcional)

1. En Telegram, abre **@BotFather**, escribe `/newbot` y ponle un nombre a tu bot.
2. BotFather te da un **token** (como `123456789:AAH…`). Pégalo en **Ajustes → Conexiones → Telegram** y pulsa
   **Comprobar y guardar**.
3. Abre tu bot en Telegram y pulsa **Iniciar** (o escríbele "hola").
4. Vuelve al panel y pulsa **Buscar mi chat**. Te llegará un mensaje de confirmación.

### Otras conexiones (opcionales)

- **Calendario de eventos**: los días de resultados de cada acción se descargan solos (Yahoo Finance). Para los del
  IPC y el empleo hace falta una clave gratuita de [FRED](https://fred.stlouisfed.org/docs/api/api_key.html).
- **Discord**: un webhook de un canal tuyo (ajustes del canal → Integraciones → Webhooks).
- **Correo**: cualquier cuenta con SMTP. En Gmail, `smtp.gmail.com`, puerto 587 y una *contraseña de aplicación*.

Todo se comprueba antes de guardarse (con un mensaje de prueba) y se queda en tu `.env`.

> También puedes poner las claves a mano: copia `.env.example` como `.env` y rellénalo.

---

## Uso

### El panel

| Pestaña | Qué tiene |
|---|---|
| **Resumen** | Capital total, resultado de hoy, posiciones abiertas, el estado de cada bot y lo último que ha pasado. |
| **Una pestaña por bot fijo** | Gráfico del día con la zona normal del índice, cada comprobación y su decisión, operaciones y capital. |
| **Crear bots** | El creador de bots: plantillas, reglas, simulación, comprobación y el botón para activarlo en paper. |
| **Historial** | Capital de cada bot día a día, cartera simulada, resultado mes a mes, comparación entre bots y **diario de operaciones**. |
| **Ajustes** | Conexiones, riesgo de la cuenta, copias de seguridad, registro, avisos, informes, acceso desde el móvil y la configuración de cada bot. |

Arriba a la derecha están el idioma (**ES / EN**), el tema claro u oscuro, los avisos del navegador y **Cerrar todo**,
que vende todas las posiciones abiertas y pausa los bots.

### Desde el móvil

En **Ajustes → Acceso desde el móvil** activa el acceso, reinicia el programa y abre en el móvil la dirección que
aparece (misma Wi-Fi), con el código de acceso. En el menú del navegador, **Añadir a pantalla de inicio** lo deja
como una app.

**Fuera de casa**: instala [Tailscale](https://tailscale.com) (gratis) en el ordenador y en el móvil y enciende **Acceso
seguro con Tailscale** en la misma pantalla. Te da una dirección https que solo ven tus aparatos y que además pide el
código. **No abras el puerto en el router**.

### Crear tu primer bot

1. Ve a **Crear bots**, ponle un nombre y elige un índice y una plantilla (o "En blanco").
2. Ajusta las reglas: cuándo comprar, cuándo apostar a la baja, cuándo cerrar y las protecciones.
3. Pulsa **Simular** y mira el resultado y la **comprobación**.
4. Pulsa **Probar** en la prueba de sensibilidad para ver si aguanta retoques.
5. Si te convence, pulsa **Activar en paper**. El programa lo pone en marcha en menos de un minuto.

Para compartir un bot, pulsa **Exportar** en su editor: se descarga un archivo `.paperdesk.json` con sus reglas
(nunca con claves ni dinero). En **Crear bots → Importar un bot** se carga ese archivo, y el bot se crea apagado.

### Telegram

| Comando | Qué hace |
|---|---|
| `/estado` | Capital, resultado de hoy y posición abierta de cada bot |
| `/pausa` | Ningún bot abre operaciones nuevas (las abiertas siguen con sus stops) |
| `/reanudar` | Los bots vuelven a operar |
| `/cerrar si` | Vende ya todo lo abierto y pausa los bots |
| `/ayuda` | Lista de comandos |

### Línea de comandos

```powershell
.\qqq.cmd supervise --open # bots en vivo (paper) + panel, con reinicio automático, y abre el navegador
.\qqq.cmd run              # lo mismo sin supervisor
.\qqq.cmd autostart on     # arrancar solo al iniciar sesión en Windows (off / status)
.\qqq.cmd app              # lo arranca en segundo plano, sin ventana, y abre el panel
.\qqq.cmd stop             # lo cierra
.\qqq.cmd demo             # el panel con datos inventados, sin cuenta ni claves
.\qqq.cmd dashboard        # solo el panel, sin operar
.\qqq.cmd check            # comprueba la conexión con Alpaca
.\qqq.cmd telegram-setup   # conecta Telegram desde la terminal
.\qqq.cmd backup           # copia de seguridad ahora
.\qqq.cmd restore          # lista las copias; restore CARPETA vuelve a una (con el programa parado)
.\qqq.cmd plugins          # estrategias en Python disponibles
.\qqq.cmd --version        # versión instalada
```

En Mac/Linux, igual con `./qqq.sh`.

---

## Tus estrategias se quedan en tu ordenador

El repositorio solo trae la plataforma y un **ejemplo neutro** (la configuración del estudio original, sin
optimizar). Tus bots fijos y su configuración van en **`privado/estrategias.json`**, una carpeta que está en
`.gitignore` y nunca se sube. Para crear los tuyos, copia
[`qqqbots/ejemplos/estrategias.json`](qqqbots/ejemplos/estrategias.json) a `privado/estrategias.json` y edítalo:

```json
{
 "bots": {
  "mi_bot": {"name": "Mi bot", "tab": "QQQ", "und": "QQQ", "color": "#38bdf8", "tag": "🔵 ",
             "config": {"lookback": 20, "checks": ["10:00", "12:00", "14:00"], "stop_loss": 0.05, "leverage": 3}}
 },
 "templates": {}
}
```

Todos los campos de `config` están en [`qqqbots/noise_rules.py`](qqqbots/noise_rules.py) y en
[qqqbots/README.md](qqqbots/README.md). Las bases de datos de cada bot (operaciones, capital, decisiones) se guardan
en `qqqbots_data/`, que tampoco se sube.

---

## Estrategias en Python

Si una idea no cabe en las reglas del panel, escríbela en Python. Un archivo en **`privado/python/`** (que nunca se
sube) con una función:

```python
PARAMS = {"rapida": 9, "lenta": 21}        # números que se cambian desde el panel (y se optimizan)

def decide(ctx, i, pos, p):
    rapida, lenta = ctx.at("ema", i, n=p["rapida"]), ctx.at("ema", i, n=p["lenta"])
    if rapida is None or lenta is None:
        return None
    if pos:                                 # hay una operación abierta
        return "close" if (pos["side"] == "CALL") != (rapida > lenta) else None
    return "long" if rapida > lenta else "short"
```

En el creador de bots elige **Quién decide → código Python** y el archivo. El bot sigue teniendo su dinero, horario,
protecciones, filtros de días y límites; se simula, se comprueba y se optimiza igual que unas reglas. `ctx.at()` da
cualquier indicador del panel (EMA, RSI, VWAP, zona de ruido, pre-apertura…). Hay un ejemplo completo en
[`qqqbots/ejemplos/python/cruce_medias.py`](qqqbots/ejemplos/python/cruce_medias.py) y el contrato en
[`qqqbots/plugins.py`](qqqbots/plugins.py).

> Un plugin es código que se ejecuta en tu ordenador: usa solo archivos tuyos o que hayas leído. El panel nunca
> descarga plugins.

---

## Copias de seguridad, registro y versiones

- **Copias de seguridad**: cada día tras el cierre se copian las bases de datos (con la API de copias de SQLite), los
  bots creados y tus estrategias privadas en `qqqbots_data/backups/` (se guardan las 14 últimas). También desde
  **Ajustes** o con `qqq.cmd backup`. Para volver a una: `qqq.cmd restore CARPETA` con el programa parado (antes
  guarda una copia de lo actual). Las claves (`.env`) no se copian.
- **Registro**: `qqqbots_data/logs/paperdesk.log` (y `supervisor.log`), que rota solo (5 archivos de 2 MB) y nunca guarda claves. Las
  últimas líneas se ven en **Ajustes**.
- **Base de datos**: los cambios de estructura se aplican solos al abrir una base vieja (migraciones con
  `PRAGMA user_version`), sin borrar nada.
- **Versiones**: [CHANGELOG.md](CHANGELOG.md). La versión instalada sale en el pie del panel.
- **Actualizar**: **Ajustes → Programa → Buscar actualizaciones** (con la bolsa cerrada y sin operaciones abiertas). Si
  lo tienes clonado con git, actualiza con git.
- **Publicar una versión** (para quien mantiene el repositorio): primero, en GitHub → **Actions → Publicar versión → Run
  workflow**, se construye el instalador, se prueba (instalar, arrancar, reinstalar, cerrar y desinstalar) y queda para
  descargar sin publicar nada. Cuando esté bien, sube `__version__` y una etiqueta `vX.Y.Z`: hace lo mismo y lo publica
  ([release.yml](.github/workflows/release.yml)).

---

## Estructura del proyecto

```
paper-desk/
├── instalar.cmd / qqq.cmd    instalador y lanzador para Windows (también qqq.ps1)
├── instalar.sh / qqq.sh      instalador y lanzador para Mac y Linux
├── Dockerfile, docker-compose.yml
├── .env.example              plantilla de claves (o ponlas desde el panel)
├── CHANGELOG.md              cambios de cada versión
├── comunidad/bots/           bots de ejemplo para importar desde la galería
├── qqqbots/
│   ├── engine.py             motor en vivo: velas cada minuto, precios cada ~2 s, vigilancia
│   ├── noise_rules.py        reglas de zona de ruido (las mismas en vivo y en simulación)
│   ├── noise_live.py         bot de zona de ruido en vivo
│   ├── custom_rules.py       creador de bots: indicadores, decisiones, simulación y comprobación
│   ├── custom_bots.py        registro de bots creados y su ejecución en vivo
│   ├── strategies.py         carga tus bots de privado/ (o el ejemplo)
│   ├── words.py              crear un bot escribiendo lo que tiene que hacer
│   ├── broker_alpaca.py      órdenes y precios en Alpaca
│   ├── brokers.py            otros sitios donde enviar las órdenes (simulado, Tradier)
│   ├── limits.py             límites de pérdida, apuestas repetidas y reparto del dinero
│   ├── costs.py, spreads.py  costes de la simulación y horquillas medidas
│   ├── versions.py, pdf.py   versiones de cada bot e informe en PDF
│   ├── updater.py, app.py    actualizar con vuelta atrás y arrancar como aplicación
│   ├── demo.py               modo demo
│   ├── noise.py              velas de 1 minuto, caché y calendario del mercado
│   ├── store.py              base de datos SQLite de cada bot
│   ├── telegram.py           avisos y comandos
│   ├── connections.py        Ajustes → Conexiones (claves de cada persona)
│   ├── market.py, events.py  velas diarias, Fed, resultados, IPC y empleo
│   ├── lab.py, metrics.py, research.py   simulación, métricas, Monte Carlo, walk-forward y cartera
│   ├── plugins.py            estrategias en Python
│   ├── alerts.py, reports.py Discord, correo e informes
│   ├── backup.py, logs.py    copias de seguridad y registro
│   ├── remote.py, secure.py  acceso desde el móvil (Wi-Fi y Tailscale)
│   ├── supervisor.py         reinicio automático y arranque con Windows
│   ├── web*.py, static/      panel web (i18n_en.js: textos en inglés)
│   └── ejemplos/             estrategia de ejemplo y plugin de ejemplo
├── instalador/               instalador de Windows
├── .github/workflows/        pruebas automáticas en cada cambio (Windows, Linux y Mac) y publicar versiones
└── tests/                    pruebas automáticas
```

---

## Preguntas frecuentes

**¿Cuánto cuesta?** Nada. El programa es gratuito y de código abierto, y la cuenta paper y los datos de Alpaca
también.

**¿Puedo usarlo con dinero real?** No. Está pensado solo para la cuenta paper y no opera con las claves de una
cuenta real.

**¿Con cuánto dinero funciona?** Con fracciones de acción, Alpaca acepta órdenes desde $1, así que $100 por bot es
suficiente para probar.

**¿Necesito pagar TradingView?** No, salvo que quieras que un bot opere con las alertas de una estrategia tuya de
TradingView: sus webhooks necesitan un plan de pago (desde Essential, a noviembre de 2026) y verificación en dos pasos.

**La bolsa amplía su horario a 23 horas. ¿Los bots operan de noche?** No. Solo en la sesión regular (9:30–16:00 de
Nueva York), que es la de las reglas y las simulaciones, aunque el mercado esté abierto a otras horas.

**¿Tengo que dejar el ordenador encendido?** Sí, durante la sesión del mercado (de 9:30 a 16:00, hora de Nueva
York). Si lo cierras, los bots no operan, y una posición abierta no se venderá sola al final del día: ciérrala antes
(botón **Cerrar todo**) o vuelve a abrir el programa esa misma sesión para que el bot la recupere.

**¿Por qué mi estrategia gana en la simulación y pierde en vivo?** La simulación usa el cierre de cada minuto y un
céntimo de horquilla; en vivo hay retrasos y precios algo distintos. Además, ajustar demasiado las reglas al pasado
hace que dejen de funcionar en el futuro. Por eso existe la comprobación.

**¿La primera simulación de un mercado tarda mucho?** Sí: la primera vez descarga varios años de velas de 1 minuto
del mercado y de sus ETFs (unos minutos). Después quedan en la caché y tarda segundos.

**¿Puedo añadir otro mercado?** Sí: está en `UNDERLYINGS` de [`qqqbots/custom_rules.py`](qqqbots/custom_rules.py).
¡Es una buena primera contribución!

---

## Contribuir

Este proyecto es **abierto a contribuciones** y cualquier ayuda para mejorarlo es bienvenida: corregir errores,
añadir indicadores, índices o plantillas, mejorar el panel, la documentación o las traducciones.

1. Haz un **fork** del repositorio y crea una rama: `git checkout -b mi-mejora`.
2. Haz tus cambios y pasa las pruebas (GitHub Actions las vuelve a pasar en Windows, Linux y Mac en cada pull
   request):

   ```powershell
   .\.venv\Scripts\python.exe -m unittest tests.test_qqqbots -v
   ```

3. Si añades algo nuevo, añade también una prueba en `tests/`.
4. Abre un **pull request** explicando qué cambia y por qué.

Algunas reglas:

- **Nunca subas claves, archivos `.env` ni bases de datos.**
- **No subas estrategias "optimizadas"** como configuración por defecto: lo público debe ser neutro. Cada persona
  guarda las suyas en `privado/`.
- Mantén la misma lógica para la simulación y el bot en vivo: si una regla decide distinto en los dos sitios, la
  simulación deja de ser fiable.
- Los textos del panel están en español; si añades uno, añade su traducción en
  [`qqqbots/static/i18n_en.js`](qqqbots/static/i18n_en.js). ¿Otro idioma? Es otra tabla como esa.

¿Tienes una idea o encontraste un error? Abre un **issue** en GitHub.

---

## Donaciones

Si el proyecto te resulta útil y quieres apoyar su desarrollo, puedes donar **BNB** a esta dirección:

```
0x8a81381c4352aecaa4458c1c9c9d6f5523289cef
```

Envía solo por la red **BNB Smart Chain (BEP-20)**. Cualquier aporte es opcional y se agradece mucho. 🙏

---

## Licencia

[MIT](LICENSE): puedes usarlo, modificarlo y compartirlo, también en proyectos propios, citando la licencia. Se
ofrece tal cual, sin ninguna garantía.
