"""Recalculo mensual de la comparativa de Versiones (1, 2, 5 y 10 anos frente
al SPY), el dia 1 de cada mes con datos hasta el ultimo cierre del mes
anterior (Borja, 2026-12-09).

Solo escribe public/data/versiones_ventanas.json. No toca el modelo en
produccion (CONFIG_CONGELADA) ni ningun otro resultado de laboratorio.

Pasos:
  1. Alarga la cache historica de precios con los dias nuevos de Yahoo,
     empalmando cada serie en el ultimo dia comun (asi un dividendo o split
     reciente no deforma el pasado).
  2. Refresca las caches de SEC y Yahoo si tienen mas de 25 dias.
  3. Control de datos: el ultimo cierre debe ser el del ultimo dia habil del
     mes anterior, al menos el 95 % de los miembros actuales del S&P 500
     deben tener precio ese dia, y el SPY no puede tener saltos raros. Si
     algo falla, termina con error y NO se publica nada.
     Tambien exige el historico de Tiingo de las empresas que dejaron de
     cotizar: sin ellas los resultados salen inflados.
  4. Recalcula cada version con la misma funcion que el laboratorio.

El workflow lo lanza los dias 1 a 3 (si el 1 falla, reintenta) y dos veces por
semana. Si el mes ya esta publicado solo mantiene vivas las caches: GitHub las
borra a los 7 dias sin uso, y rehacer la de Tiingo (50 peticiones por hora)
lleva varias ejecuciones.
"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

import lab_cartera as C
import lab_multifuente as L
import universo_historico as U

REFRESCO_DIAS = 25
MIN_DESLISTADAS = 115   # el 2026-12-09 habia 127 con precio


def fin_de_mes_objetivo(hoy=None):
    hoy = pd.Timestamp(hoy or pd.Timestamp.now(tz="UTC").date())
    return (hoy.replace(day=1) - pd.Timedelta(days=1)).normalize()


def alargar_cache_precios():
    """Anade a la cache historica los dias que faltan hasta hoy."""
    import yfinance as yf
    if not os.path.exists(U.CACHE_PRECIOS_HIST):
        print("  Sin cache historica: la creara cargar_datos_historicos")
        return
    panel = pd.read_parquet(U.CACHE_PRECIOS_HIST)
    fin_global = panel.index.get_level_values(1).max()
    vivos = [t for t in panel.index.get_level_values(0).unique()
             if panel.loc[t].index.max() >= fin_global - pd.Timedelta(days=10)]
    print(f"  Cache hasta {fin_global.date()}; alargando {len(vivos)} series vivas")
    nuevos = {}
    for i in range(0, len(vivos), 150):
        lote = vivos[i:i + 150]
        d = yf.download(lote, start=str((fin_global - pd.Timedelta(days=10)).date()), auto_adjust=True,
                        progress=False, threads=True, group_by="ticker")
        for t in lote:
            try:
                x = d[t] if isinstance(d.columns, pd.MultiIndex) else d
                x = x.dropna(subset=["Close"])
                x.index = pd.to_datetime(x.index).tz_localize(None)
                # nunca se guarda el dia de hoy: podria ser un precio a media sesion
                x = x[x.index < pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()]
                if len(x):
                    nuevos[t] = x[["Open", "High", "Low", "Close", "Volume"]]
            except KeyError:
                continue
        time.sleep(1)
    partes, empalmados = [], 0
    for t in panel.index.get_level_values(0).unique():
        viejo = panel.loc[t]
        n = nuevos.get(t)
        if n is not None:
            comunes = viejo.index.intersection(n.index)
            if len(comunes):
                c0 = comunes[-1]
                f = float(viejo.loc[c0, "Close"]) / float(n.loc[c0, "Close"]) if n.loc[c0, "Close"] else np.nan
                if np.isfinite(f) and f > 0:
                    extra = n[n.index > c0].copy()
                    for col in ("Open", "High", "Low", "Close"):
                        extra[col] = extra[col] * f
                    viejo = pd.concat([viejo, extra])
                    empalmados += 1
        partes.append(viejo.assign(ticker=t).set_index("ticker", append=True).swaplevel())
    nuevo_panel = pd.concat(partes)
    nuevo_panel.index.names = panel.index.names
    nuevo_panel.to_parquet(U.CACHE_PRECIOS_HIST)
    print(f"  Cache alargada hasta {nuevo_panel.index.get_level_values(1).max().date()} ({empalmados} series)")


def refrescar(ruta):
    if os.path.exists(ruta) and (time.time() - os.path.getmtime(ruta)) / 86400 > REFRESCO_DIAS:
        os.remove(ruta)
        print(f"  {os.path.basename(ruta)} tenia mas de {REFRESCO_DIAS} dias: se vuelve a descargar")


def control(ctx, objetivo):
    errores = []
    cierres, bench = ctx["cierres"], ctx["bench"]
    ultimo = cierres.index[cierres.index <= objetivo].max()
    sesiones_spy = bench.index[(bench.index.to_period("M") == objetivo.to_period("M"))]
    if not len(sesiones_spy) or ultimo != sesiones_spy.max():
        errores.append(f"El ultimo cierre disponible ({ultimo.date() if pd.notna(ultimo) else None}) no es "
                       f"el ultimo dia habil del mes ({sesiones_spy.max().date() if len(sesiones_spy) else '?'})")
    comp = U.cargar_composicion()
    miembros = [U.normalizar(t) for t in str(comp.iloc[-1]["tickers"]).split(",") if t.strip()]
    con = [t for t in miembros if t in cierres.columns and pd.notna(cierres.at[ultimo, t])]
    cob = len(con) / max(len(miembros), 1)
    if cob < 0.95:
        errores.append(f"Solo el {100 * cob:.0f}% de los miembros del S&P 500 tiene precio el {ultimo.date()}")
    r = bench.loc[:ultimo].pct_change().iloc[-25:].abs()
    if (r > 0.12).any():
        errores.append(f"Salto raro del SPY: {100 * float(r.max()):.1f}% el {r.idxmax().date()}")
    return errores, ultimo, round(100 * cob, 1)


def ya_publicado(objetivo):
    try:
        hasta = json.load(open(os.path.join(U.DIR, "..", "public", "data", "versiones_ventanas.json")))["datos_hasta"]
        return pd.Timestamp(hasta).to_period("M") >= objetivo.to_period("M")
    except (OSError, ValueError, KeyError):
        return False


def deslistadas():
    if not os.path.exists(U.CACHE_TIINGO):
        return 0
    return pd.read_parquet(U.CACHE_TIINGO, columns=["Close"]).index.get_level_values(0).nunique()


def main():
    objetivo = fin_de_mes_objetivo()
    if ya_publicado(objetivo):
        print(f"Versiones ya publicadas con datos hasta {objetivo.date()}: solo se mantienen las caches")
        alargar_cache_precios()
        C.preparar()
        print(f"Empresas deslistadas con precio de Tiingo: {deslistadas()} (minimo para publicar: {MIN_DESLISTADAS})")
        return
    print(f"Recalculo de Versiones con datos hasta {objetivo.date()}")
    alargar_cache_precios()
    for ruta in (L.CACHE_SEC, L.CACHE_YAHOO):
        refrescar(ruta)
    for k in list(L.TRAMOS):
        a, b = L.TRAMOS[k]
        if k in ("largo", "24m", "validacion"):
            L.TRAMOS[k] = (a, str(objetivo.date()))
    ctx = C.preparar()
    errores, ultimo, cob = control(ctx, objetivo)
    n = deslistadas()
    if n < MIN_DESLISTADAS:
        errores.append(f"Solo {n} empresas deslistadas con precio de Tiingo (minimo {MIN_DESLISTADAS})")
    if errores:
        print("CONTROL DE DATOS FALLIDO: no se publica nada")
        for e in errores:
            print(f"  - {e}")
        sys.exit(2)
    print(f"Control de datos OK: ultimo cierre {ultimo.date()}, cobertura {cob}%")
    ctx["todas"] = [d for d in ctx["todas"] if d <= ultimo]
    C.ventanas_versiones(ctx, extra={"datos_hasta": str(ultimo.date()), "cobertura_%": cob,
                                     "generado": pd.Timestamp.now(tz="UTC").isoformat()})


if __name__ == "__main__":
    main()
