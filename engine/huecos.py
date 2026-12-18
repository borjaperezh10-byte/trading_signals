"""Rellena el historico diario de una cartera fantasma cuando faltan sesiones
(dias en que el proceso no corrio o el cortafuegos lo bloqueo).

Solo se rellenan sesiones en las que la cartera NO pudo cambiar: entre el
ultimo apunte y la sesion actual no hay operaciones, asi que el valor de cada
dia perdido es efectivo + acciones x cierre de ese dia. No se reconstruye
ninguna decision (ni rebalanceo, ni ranking, ni lotes sellados), porque las
fuentes de hoy no son las de aquel dia.
"""
import pandas as pd


def rellenar(estado, cierres, fecha):
    hist = estado.get("historico") or []
    if not hist or not estado.get("posiciones"):
        return []
    ultimo = pd.Timestamp(hist[-1]["fecha"])
    if any(pd.Timestamp(o["fecha"]) > ultimo for o in estado.get("operaciones", [])):
        return []
    huecos = [d for d in cierres.index if ultimo < d < fecha]
    nuevos = []
    for d in huecos:
        px = cierres.loc[d]
        if "SPY" not in px.index or pd.isna(px["SPY"]):
            continue
        if any(t not in px.index or pd.isna(px[t]) for t in estado["posiciones"]):
            continue
        eq = estado["cash"] + sum(a * float(px[t]) for t, a in estado["posiciones"].items())
        p = {"fecha": str(d.date()), "equity": round(eq, 2), "spy": round(float(px["SPY"]), 2),
             "relleno": True}
        hist.append(p)
        nuevos.append(p["fecha"])
    if nuevos:
        print(f"Historico: sesiones perdidas rellenadas sin operar: {', '.join(nuevos)}")
    return nuevos
