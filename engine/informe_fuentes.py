"""Informe trimestral de fuentes (Borja, 2026-12-09).

El primer dia habil de enero, abril, julio y octubre mide, EN VIVO (desde
que se guardan), cuanto acierta cada fuente: IC (correlacion de rangos entre
la nota y la rentabilidad posterior) a 20 y 60 sesiones, acumulado y del
ultimo trimestre, y cuantos meses lleva con IC positivo.

Reglas (las de siempre):
  - En sombra -> candidata a activa (entraria con un 5 %) tras 6 meses con IC
    positivo. Como la v4.3 esta congelada hasta el 7-jun-2027, una candidata
    solo podria entrar en ese rebalanceo.
  - 12 meses con IC acumulado negativo -> descartar.
  - Kronos: se retira si en 6 meses no tiene IC positivo.
No toca el modelo. Escribe public/data/informe_fuentes.json.

Datos: public/data/fotos_fuentes/*.json (foto semanal de todas las notas),
finnhub_sombra.json y kronos_sombra.json (ya traen su IC a 20 sesiones).
"""
import glob
import json
import os
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

DIR = os.path.dirname(os.path.abspath(__file__))
DATOS = os.path.join(DIR, "..", "public", "data")
SALIDA = os.path.join(DATOS, "informe_fuentes.json")
# Auditoria externa (2026-12-09): la calidad tuvo IC negativo en 2023-26
# (-0,023 a 1 mes, -0,034 a 3 meses). Se vigila aparte.
SEGUIMIENTO_ESPECIAL = {"calidad": "IC negativo en 2023-26 en el backtest (−0,023 a 1 mes). Si sigue negativo en vivo 6 meses, se propone pasarla a sombra en junio de 2027."}
ACTIVAS = {"tendencia", "calidad", "resultados", "valoracion"}
NOMBRES = {"tendencia": "Tendencia", "calidad": "Calidad", "resultados": "Resultados y analistas",
           "valoracion": "Valoración", "directivos": "Compras de directivos (insiders)",
           "estabilidad": "Baja volatilidad", "sorpresa_sec": "Sorpresa de beneficios (SEC)",
           "reaccion_resultados": "Reacción a resultados", "maximo_52s": "Cerca de máximos de 52 semanas",
           "precio_objetivo": "Precio objetivo de analistas", "casas_buenas": "Casas de análisis con acierto",
           "cortos": "Posiciones cortas (FINRA)", "rentabilidad_bruta": "Rentabilidad bruta",
           "inversores_13f": "Grandes inversores (13F)", "pead_volumen": "Deriva tras resultados con volumen",
           "solo_sorpresa_yahoo": "Solo sorpresa (Yahoo)", "solo_recomendaciones_yahoo": "Solo recomendaciones (Yahoo)",
           "finnhub_rec_nivel": "Finnhub: nivel de recomendación", "finnhub_rec_cambio": "Finnhub: cambio de recomendación",
           "finnhub_noticias_7d": "Finnhub: noticias 7 días", "kronos": "Kronos (modelo de velas)",
           "emision_neta": "Emisión neta de acciones (SEC)"}


def toca_informe(hoy):
    """Desde el primer dia habil del trimestre y hasta que el informe de ese
    trimestre exista (asi un retraso de GitHub no lo deja sin publicar)."""
    if hoy.month not in (1, 4, 7, 10):
        return False
    d = hoy.replace(day=1)
    while d.weekday() >= 5 or (d.month == 1 and d.day == 1):   # 1 de enero, festivo en NYSE
        d += pd.Timedelta(days=1)
    if hoy < d:
        return False
    try:
        return pd.Timestamp(json.load(open(SALIDA))["fecha"]) < d
    except (OSError, ValueError, KeyError):
        return True


def spearman(a, b):
    m = a.notna() & b.notna()
    if m.sum() < 30 or a[m].nunique() < 5:
        return np.nan
    return float(a[m].rank().corr(b[m].rank()))


def series_ic_fotos():
    """{fuente: DataFrame(fecha, ic20, ic60)} desde las fotos semanales."""
    import yfinance as yf
    fotos = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(DATOS, "fotos_fuentes", "*.json")))]
    if not fotos:
        return {}
    tickers = sorted({t for f in fotos for t in f["precios"]})
    d = yf.download(tickers, start=fotos[0]["fecha"], auto_adjust=True, progress=False, threads=True)["Close"]
    d.index = pd.to_datetime(d.index).tz_localize(None)
    out = {}
    for f in fotos:
        f0 = pd.Timestamp(f["fecha"])
        if f0 not in d.index:
            continue
        p0 = d.index.get_loc(f0)
        base = d.iloc[p0]
        fila = {}
        for h in (20, 60):
            if p0 + h < len(d.index):
                fila[h] = d.iloc[p0 + h] / base - 1     # serie ajustada en ambos extremos
        for fuente, notas in f["notas"].items():
            s = pd.Series(notas, dtype=float)
            r = {"fecha": f0, "ic20": np.nan, "ic60": np.nan}   # sin madurar todavia
            for h, ret in fila.items():
                r[f"ic{h}"] = spearman(s, ret.reindex(s.index))
            out.setdefault(fuente, []).append(r)
    return {k: pd.DataFrame(v).set_index("fecha") for k, v in out.items()}


def series_ic_externas():
    out = {}
    try:
        fh = json.load(open(os.path.join(DATOS, "finnhub_sombra.json")))
        ev = pd.DataFrame(fh.get("evaluacion") or {}).T
        for c in ev.columns:
            out[f"finnhub_{c}"] = pd.DataFrame({"ic20": pd.to_numeric(ev[c], errors="coerce")},
                                               index=pd.to_datetime(ev.index))
    except (OSError, ValueError):
        pass
    try:
        kr = json.load(open(os.path.join(DATOS, "kronos_sombra.json")))
        ev = pd.DataFrame(kr.get("evaluacion") or {}).T
        if "ic" in ev:
            out["kronos"] = pd.DataFrame({"ic20": pd.to_numeric(ev["ic"], errors="coerce")},
                                         index=pd.to_datetime(ev.index))
    except (OSError, ValueError):
        pass
    try:
        em = json.load(open(os.path.join(DATOS, "emision_neta_sombra.json")))
        ev = pd.DataFrame(em.get("evaluacion") or {}).T.reindex(columns=["20", "60"])
        if ev.notna().any().any():
            out["emision_neta"] = pd.DataFrame({"ic20": pd.to_numeric(ev["20"], errors="coerce"),
                                                "ic60": pd.to_numeric(ev["60"], errors="coerce")},
                                               index=pd.to_datetime(ev.index))
    except (OSError, ValueError):
        pass
    return out


def resumen(nombre, df, hoy):
    trim = df[df.index >= hoy - pd.DateOffset(months=3)]
    mens = df["ic20"].dropna().groupby(df["ic20"].dropna().index.to_period("M")).mean()
    meses = len(mens)
    ult6 = mens.iloc[-6:]
    pos6 = int((ult6 > 0).sum())
    acum20 = df["ic20"].dropna()
    t20 = (float(acum20.mean() / (acum20.std(ddof=1) / np.sqrt(len(acum20)))) if len(acum20) > 2 and acum20.std() > 0 else None)
    r = {"fuente": nombre, "nombre": NOMBRES.get(nombre, nombre), "estado": "activa" if nombre in ACTIVAS else "sombra",
         "ic20_acumulado": round(float(acum20.mean()), 4) if len(acum20) else None, "t20": round(t20, 2) if t20 else None,
         "ic60_acumulado": round(float(df["ic60"].dropna().mean()), 4) if "ic60" in df and df["ic60"].notna().any() else None,
         "ic20_trimestre": round(float(trim["ic20"].dropna().mean()), 4) if trim["ic20"].notna().any() else None,
         "ic60_trimestre": (round(float(trim["ic60"].dropna().mean()), 4)
                            if "ic60" in trim and trim["ic60"].notna().any() else None),
         "meses_con_datos": meses, "meses_positivos_ultimos_6": pos6}
    if nombre in ACTIVAS:
        v = "Activa: se vigila. Si su IC acumulado fuera negativo 12 meses, se propondría bajarla en junio de 2027."
        if meses >= 12 and (r["ic20_acumulado"] or 0) < 0:
            v = "Activa con IC negativo 12 meses: propuesta para revisar su peso en junio de 2027."
    elif nombre == "kronos" and meses >= 6 and (r["ic20_acumulado"] or 0) <= 0:
        v = "Descartar: 6 meses sin IC positivo (regla de Kronos)."
    elif meses >= 12 and (r["ic20_acumulado"] or 0) < 0:
        v = "Descartar: 12 meses con IC negativo."
    elif meses >= 6 and pos6 >= 5 and (r["ic20_acumulado"] or 0) > 0:
        v = "Candidata para junio de 2027: 6 meses con IC positivo (entraría con un 5 %)."
    else:
        v = f"Sigue en prueba: {meses} de 6 meses necesarios" if meses < 6 else "Sigue en prueba: IC aún poco claro."
    if nombre in SEGUIMIENTO_ESPECIAL:
        r["seguimiento_especial"] = SEGUIMIENTO_ESPECIAL[nombre]
        if meses >= 6 and (r["ic20_acumulado"] or 0) < 0:
            v = ("Seguimiento especial: IC negativo en vivo durante 6 meses o más. Propuesta: pasarla a sombra "
                 "(peso 0) en el rebalanceo de junio de 2027 y repartir su 25 % entre las otras tres.")
    r["veredicto"] = v
    return r


def main():
    hoy = pd.Timestamp(datetime.now(timezone.utc).date())
    if "--forzar" not in sys.argv and not toca_informe(hoy):
        print(f"{hoy.date()} no toca informe (o ya esta hecho): no se hace nada")
        return
    series = series_ic_fotos()
    series.update(series_ic_externas())
    filas = [resumen(k, v, hoy) for k, v in series.items() if len(v)]
    filas.sort(key=lambda r: (r["estado"] != "activa", -(r["ic20_acumulado"] or -9)))
    cands = [r["nombre"] for r in filas if r["veredicto"].startswith("Candidata")]
    desc = [r["nombre"] for r in filas if r["veredicto"].startswith("Descartar")]
    medidas = sum(r["ic20_acumulado"] is not None for r in filas)
    texto = (f"Informe de fuentes del {hoy.date()}: {medidas} de {len(filas)} fuentes con resultados a 20 sesiones. "
             + ("" if medidas else "Las primeras señales guardadas aún no han cumplido 20 sesiones. ")
             + (f"Candidatas para junio de 2027: {', '.join(cands)}. " if cands else "Ninguna candidata todavía. ")
             + (f"Para descartar: {', '.join(desc)}." if desc else "Ninguna para descartar."))
    salida = {"generado": datetime.now(timezone.utc).isoformat(), "fecha": str(hoy.date()),
              "resumen": texto, "fuentes": filas,
              "reglas": "Sombra -> candidata tras 6 meses con IC positivo (entra con 5 % en el rebalanceo de junio de 2027, por la congelación). "
                        "12 meses con IC negativo -> descartar. Kronos: sin IC positivo en 6 meses -> retirar."}
    with open(SALIDA, "w") as f:
        json.dump(salida, f, indent=1, ensure_ascii=False)
    print(texto)
    for r in filas:
        print(f"  {r['nombre']:<40} IC20 {r['ic20_acumulado']} (trim {r['ic20_trimestre']}) "
              f"IC60 {r['ic60_acumulado']} | {r['meses_con_datos']} meses | {r['veredicto']}")


if __name__ == "__main__":
    main()
