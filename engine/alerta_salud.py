"""
Control de salud de las 13:00 UTC (martes a sabado). Escribe alerta.md y
alerta.txt ("si"/"no") para que el workflow abra o cierre el aviso en GitHub.

Hay alerta si la ultima sesion cerrada de NY (calendario de Alpaca) no esta
procesada con salud ok en public/data/salud_pipeline.json. Los fallos de los
workflows en sombra (lista en ULTIMOS_RUNS, los rellena el workflow) se anaden
como avisos; por si solos tambien abren alerta.
"""
import json
import os
import sys

DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, DIR)
salud = json.load(open(os.path.join(DIR, "..", "public", "data", "salud_pipeline.json")))
try:
    from watchdog import _cab, ultima_sesion_cerrada  # noqa: E402
    cab = _cab()
    ultima, abierta = ultima_sesion_cerrada(cab) if cab else (salud.get("ultima_sesion_cerrada"), False)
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

hay = bool(problemas or fallos)
cuerpo = ["@borjaperezh10-byte, aviso automático del control diario de NexTrade (13:00 UTC).", ""]
if problemas:
    cuerpo += ["**Proceso diario (cartera del modelo):**"] + [f"- {p}" for p in problemas]
    cuerpo += [f"- Críticos: {c}" for c in salud.get("criticos", [])]
    cuerpo.append("")
if fallos:
    cuerpo += ["**Workflows con la última ejecución fallida:**"] + fallos + [""]
if salud.get("avisos"):
    cuerpo += ["Avisos (no bloquean):"] + [f"- {a}" for a in salud["avisos"]] + [""]
cuerpo.append("Mientras esté abierto, la web muestra el banner de salud. "
              "Se cierra solo cuando el control vuelve a salir bien.")
open("alerta.md", "w").write("\n".join(cuerpo))
open("alerta.txt", "w").write("si" if hay else "no")
print("\n".join(cuerpo) if hay else f"Todo bien: datos hasta {salud.get('datos_hasta')}, última sesión {ultima}")
