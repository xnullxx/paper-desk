# Paper Desk

**Bots de trading intradía de código abierto para ETFs: créalos sin programar, simúlalos con años de datos reales
y ponlos a operar en una cuenta paper de Alpaca, con tan solo $100.**

![Licencia MIT](https://img.shields.io/badge/licencia-MIT-green)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Alpaca paper](https://img.shields.io/badge/Alpaca-cuenta%20paper-yellow)
![Contribuciones bienvenidas](https://img.shields.io/badge/contribuciones-bienvenidas-brightgreen)

---

## ¿Qué es?

Muchos servicios de bots de trading cobran una suscripción mensual, son una caja negra (no sabes qué reglas siguen)
y no te dejan comprobar si su estrategia habría funcionado en el pasado. **Paper Desk es una alternativa de código
abierto y gratuita**: tú ves y controlas cada regla, la pruebas contra años de datos reales antes de arriesgar nada y
la ejecutas en tu propio ordenador, con tus propias claves.

En concreto, el programa:

1. **Vigila un índice** (Nasdaq-100, S&P 500, semiconductores, small caps o Dow Jones) minuto a minuto durante la
   sesión de Nueva York.
2. **Decide según tus reglas** si el índice va a seguir subiendo o bajando.
3. **Opera con ETFs**: compra el ETF alcista del índice si cree que sube, o el ETF inverso si cree que baja (así se
   puede "apostar a la baja" sin ventas en corto). Puede usar ETFs sin apalancar, 2x o 3x.
4. **Usa fracciones de acción**, así que funciona con capitales pequeños (desde $1 por orden).
5. **Cierra todo antes del final del día**: nunca mantiene posiciones de un día para otro.
6. **Te lo cuenta todo** en un panel web en español y, si quieres, por Telegram.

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
- [Instalación](#instalación)
- [Primer arranque: conectar tus cuentas](#primer-arranque-conectar-tus-cuentas)
- [Uso](#uso)
- [Tus estrategias se quedan en tu ordenador](#tus-estrategias-se-quedan-en-tu-ordenador)
- [Estructura del proyecto](#estructura-del-proyecto)
- [Preguntas frecuentes](#preguntas-frecuentes)
- [Contribuir](#contribuir)
- [Donaciones](#donaciones)
- [Licencia](#licencia)

---

## Qué puedes hacer

| | |
|---|---|
| 🧱 **Crear bots sin código** | Reglas por bloques del tipo *"SI el precio cruza hacia arriba el VWAP Y son más de las 10:00, ENTONCES compra"*. |
| 🌎 **20 mercados** | Índices (QQQ, SPY, IWM, DIA), sectores (semiconductores, tecnología, financieras, energía, biotecnología, China), oro, bonos y 8 acciones grandes, con sus ETFs 1x, 2x o 3x. |
| 📈 **Simular con datos reales** | Repite el pasado minuto a minuto (desde 2017) con exactamente tus reglas, con costes simples, realistas o pesimistas. |
| 📊 **Métricas de verdad** | Ratio de Sharpe y de Sortino, rentabilidad y volatilidad anual, peor caída… y la comparación con **comprar y mantener** el índice. |
| 🔍 **Comprobar si la estrategia aguanta** | Años antiguos frente a los 2 últimos, resultado de cada semestre y **prueba de sensibilidad** para detectar reglas que solo funcionaron por casualidad. |
| 🔁 **Compartir bots** | Exporta un bot a un archivo `.paperdesk.json` e impórtalo en otro ordenador. |
| 🤖 **Operar en vivo (paper)** | Los bots compran y venden solos en tu cuenta paper de Alpaca, con stops vigilados cada ~2 segundos. |
| 💰 **Capital propio por bot** | Cada bot tiene su dinero (por ejemplo $100) y puede reinvertir lo ganado cada día. |
| 🖥️ **Panel web en español** | Resumen, detalle de cada bot con gráfico, historial mes a mes, ajustes y conexiones. |
| 📱 **Telegram** | Avisos de cada compra y venta, resumen diario y comandos como `/estado`, `/pausa` o `/cerrar`. |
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
- **Protecciones**: stop de pérdida, objetivo de ganancia, stop que sigue al precio, tiempo máximo en la operación
  y minutos antes del cierre en los que vende siempre.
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

Si un bot falla, avisa una vez y los demás siguen funcionando. Si reinicias el programa durante la sesión, cada bot
recupera la posición que tenía abierta ese día.

### 5. El dinero de cada bot

Cada bot tiene su propio capital inicial. Con **"reinvertir"** activo, el capital de cada día es el inicial más todo
lo ganado o perdido hasta ayer; sin él, opera siempre con el capital inicial. Las órdenes usan fracciones de acción
(con 4 decimales), así que $100 alcanzan para cualquier ETF.

### 6. Seguridad

- **Solo cuenta paper**: el programa rechaza las claves de una cuenta real.
- **Las claves se quedan en tu ordenador**, en el archivo `.env`, y el panel nunca las vuelve a mostrar enteras.
- **El panel solo escucha en tu ordenador** (`127.0.0.1`) y rechaza peticiones que no vengan de su propia página.
- **Telegram solo obedece a tu chat.** Cerrar todas las posiciones pide confirmación.

---

## Requisitos

- **Windows 10 u 11.** También funciona en macOS y Linux ejecutando los comandos con `python -m qqqbots` en lugar
  del lanzador `qqq.cmd`.
- **Python 3.10 o superior** ([python.org](https://www.python.org/downloads/)). Al instalarlo en Windows, marca
  *"Add Python to PATH"*.
- **Una cuenta gratuita de Alpaca** ([alpaca.markets](https://alpaca.markets)). Solo se usa su cuenta paper.
- **Telegram** (opcional), si quieres avisos en el móvil.
- El ordenador tiene que estar **encendido y con el programa abierto** durante la sesión del mercado (9:30–16:00 de
  Nueva York) para que los bots operen.

---

## Instalación

**1. Descarga el proyecto.** Con Git:

```powershell
git clone https://github.com/xnullxx/paper-desk.git
cd paper-desk
```

O sin Git: pulsa **Code → Download ZIP** en esta página, descomprímelo y abre una terminal en esa carpeta.

**2. Crea el entorno de Python e instala las dependencias:**

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r qqqbots\requirements.txt
```

En macOS o Linux: `python3 -m venv .venv` y `.venv/bin/pip install -r qqqbots/requirements.txt`.

**3. Arranca el programa:**

```powershell
.\qqq.cmd run
```

En macOS o Linux: `.venv/bin/python -m qqqbots run`.

**4. Abre el panel** en tu navegador: **http://127.0.0.1:8050**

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

> También puedes poner las claves a mano: copia `.env.example` como `.env` y rellénalo.

---

## Uso

### El panel

| Pestaña | Qué tiene |
|---|---|
| **Resumen** | Capital total, resultado de hoy, posiciones abiertas, el estado de cada bot y lo último que ha pasado. |
| **Una pestaña por bot fijo** | Gráfico del día con la zona normal del índice, cada comprobación y su decisión, operaciones y capital. |
| **Crear bots** | El creador de bots: plantillas, reglas, simulación, comprobación y el botón para activarlo en paper. |
| **Historial** | Capital de cada bot día a día, resultado mes a mes y comparación entre bots. |
| **Ajustes** | Conexiones, pausa, reinversión, capital inicial y la configuración completa de la estrategia de cada bot. |

Arriba a la derecha está **Cerrar todo**, que vende todas las posiciones abiertas y pausa los bots.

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
.\qqq.cmd run              # bots en vivo (paper) + panel
.\qqq.cmd dashboard        # solo el panel, sin operar
.\qqq.cmd check            # comprueba la conexión con Alpaca
.\qqq.cmd telegram-setup   # conecta Telegram desde la terminal
```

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

## Estructura del proyecto

```
paper-desk/
├── qqq.cmd / qqq.ps1         lanzadores para Windows
├── .env.example              plantilla de claves (o ponlas desde el panel)
├── qqqbots/
│   ├── engine.py             motor en vivo: velas cada minuto, precios cada ~2 s, vigilancia
│   ├── noise_rules.py        reglas de zona de ruido (las mismas en vivo y en simulación)
│   ├── noise_live.py         bot de zona de ruido en vivo
│   ├── custom_rules.py       creador de bots: indicadores, decisiones, simulación y comprobación
│   ├── custom_bots.py        registro de bots creados y su ejecución en vivo
│   ├── strategies.py         carga tus bots de privado/ (o el ejemplo)
│   ├── broker_alpaca.py      órdenes y precios en Alpaca
│   ├── noise.py              velas de 1 minuto, caché y calendario del mercado
│   ├── store.py              base de datos SQLite de cada bot
│   ├── telegram.py           avisos y comandos
│   ├── connections.py        Ajustes → Conexiones (claves de cada persona)
│   ├── web*.py, static/      panel web
│   └── ejemplos/             estrategia de ejemplo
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
2. Haz tus cambios y pasa las pruebas:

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
- Los textos del panel están en español.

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
