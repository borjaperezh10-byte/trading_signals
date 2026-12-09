"""
Radar macro con Polymarket (en SOMBRA, solo contexto).

Cada dia guarda la probabilidad de los mercados de prediccion con mas volumen
sobre la Fed, tipos, aranceles, recesion e inflacion, y su cambio frente al
dia anterior. La idea a medir: un salto grande de probabilidad (por ejemplo
+20 puntos en un dia) es informacion nueva; una probabilidad quieta ya esta
en los precios. No hay historial largo, asi que no se puede hacer backtest:
se acumula hacia delante. API publica, sin clave.
"""
import json
import os
from datetime import datetime, timezone

import requests

DIR = os.path.dirname(os.path.abspath(__file__))
RUTA = os.path.join(DIR, "..", "public", "data", "polymarket.json")
CLAVES = ("fed", "interest rate", "rate cut", "rate hike", "fomc", "tariff", "recession",
          "inflation", "cpi", "powell", "treasury", "s&p 500", "gdp")
SALTO = 0.15


def mercados():
    salida = []
    for offset in range(0, 1500, 500):
        r = requests.get("https://gamma-api.polymarket.com/markets", timeout=60, params={
            "closed": "false", "active": "true", "limit": 500, "offset": offset,
            "order": "volume24hr", "ascending": "false"})
        r.raise_for_status()
        lote = r.json()
        if not lote:
            break
        salida += lote
    return salida


def main():
    previo = json.load(open(RUTA)) if os.path.exists(RUTA) else {"historico": {}}
    hoy = datetime.now(timezone.utc).date().isoformat()
    elegidos = []
    for m in mercados():
        q = (m.get("question") or "").strip()
        if not any(c in q.lower() for c in CLAVES):
            continue
        try:
            precios = json.loads(m.get("outcomePrices") or "[]")
            resultados = json.loads(m.get("outcomes") or "[]")
            si = float(precios[resultados.index("Yes")]) if "Yes" in resultados else float(precios[0])
        except (ValueError, IndexError, TypeError):
            continue
        elegidos.append({"id": str(m.get("id")), "pregunta": q, "prob": round(si, 3),
                         "volumen_24h": round(float(m.get("volume24hr") or 0)),
                         "cierre": m.get("endDate"), "slug": m.get("slug")})
    elegidos = sorted(elegidos, key=lambda x: -x["volumen_24h"])[:40]
    ayer = {}
    fechas = sorted(previo["historico"])
    if fechas:
        ayer = {x["id"]: x["prob"] for x in previo["historico"][fechas[-1]] if fechas[-1] != hoy}
        if fechas[-1] == hoy and len(fechas) > 1:
            ayer = {x["id"]: x["prob"] for x in previo["historico"][fechas[-2]]}
    for x in elegidos:
        x["cambio"] = round(x["prob"] - ayer[x["id"]], 3) if x["id"] in ayer else None
    previo["historico"][hoy] = [{"id": x["id"], "prob": x["prob"]} for x in elegidos]
    for f in sorted(previo["historico"])[:-400]:
        previo["historico"].pop(f)
    previo.update({"actualizado": datetime.now(timezone.utc).isoformat(), "hoy": elegidos,
                   "saltos": [x for x in elegidos if x["cambio"] is not None and abs(x["cambio"]) >= SALTO],
                   "nota": "Solo contexto, en sombra. Un salto de 15 puntos o más en un día se marca como novedad."})
    with open(RUTA, "w") as f:
        json.dump(previo, f, indent=1, ensure_ascii=False)
    print(f"Polymarket: {len(elegidos)} mercados macro; saltos: {len(previo['saltos'])}")
    for x in elegidos[:10]:
        print(f"  {x['prob']:.0%}  {x['pregunta'][:90]}")


if __name__ == "__main__":
    main()
