# Cambios

Formato: [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) · versiones: [SemVer](https://semver.org/lang/es/)
(MAYOR.MENOR.PARCHE: la MAYOR cambia si algo deja de ser compatible, la MENOR con funciones nuevas, la PARCHE con
arreglos). La versión instalada sale en el pie del panel y con `qqq.cmd --version`.

## Sin publicar

- Los bots solo operan en la sesión regular (9:30–16:00 de Nueva York) aunque la bolsa amplíe su horario, y cada día
  se comprueba que las velas diarias sigan siendo las de esa sesión.
- Aviso de que las señales de TradingView necesitan un plan de pago.
- «Cerrar todo» y «Vender ya» dicen si se vendió de verdad, y nunca dejan ventas en cola para más tarde.
- Una casilla vacía o no válida (límites, stop, capital) ya no quita la protección: se mantiene el valor anterior.
- El panel ya no se queda en «Sin conexión» (se retira el service worker) y funciona sin internet, sin gráficos.
- Diseño nuevo de la cabecera y la navegación: una línea, estado desplegable, menú de idioma/tema/avisos, pestaña para
  cada bot activo y, en el móvil, barra inferior y operaciones en fichas.
- Resumen nuevo: capital día a día comparado con QQQ, resultado de hoy, la semana, el mes y desde el inicio. Las
  operaciones de «solo avisar» ya no se suman como dinero y los bots que no reinvierten muestran su ganancia.
- Historial por pestañas: rendimiento en % con calendario de días, operaciones con filtros, búsqueda, notas y CSV en
  español, y comparación de bots.
- Ajustes por secciones con buscador, estado de cada una y enlace directo; capital con cualquier cantidad, pausar o
  reanudar todos los bots, límites con su porcentaje y tema «como el sistema».
- Creador de bots por pasos, con avisos mientras editas, deshacer y resumen siempre a la vista; simulación con lo importante
  en pocas palabras y aviso si el resultado es de antes de tus cambios.
- Accesibilidad: todo se maneja con el teclado sin perder el sitio, nombres para lectores de pantalla, textos de 12 px o más,
  enlace para saltar al contenido y respeto a «reducir movimiento».
- Centro de avisos (campana), guía de inicio, glosario con «?» en los términos técnicos, simulaciones guardadas que se
  pueden comparar y restaurar copias de seguridad desde el panel (con reinicio seguro).
- Actualizar con un botón: copia de seguridad, comprobación de la descarga y vuelta atrás sola si la versión nueva no carga o
  se cae al arrancar. Botón para volver a la anterior y para cerrar el programa del todo.
- Instalador de Windows sin necesidad de tener Python (se construye y publica solo con GitHub Actions) y `qqq.cmd app` / `stop`.
- Acceso seguro desde fuera de casa con Tailscale (https, código de acceso y sin abrir el router).
- Otros sitios donde enviar las órdenes: una cuenta simulada en el ordenador y la cuenta de pruebas de Tradier.
- Accesibilidad: revisadas todas las pantallas en claro y oscuro; nombres para los gráficos y zonas de pulsación más grandes.
- Crear un bot describiéndolo con palabras (español o inglés), sin enviar nada a ningún sitio.
- Un bot en varios mercados a la vez: se edita en un sitio y cada mercado tiene su dinero, su historial y sus límites.
- Órdenes límite para entrar y para el objetivo; mantener operaciones de un día para otro con un máximo de días.
- Costes «medido»: horquillas reales de cada ETF medidas con cotizaciones, y llenado parcial según el volumen.
- Corregido: si el disco fallaba un momento (por ejemplo, una unidad de Google Drive), el programa se caía y había que esperar al supervisor; ahora vuelve a abrir sus bases y su registro y sigue.
- Corregido: si el stop puesto en Alpaca vendía con el programa apagado, la operación se apuntaba sin su resultado; y tras un reinicio se perdían el stop a precio de compra, el máximo alcanzado y la venta parcial ya hecha.
- Versiones: cada cambio de reglas queda apuntado con lo que ganó mientras se usó, y se puede volver a cualquiera.
- Informe de resultados en PDF y CSV para impuestos (Historial → Operaciones).
- Galería comprobada: la app simula y valida aquí mismo cada bot de la comunidad; si cambia el archivo, el resultado deja de valer.
- Avisos push en el móvil con ntfy, sin Telegram.
- Modo demo (qqq.cmd demo, o desde el panel): sin cuenta, sin claves y sin internet. Aviso legal y de privacidad al empezar.
- Hora local en el panel y avisos e informes también en inglés (con comandos /status, /pause…).
- Riesgo: límites de pérdida por semana y mes y por bot, aviso o bloqueo de apuestas repetidas, reparto del dinero y pausa de
  un bot que se aleja de su simulación. Historial → Día a día: lo que hizo cada bot, lo que se esperaba y por qué difiere.
- Corrige: lo ganado en «solo avisar» contaba como capital; falsa alarma si dos bots tienen el mismo ETF; una venta que entra a
  medias se reintentaba entera; al renombrar un bot se perdía su historial.
- Rediseño completo: papel y tinta con un acento, IBM Plex Sans, líneas en vez de tarjetas, tablas densas, ayudas de una
  línea, un solo juego de iconos, controles propios y gráficos con ficha de valores. Los gráficos ya no necesitan internet.
- Corrige un choque de nombres que podía romper Ajustes después de abrir Historial → Operaciones.
- Aviso antes de perder cambios sin guardar, botón Atrás, estados sinceros con el programa parado y errores claros.

## 1.0.0 — 2026-11-28

Primera versión numerada. Incluye todo lo anterior más:

### Autonomía y riesgo de la cuenta
- Supervisor que vuelve a arrancar el programa si se cae o se cuelga (y avisa), arranque automático al iniciar
  sesión en Windows y el ordenador sin suspenderse con el mercado abierto.
- Límites para toda la cuenta: pérdida máxima del día (vende todo y pausa) y dinero invertido a la vez como máximo.
- Stop de protección también dentro de Alpaca (opcional).
- Informe diario «real frente a simulado».

### TradingView, solo avisar, repetición y galería
- Señales de TradingView por webhook (con clave secreta y límite de peticiones).
- Modo «solo avisar»: decide igual pero no envía órdenes.
- Repetición de un día de la simulación, minuto a minuto.
- Galería de bots de la comunidad e importar/exportar bots.

### Reglas más potentes
- Fórmulas (A ± n × B), grupos Y/O, «hace N min» y «durante N min».
- Stop según el ATR, stop a precio de compra, venta parcial, entrada con retroceso.
- Velas de 1, 5 o 15 minutos; filtros de días; tamaño según la volatilidad; 20 mercados.

### Investigación
- Monte Carlo, resultado por tipo de día, análisis de cada operación, por hora y día de la semana.
- Contador de variantes probadas y Sharpe ajustado (deflated Sharpe).
- Optimización con avance en el tiempo (walk-forward) y cartera de bots con correlaciones.

### Más datos
- Calendario de resultados (Yahoo Finance), IPC y empleo (FRED) para no operar esos días.
- Pre-apertura (4:00–9:15) como condiciones.
- Bitcoin y Ether en el horario de la bolsa.

### Producto
- Panel en inglés (selector ES/EN) y tema claro.
- App instalable y acceso desde el móvil en la red de casa con código de acceso.
- Informes semanales y mensuales; diario de operaciones con notas y etiquetas.
- Avisos también por Discord y por correo.

### Ingeniería
- Pruebas automáticas en GitHub Actions (Windows, Linux y Mac).
- Instalador de un clic para Windows (`instalar.cmd`) y lanzadores para Mac/Linux (`instalar.sh`, `qqq.sh`).
- Docker y Docker Compose.
- Registro en archivo con rotación y sin claves.
- Copias de seguridad diarias (y `qqq.cmd backup` / `qqq.cmd restore`) y migraciones de la base de datos.
- Estrategias en Python (plugins) en `privado/python/`.
