# Mis bots

Plataforma para crear, simular y ejecutar bots intradía de ETFs en la **cuenta paper de Alpaca** (dinero
simulado), con panel web en español y avisos y comandos por Telegram.

- **Creador de bots sin código**: reglas por bloques (precio, VWAP, medias, RSI, rango de apertura, zona de ruido,
  volumen relativo, hora…) sobre QQQ, SPY, IWM, DIA o SOXX y sus ETFs 1x/2x/3x.
- **Simulación con años de velas reales** de 1 minuto y una **comprobación** que mide por separado los años
  antiguos y los 2 últimos, para no fiarse de reglas que solo funcionaron en un periodo.
- **Bots en vivo** con fracciones de acción (desde $1), stops vigilados cada ~2 s y cierre siempre antes del final
  del día.
- **Panel** con el resumen, el detalle de cada bot, el historial, los ajustes y las conexiones; y **Telegram** con
  /estado, /pausa, /reanudar, /cerrar.

> Es una herramienta para experimentar con dinero simulado. No es asesoramiento financiero ni promete ganancias.

## Empezar

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r qqqbots\requirements.txt
.\qqq.cmd run
```

Abre `http://127.0.0.1:8050`, ve a **Ajustes → Conexiones** y pon tus claves de la cuenta paper de Alpaca (y, si
quieres, tu bot de Telegram). Cada persona usa las suyas; se guardan solo en su ordenador.

Más detalles en [qqqbots/README.md](qqqbots/README.md).

## Tus estrategias se quedan en tu ordenador

El repositorio solo trae la plataforma y un ejemplo neutro. Tus bots, parámetros y plantillas van en
`privado/estrategias.json`, y tus datos en `qqqbots_data/`: las dos carpetas están en `.gitignore`.

## Licencia

[MIT](LICENSE): puedes usarlo, cambiarlo y compartirlo citando la licencia. Sin ninguna garantía.
