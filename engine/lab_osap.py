"""
Contraste academico con Open Source Asset Pricing (Chen y Zimmermann).

Descarga las rentabilidades long-short de las anomalias publicadas (datos
CRSP/Compustat sin sesgo de supervivencia) y mide, para las que se parecen a
nuestras fuentes, cuanto rendian antes y despues de 2016. Sirve para fijar
pesos de partida con evidencia externa, no para operar.

Salida: public/data/lab_osap.json
"""
import json
import os

import numpy as np
import pandas as pd

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "..", "public", "data", "lab_osap.json")

# nuestra fuente -> senales equivalentes en Open Source Asset Pricing
MAPA = {
    "tendencia": ["Mom12m", "Mom6m", "MomRev", "High52"],
    "calidad": ["GP", "Accruals", "Leverage", "RoE", "OperProf"],
    "valoracion": ["EP", "CF", "BM", "SP"],
    "resultados": ["EarningsSurprise", "AnalystRevision", "ChangeInRecommendation",
                   "AnnouncementReturn", "REV6"],
    "directivos": ["Insider"],
    "estabilidad": ["IdioVol3F", "Beta", "MaxRet"],
    "cortos": ["ShortInterest"],
    "precio_objetivo": ["AnalystValue"],
}


def metr(r):
    r = r.dropna()
    if len(r) < 12:
        return None
    m, s = r.mean(), r.std()
    return {"anual_pct": round(12 * m, 2), "t": round(float(m / s * np.sqrt(len(r))), 2) if s > 0 else None,
            "meses": int(len(r))}


def main():
    import openassetpricing as oap
    ap = oap.OpenAP()
    df = ap.dl_port("op", "pandas")
    print("Columnas:", list(df.columns), "filas:", len(df))
    col_sen = next(c for c in df.columns if c.lower().startswith("signal"))
    col_port = next(c for c in df.columns if c.lower() == "port")
    col_fecha = next(c for c in df.columns if c.lower() in ("date", "yyyymm"))
    col_ret = next(c for c in df.columns if c.lower() == "ret")
    ls = df[df[col_port].astype(str).str.upper() == "LS"].copy()
    ls["fecha"] = pd.to_datetime(ls[col_fecha].astype(str).str[:7].str.replace("-", ""),
                                 format="%Y%m", errors="coerce")
    disponibles = set(ls[col_sen].unique())
    print(f"{len(disponibles)} senales; ultima fecha {ls['fecha'].max()}")
    salida = {"fuente": "Open Source Asset Pricing, portafolios long-short del paper original",
              "ultima_fecha": str(ls["fecha"].max().date()), "por_fuente": {}}
    for nuestra, lista in MAPA.items():
        filas = {}
        for s in lista:
            cand = [x for x in disponibles if x.lower() == s.lower()]
            if not cand:
                continue
            r = ls[ls[col_sen] == cand[0]].set_index("fecha")[col_ret].sort_index()
            filas[cand[0]] = {"1990_2015": metr(r["1990":"2015"]),
                              "2016_fin": metr(r["2016":])}
        ant = [v["1990_2015"]["anual_pct"] for v in filas.values() if v["1990_2015"]]
        pos = [v["2016_fin"]["anual_pct"] for v in filas.values() if v["2016_fin"]]
        salida["por_fuente"][nuestra] = {
            "senales": filas,
            "media_1990_2015": round(float(np.mean(ant)), 2) if ant else None,
            "media_2016_fin": round(float(np.mean(pos)), 2) if pos else None}
        print(f"  {nuestra:<16} 1990-2015 {salida['por_fuente'][nuestra]['media_1990_2015']}%/año | "
              f"2016-fin {salida['por_fuente'][nuestra]['media_2016_fin']}%/año | "
              + ", ".join(f"{k}: {v['2016_fin']['anual_pct'] if v['2016_fin'] else '-'}" for k, v in filas.items()))
    with open(SALIDA, "w") as f:
        json.dump(salida, f, indent=1)
    print(f"Guardado {SALIDA}")


if __name__ == "__main__":
    main()
