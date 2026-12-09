"""
Laboratorio del Calendario: ¿aciertan los veredictos y la fiabilidad?

Reconstruye, sin mirar el futuro, el veredicto que el Calendario habria dado
DESPUES de cada presentacion de resultados (2016-2026, miembros del S&P 500 en
cada momento) y mide que paso a 5, 20 y 60 sesiones frente al SPY.

- Nota del modelo: las cuatro fuentes principales de v4.3 con el mismo peso
  (tendencia, calidad, resultados, valoracion), calculadas a cierre del mes
  anterior a la entrada con las mismas funciones que lab_multifuente.py.
- Sorpresa: la de Yahoo para esa presentacion (conocida al publicarse).
- Fiabilidad 1-10: mismas piezas y pesos que engine/calendario.py. Los
  objetivos de analistas no tienen historico fiable y cuentan como neutros
  (0,4), igual que en la web cuando faltan.
- Entrada: cierre de la primera sesion despues de la reaccion (la fecha que
  la web marca como "a partir del ...").

Escribe public/data/lab_calendario.json. No toca el motor ni las carteras.
"""
import json
import os

import numpy as np
import pandas as pd

from universo_historico import cargar_datos_historicos, mascara_pertenencia
import lab_multifuente as L
from calendario import fiabilidad

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "..", "public", "data", "lab_calendario.json")
INI, FIN = "2016-01-01", "2026-11-30"
CORTE = "2023-01-01"   # 2016-22 frente a 2023-26
HORIZONTES = (5, 20, 60)
CORE = ("tendencia", "calidad", "resultados", "valoracion")


def notas_core(fecha, cierres, mascara, sec, yh):
    """Nota combinada (cuatro fuentes, mismo peso) y percentil 0-100."""
    hist = cierres.loc[:fecha]
    if len(hist) < 260:
        return None
    px = hist.iloc[-1]
    miembros = mascara.loc[fecha]
    eleg = [t for t in cierres.columns if miembros.get(t, False) and pd.notna(px[t])
            and hist[t].iloc[-253:].notna().sum() > 240]
    if not eleg:
        return None
    h = hist[eleg]
    ret = h.iloc[-22] / h.iloc[-253] - 1
    vol = h.iloc[-253:].pct_change().std() * np.sqrt(252)
    mom = L.nota(ret / vol)
    bajo = h.iloc[-1] < h.iloc[-200:].mean()
    mom[bajo] = mom[bajo].clip(upper=0) - 0.25
    n = pd.DataFrame(index=eleg)
    n["tendencia"] = mom.clip(-1, 1)
    f = L.fundamentales_en(sec, eleg, fecha, px)
    if len(f):
        n["calidad"] = pd.concat([L.nota(f[c]) for c in ("gp_a", "deuda", "devengo")], axis=1).mean(axis=1).reindex(eleg)
        n["valoracion"] = pd.concat([L.nota(f[c]) for c in ("ey", "cfy")], axis=1).mean(axis=1).reindex(eleg)
    else:
        n["calidad"] = np.nan
        n["valoracion"] = np.nan
    n["resultados"] = L.resultados_en(yh, eleg, fecha)
    comb = n[list(CORE)].fillna(0.0).mean(axis=1)
    orden = comb.rank(ascending=False, method="first")
    return pd.DataFrame({"p": (100 * comb.rank(pct=True)).round().astype(int), "top": orden <= 30})


def veredicto_tras(sorpresa, p, top, fiab):
    """Misma regla que la web para resultados ya publicados."""
    if sorpresa > 0 and (top or p >= 70):
        return "Comprar tras resultados" if fiab >= 6 else "Vigilar"
    if sorpresa < 0 and p < 50:
        return "Evitar"
    if sorpresa < 0 and top:
        return "Esperar"
    return "No destaca"


def resumir(df):
    out = {}
    for h in HORIZONTES:
        col = f"ex{h}"
        g = df.dropna(subset=[col])
        if not len(g):
            continue
        bloque = {}
        for clave, x in (("por_etiqueta", g.groupby("etiqueta")),
                         ("por_fiabilidad", g.groupby(pd.cut(g["fiab"], [0, 3, 5, 7, 10],
                                                             labels=["1-3", "4-5", "6-7", "8-10"]), observed=True))):
            bloque[clave] = {str(k): {"n": int(len(v)),
                                      "bate_spy_pct": round(100 * float((v[col] > 0).mean()), 1),
                                      "media_vs_spy_pct": round(100 * float(v[col].mean()), 2),
                                      "mediana_vs_spy_pct": round(100 * float(v[col].median()), 2)}
                             for k, v in x}
        out[str(h)] = bloque
    return out


def main():
    print("Precios (universo historico del S&P 500)...")
    datos, bench_df, comp, _ = cargar_datos_historicos("2014-01-01")
    cierres = pd.DataFrame({t: d["Close"] for t, d in datos.items()}).sort_index()
    spy = bench_df["Close"].reindex(cierres.index).ffill()
    cierres = cierres.loc[spy.dropna().index]
    spy = spy.dropna()
    mascara = mascara_pertenencia(comp, cierres.index, list(cierres.columns))
    m = mascara.loc[INI:FIN]
    tickers = sorted(c for c in m.columns if m[c].any())
    print(f"  {len(tickers)} valores")
    sec = L.cargar_sec(tickers)
    yh = L.cargar_yahoo(tickers)

    idx = cierres.index
    ret = cierres.pct_change()
    meses = L.fechas_mensuales(idx, INI, FIN)
    cache_notas = {}
    filas = []
    for t in tickers:
        s = (yh.get(t) or {}).get("sorpresas")
        if s is None or not len(s) or t not in cierres.columns:
            continue
        s = s.sort_index()
        eventos = [d for d in s.index if pd.Timestamp(INI) <= d <= pd.Timestamp(FIN)]
        for d in eventos:
            dia = d.normalize()
            pos = idx.searchsorted(dia)
            if pos >= len(idx):
                continue
            pos_reac = pos + (1 if d.hour >= 12 else 0)
            pos_ent = pos_reac + 1
            if pos_ent >= len(idx) or not mascara[t].iloc[pos]:
                continue
            ent = idx[pos_ent]
            prev = [x for x in meses if x < dia]
            if not prev:
                continue
            fm = prev[-1]
            if fm not in cache_notas:
                cache_notas[fm] = notas_core(fm, cierres, mascara, sec, yh)
            nc = cache_notas[fm]
            if nc is None or t not in nc.index:
                continue
            p, top = int(nc.at[t, "p"]), bool(nc.at[t, "top"])
            # historial previo: ultimas 4 sorpresas y ultimas 8 reacciones antes de este evento
            antes = s[s.index < d - pd.Timedelta(days=20)]
            h4 = antes.iloc[-4:]
            hist = {"superadas": int((h4 > 0).sum()), "de": int(len(h4))} if len(h4) else None
            movs = []
            for e in antes.index[-8:]:
                q = idx.searchsorted(e.normalize()) + (1 if e.hour >= 12 else 0)
                if 0 < q < len(idx) and pd.notna(ret[t].iloc[q]):
                    movs.append(abs(float(ret[t].iloc[q])))
            reac = {"mov_medio": round(100 * float(np.mean(movs)), 1)} if len(movs) >= 3 else None
            fiab, _ = fiabilidad({}, {"p": p}, hist, reac, None, None)
            etiqueta = veredicto_tras(float(s.loc[d]) if np.ndim(s.loc[d]) == 0 else float(s.loc[d].iloc[0]),
                                      p, top, fiab)
            fila = {"ticker": t, "evento": str(dia.date()), "entrada": str(ent.date()), "p": p, "top": top,
                    "fiab": fiab, "etiqueta": etiqueta}
            p0 = cierres[t].iloc[pos_ent]
            for hz in HORIZONTES:
                if pos_ent + hz < len(idx) and pd.notna(p0):
                    p1 = cierres[t].iloc[pos_ent:pos_ent + hz + 1].ffill().iloc[-1]
                    r = p1 / p0 - 1
                    rs = spy.iloc[pos_ent + hz] / spy.iloc[pos_ent] - 1
                    fila[f"ex{hz}"] = float(r - rs) if pd.notna(r) else np.nan
            filas.append(fila)
        if len(filas) and len(filas) % 2000 < 4:
            print(f"    {len(filas)} eventos...")
    df = pd.DataFrame(filas)
    print(f"Eventos evaluados: {len(df)}")
    # calibracion: ¿acierta mas una fiabilidad alta?
    calib = {}
    for hz in HORIZONTES:
        g = df.dropna(subset=[f"ex{hz}"])
        if len(g) > 50:
            calib[str(hz)] = {
                "spearman_fiab_vs_resultado": round(float(g["fiab"].corr(g[f"ex{hz}"], method="spearman")), 3),
                "por_nota": {str(int(k)): {"n": int(len(v)),
                                           "bate_spy_pct": round(100 * float((v[f'ex{hz}'] > 0).mean()), 1),
                                           "media_vs_spy_pct": round(100 * float(v[f'ex{hz}'].mean()), 2)}
                             for k, v in g.groupby("fiab")}}
    salida = {
        "generado": pd.Timestamp.now(tz="UTC").isoformat(),
        "nota": ("Veredicto tras resultados reconstruido sin mirar el futuro. Entrada al cierre de la primera "
                 "sesion despues de la reaccion. Objetivos de analistas sin historico: cuentan como neutros."),
        "n_eventos": int(len(df)),
        "tramos": {"2016-2022": resumir(df[df["evento"] < CORTE]),
                   "2023-2026": resumir(df[df["evento"] >= CORTE])},
        "calibracion_fiabilidad": calib,
    }
    with open(SALIDA, "w") as f:
        json.dump(salida, f, indent=1, ensure_ascii=False)
    print(f"Guardado {SALIDA}")
    print(json.dumps(salida["tramos"], indent=1, ensure_ascii=False)[:3000])
    print(json.dumps(calib, ensure_ascii=False)[:1500])


if __name__ == "__main__":
    main()
