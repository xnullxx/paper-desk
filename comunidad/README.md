# Galería de bots de la comunidad

Bots creados con el creador de bots de Paper Desk y compartidos por la comunidad. Aparecen en el panel, en
**Crear bots → Bots de la comunidad**, y se importan con un clic (llegan **apagados**: simúlalos y revisa sus reglas
antes de activarlos).

> Ninguno de estos bots es una recomendación. Son ejemplos para aprender y para partir de ellos. Simula, mira la
> comprobación y la prueba de sensibilidad, y decide tú.

## Compartir el tuyo

1. En el panel, abre tu bot y pulsa **Exportar**: se descarga un archivo `.paperdesk.json` con sus reglas (nunca con
   claves, dinero ni historial).
2. Ábrelo con un editor de texto y añade, si quieres, dos campos al principio:
   ```json
   "author": "tu nombre o usuario",
   "notes": "Qué hace, en qué mercado y qué tal le fue en la simulación (periodo, costes, comprobación)."
   ```
3. Haz un *fork* del repositorio, copia el archivo a `comunidad/bots/` con un nombre corto en minúsculas y guiones
   (por ejemplo `ruptura-tecnologia.paperdesk.json`) y abre un *pull request*.

Reglas para que se acepte:

- Que se pueda importar y simular sin errores.
- Notas honestas: si no pasa la comprobación o es frágil en la sensibilidad, dilo.
- Nada privado: ni claves, ni datos personales, ni enlaces a servicios de pago.
