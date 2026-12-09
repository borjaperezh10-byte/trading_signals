"""Prueba del tope por sector (auditoria externa, 2026-12-09).

Compara la v4.3 (tope 30 % por sector = maximo 3 de 10 valores) con:
  - tope 20 % por sector (maximo 2 de 10),
  - tope 30 % por sector + maximo 1 valor por industria (subsector de Yahoo),
  - tope 20 % por sector + maximo 1 valor por industria,
con la misma carcasa (n10, inv_vol, retencion 2n, banda 2 %, IBKR).
Solo laboratorio: la v4.3 esta congelada hasta el 7-jun-2027.
Escribe public/data/lab_tope_sector.json.
"""
import json
import os
import time

import numpy as np
import pandas as pd

import lab_cartera as C
import lab_multifuente as L

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "..", "public", "data", "lab_tope_sector.json")
CACHE_IND = os.path.join(DIR, "cache_industrias.json")
_elegir_original = C.elegir


def cargar_industrias(tickers):
    import yfinance as yf
    ind = json.load(open(CACHE_IND)) if os.path.exists(CACHE_IND) else {}
    faltan = [t for t in tickers if t not in ind]
    print(f"  industrias por descargar: {len(faltan)}")
    for i, t in enumerate(faltan):
        try:
            ind[t] = yf.Ticker(t).info.get("industry") or "Desconocido"
        except Exception:
            ind[t] = "Desconocido"
        time.sleep(0.3)
        if (i + 1) % 100 == 0:
            json.dump(ind, open(CACHE_IND, "w"))
    json.dump(ind, open(CACHE_IND, "w"))
    return ind


def elegir_doble(industrias, max_ind=1):
    def elegir(sc, n, tope, sectores, actuales=None, retener=None):
        if retener and actuales:
            puesto = sc.rank(ascending=False)
            quedan = [t for t in actuales if t in puesto.index and puesto[t] <= n * retener]
            if quedan:
                sc = sc.copy()
                sc[quedan] = sc.max() + 1 + sc[quedan]
        maximo = max(1, int(round(n * tope)))
        cs, ci, out = {}, {}, []
        for t in sc.sort_values(ascending=False).index:
            s, i = sectores.get(t, "Desconocido"), industrias.get(t, "Desconocido")
            if s != "Desconocido" and cs.get(s, 0) >= maximo:
                continue
            if i != "Desconocido" and ci.get(i, 0) >= max_ind:
                continue
            out.append(t)
            cs[s] = cs.get(s, 0) + 1
            ci[i] = ci.get(i, 0) + 1
            if len(out) == n:
                break
        return out
    return elegir


def main():
    ctx = C.preparar()
    todas = ctx["todas"]
    tramos = {k: [d for d in todas if pd.Timestamp(a) <= d <= pd.Timestamp(b)] for k, (a, b) in L.TRAMOS.items()}
    tickers = sorted({t for n in ctx["notas"].values() for t in n.index})
    ind = cargar_industrias(tickers)
    sc = ctx["scores"]["iguales"]
    bench = ctx["bench"]
    out = {"generado": pd.Timestamp.now(tz="UTC").isoformat(), "variantes": {},
           "spy": {k: L.metricas(bench.loc[v[0]:v[-1]] / bench.loc[v[0]]) for k, v in tramos.items() if v}}

    def correr(tope, fechas):
        r = C.simular(fechas, ctx["cierres_ff"], ctx["rets"], sc, 10, "inv_vol", tope, None, ctx["sectores"],
                      retener=2, banda=0.02)
        m = L.metricas(r[0])
        m["calmar"] = round(m["cagr"] / abs(m["dd"]), 2) if m["dd"] else None
        m["rotacion"] = round(100 * r[1], 1)
        # concentracion media: peso del sector mas grande en cada mes
        return m

    variantes = {"v43_sector30": (0.3, None), "sector20": (0.2, None),
                 "sector30_industria1": (0.3, 1), "sector20_industria1": (0.2, 1)}
    for nombre, (tope, mi) in variantes.items():
        C.elegir = elegir_doble(ind, mi) if mi else _elegir_original
        fila = {}
        for tr in ("disenyo", "validacion", "24m", "largo"):
            fila[tr] = correr(tope, tramos[tr])
        # sector mas grande medio en la cartera (validacion)
        prev, maxs = None, []
        for d in tramos["validacion"]:
            if d in sc:
                prev = C.elegir(sc[d], 10, tope, ctx["sectores"], prev, 2)
                cuenta = pd.Series([ctx["sectores"].get(t, "?") for t in prev]).value_counts()
                maxs.append(int(cuenta.iloc[0]))
        fila["sector_mayor_medio_valores"] = round(float(np.mean(maxs)), 2) if maxs else None
        out["variantes"][nombre] = fila
        print(f"  {nombre:<22} " + " | ".join(f"{tr}: {fila[tr]['cagr']}%/{fila[tr]['dd']}% (Calmar {fila[tr]['calmar']})"
                                               for tr in ("disenyo", "validacion", "24m", "largo"))
              + f" | sector mayor ~{fila['sector_mayor_medio_valores']} valores")
    C.elegir = _elegir_original
    with open(SALIDA, "w") as f:
        json.dump(out, f, indent=1, default=str)
    print(f"Guardado {SALIDA}")


if __name__ == "__main__":
    main()
