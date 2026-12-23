"""
Control de salud de las 13:00 UTC (martes a sabado). Escribe alerta.md y
alerta.txt ("si"/"no") para que el workflow abra o cierre el aviso en GitHub.

Hay alerta si la ultima sesion cerrada de NY (calendario de Alpaca) no esta
procesada con salud ok en public/data/salud_pipeline.json. Los fallos de los
workflows en sombra (lista en ULTIMOS_RUNS, los rellena el workflow) se anaden
como avisos; por si solos tambien abren alerta. Tambien se avisa si una fuente
en sombra termina "bien" pero lleva dias sin guardar datos.
"""
import json
import os
import sys
from datetime import date

DIR = os.path.dirname(os.path.abspath(__file__))
# Este control llega con hasta 7 h de retraso: si la bolsa acaba de cerrar (en
# Nochebuena cierra a las 18:00 UTC), esa sesion toca procesarla manana.
MARGEN_H = 14
MAX_DIAS_SIN_DATOS = 6
sys.path.insert(0, DIR)
salud = json.load(open(os.path.join(DIR, "..", "public", "data", "salud_pipeline.json")))
try:
    from watchdog import _cab, ultima_sesion_cerrada  # noqa: E402
    cab = _cab()
    ultima, abierta = ultima_sesion_cerrada(cab, MARGEN_H) if cab else (salud.get("ultima_sesion_cerrada"), False)
except Exception as e:
    ultima, abierta = salud.get("ultima_sesion_cerrada"), False
    print(f"Calendario Alpaca no disponible ({type(e).__name__}); uso salud_pipeline.json")

problemas = []
if not salud.get("ok"):
    problemas.append("El último control de salud dio **error**.")
if ultima and str(salud.get("datos_hasta")) < str(ultima):
    problemas.append(f"Datos procesados hasta **{salud.get('datos_hasta')}**, "
                     f"pero la última sesión cerrada es **{ultima}**.")

fallos = []
for linea in os.environ.get("ULTIMOS_RUNS", "").splitlines():
    nombre, _, concl = linea.rpartition("|")
    if concl and concl not in ("success", "skipped", "cancelled", ""):
        fallos.append(f"- {nombre}: {concl}")

for fichero, clave in (("kronos_sombra.json", "predicciones"), ("finnhub_sombra.json", "senales"),
                       ("emision_neta_sombra.json", "senales")):
    try:
        d = json.load(open(os.path.join(DIR, "..", "public", "data", fichero)))[clave]
        con_datos = [f for f, v in d.items() if v and any(v.values())]
        if not con_datos or (date.today() - date.fromisoformat(max(con_datos))).days > MAX_DIAS_SIN_DATOS:
            fallos.append(f"- {fichero}: sin datos nuevos desde {max(con_datos, default='nunca')}")
    except (OSError, ValueError, KeyError) as e:
        fallos.append(f"- {fichero}: no se puede leer ({type(e).__name__})")

hay = bool(problemas or fallos)
cuerpo = ["@borjaperezh10-byte, aviso automático del control diario de NexTrade (13:00 UTC).", ""]
if problemas:
    cuerpo += ["**Proceso diario (cartera del modelo):**"] + [f"- {p}" for p in problemas]
    cuerpo += [f"- Críticos: {c}" for c in salud.get("criticos", [])]
    cuerpo.append("")
if fallos:
    cuerpo += ["**Otros procesos con fallos:**"] + fallos + [""]
if salud.get("avisos"):
    cuerpo += ["Avisos (no bloquean):"] + [f"- {a}" for a in salud["avisos"]] + [""]
cuerpo.append("Mientras esté abierto, la web muestra el banner de salud. "
              "Se cierra solo cuando el control vuelve a salir bien.")
open("alerta.md", "w").write("\n".join(cuerpo))
open("alerta.txt", "w").write("si" if hay else "no")
print("\n".join(cuerpo) if hay else f"Todo bien: datos hasta {salud.get('datos_hasta')}, última sesión {ultima}")
