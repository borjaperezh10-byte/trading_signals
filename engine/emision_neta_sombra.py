"""
Emision neta de acciones en SOMBRA (fuente de la busqueda semanal 14-dic-2026).

Senal = -ln(acciones hoy / acciones hace ~12 meses), con las acciones en
circulacion que cada empresa declara a la SEC (dei:EntityCommonStockSharesOutstanding,
sumando clases) y solo lo presentado (filed) antes de hoy: sin mirar al futuro.
Positiva = la empresa recompra; negativa = amplia capital o diluye.

- Ajuste por splits con yfinance (las acciones de hace 12 meses se multiplican
  por los splits ocurridos entre las dos fechas).
- Cambios de mas del 50 % sin split que los explique (fusiones, datos raros)
  se dejan fuera y se cuentan en "descartes".
- Control de pagos en acciones (SBC): se guarda tambien la variacion de las
  acciones medias diluidas (us-gaap WeightedAverageNumberOfDilutedSharesOutstanding)
  como comprobacion, sin usarla en la senal.

NO entra en la cartera (v4.3 congelada hasta 2027-06-07). Cada dia se guarda la
senal y, al cumplirse 20 y 60 sesiones, se mide su IC (rango) frente a la
rentabilidad posterior, igual que las demas fuentes en sombra.
La cache de la SEC se refresca por tandas (cada empresa como mucho cada 7 dias).
"""
import json
import os
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import requests

from universo_historico import cargar_composicion, normalizar

DIR = os.path.dirname(os.path.abspath(__file__))
RUTA = os.path.join(DIR, "..", "public", "data", "emision_neta_sombra.json")
CACHE = os.path.join(DIR, "cache_emision_neta.pkl")
UA_SEC = os.environ.get("SEC_USER_AGENT") or "trading-signals-lab research@trading-signals.dev"
HORIZONTES = (20, 60)
REFRESCO_DIAS = 7
MAX_CAMBIO = np.log(1.5)


def sec_get(url):
    for _ in range(3):
        try:
            r = requests.get(url, timeout=60, headers={"User-Agent": UA_SEC,
                                                       "Accept-Encoding": "gzip, deflate"})
            time.sleep(0.12)   # limite SEC: 10 peticiones/segundo
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return None
        except Exception:
            time.sleep(2)
    return None


def _serie(unidades):
    if not unidades:
        return None
    df = pd.DataFrame(unidades)
    for c in ("end", "filed"):
        df[c] = pd.to_datetime(df[c], errors="coerce")
    df = df.dropna(subset=["end", "filed", "val"])
    if not len(df):
        return None
    return df


def extraer(facts):
    dei = facts.get("facts", {}).get("dei", {})
    df = _serie(dei.get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares"))
    if df is not None:
        # varias clases en la misma fecha -> se suman; si un dato se repite
        # en varias presentaciones, vale la primera vez que se presento
        df = df.groupby(["end", "filed"], as_index=False)["val"].sum()
        df = df.sort_values("filed").drop_duplicates("end", keep="first").sort_values("end")
    dil = facts.get("facts", {}).get("us-gaap", {}).get(
        "WeightedAverageNumberOfDilutedSharesOutstanding", {}).get("units", {}).get("shares")
    dd = _serie(dil)
    if dd is not None and "start" in dd:
        dd["start"] = pd.to_datetime(dd["start"], errors="coerce")
        dur = (dd["end"] - dd["start"]).dt.days
        dd = dd[(dur > 80) & (dur < 100)][["end", "filed", "val"]]
        dd = dd.sort_values("filed").drop_duplicates("end", keep="first").sort_values("end")
    else:
        dd = None
    return {"acciones": df, "diluidas": dd}


def cambio_12m(df, hoy):
    """(fecha_fin_reciente, fecha_fin_previa, ratio) con datos presentados antes de hoy."""
    if df is None:
        return None
    v = df[df["filed"] <= hoy]
    if len(v) < 2:
        return None
    ult = v.iloc[-1]
    if (hoy - ult["end"]).days > 200:       # dato demasiado viejo
        return None
    obj = ult["end"] - pd.Timedelta(days=365)
    cand = v[(v["end"] - obj).abs() <= pd.Timedelta(days=45)]
    if not len(cand) or cand.iloc[0]["val"] <= 0 or ult["val"] <= 0:
        return None
    prev = cand.iloc[(cand["end"] - obj).abs().argsort().iloc[0]]
    return ult["end"], prev["end"], float(ult["val"]) / float(prev["val"])


def factor_splits(splits, desde, hasta):
    if splits is None or not len(splits):
        return 1.0
    s = splits[(splits.index > desde) & (splits.index <= hasta)]
    return float(np.prod(s.values)) if len(s) else 1.0


def actualizar_cache(miembros, hoy):
    cache = pd.read_pickle(CACHE) if os.path.exists(CACHE) else {}
    tabla = sec_get("https://www.sec.gov/files/company_tickers.json")
    if tabla is None:
        print("SEC: sin tabla ticker->CIK; uso la cache")
        return cache
    cik = {normalizar(v["ticker"]): int(v["cik_str"]) for v in tabla.values()}
    viejos = [t for t in miembros if t in cik and (
        t not in cache or (hoy - cache[t]["bajado"]).days >= REFRESCO_DIAS)]
    print(f"SEC: {len(viejos)} empresas por refrescar de {len(miembros)}")
    for i, t in enumerate(viejos):
        f = sec_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik[t]:010d}.json")
        if f is not None:
            try:
                cache[t] = {"bajado": hoy, **extraer(f)}
            except Exception as e:
                print(f"  {t}: {type(e).__name__}")
        if (i + 1) % 100 == 0:
            print(f"  {i + 1}/{len(viejos)}")
            pd.to_pickle(cache, CACHE)
    pd.to_pickle(cache, CACHE)
    return cache


def evaluar(estado, cierres):
    for f, sen in estado["senales"].items():
        ev = estado["evaluacion"].setdefault(f, {})
        fecha = pd.Timestamp(f)
        if fecha not in cierres.index:
            continue
        pos = cierres.index.get_loc(fecha)
        p = pd.Series(sen, dtype=float).dropna()
        p = p[p.index.isin(cierres.columns)]
        for h in HORIZONTES:
            if str(h) in ev or pos + h >= len(cierres.index):
                continue
            fin = cierres.index[pos + h]
            real = (cierres.loc[fin, p.index] / cierres.loc[fecha, p.index] - 1).dropna()
            if len(real) > 50:
                ev[str(h)] = round(float(p.reindex(real.index).rank().corr(real.rank())), 4)
                print(f"  {f} IC{h}: {ev[str(h)]}")


def main():
    import yfinance as yf
    comp = cargar_composicion()
    miembros = sorted({normalizar(t) for t in str(comp.iloc[-1]["tickers"]).split(",") if t})
    estado = json.load(open(RUTA)) if os.path.exists(RUTA) else {"senales": {}, "evaluacion": {}}

    datos = yf.download(miembros, period="2y", auto_adjust=True, progress=False,
                        threads=True, actions=True)
    cierres = datos["Close"]
    splits_df = datos["Stock Splits"] if "Stock Splits" in datos else None
    evaluar(estado, cierres)
    hoy_txt = str(cierres.index[-1].date())
    hoy = pd.Timestamp(datetime.now(timezone.utc).date())

    if hoy_txt not in estado["senales"]:
        cache = actualizar_cache(miembros, hoy)
        sen, sbc, descartes = {}, {}, []
        for t in miembros:
            c = cache.get(t)
            if not c:
                continue
            r = cambio_12m(c["acciones"], hoy)
            if r is None:
                continue
            fin, ini, ratio = r
            sp = None
            if splits_df is not None and t in splits_df:
                sp = splits_df[t]
                sp = sp[sp > 0]
            # splits anteriores a 1 anio no los ve yfinance(2y): si el ratio
            # parece un split (>=1.9x o <=0.55x) y no hay split, se descarta abajo
            ratio_aj = ratio / factor_splits(sp, ini, fin)
            x = -np.log(ratio_aj)
            if abs(x) > MAX_CAMBIO:
                descartes.append({"ticker": t, "ratio": round(ratio_aj, 3)})
                continue
            sen[t] = round(float(x), 5)
            d = cambio_12m(c["diluidas"], hoy)
            if d is not None:
                sbc[t] = round(float(-np.log(d[2] / factor_splits(sp, d[1], d[0]))), 5)
        estado["senales"][hoy_txt] = sen
        estado.setdefault("control_diluidas", {})[hoy_txt] = sbc
        estado["descartes_ultimo"] = descartes
        # coherencia con las acciones medias diluidas (deberian ir en la misma direccion)
        comun = sorted(set(sen) & set(sbc))
        corr = (pd.Series(sen)[comun].rank().corr(pd.Series(sbc)[comun].rank())
                if len(comun) > 50 else None)
        estado["coherencia_diluidas"] = None if corr is None else round(float(corr), 3)
        print(f"Senal {hoy_txt}: {len(sen)} empresas, {len(descartes)} descartes, "
              f"corr con diluidas {estado['coherencia_diluidas']}")

    ev = pd.DataFrame(estado["evaluacion"]).T
    estado["resumen"] = {f"ic_{c}": {"ic_medio": round(float(ev[c].mean()), 4),
                                     "n_fechas": int(ev[c].count())}
                         for c in ev.columns if ev[c].count()} if len(ev) else {}
    for clave in ("senales", "control_diluidas"):
        for f in sorted(estado.get(clave, {}))[:-260]:
            estado[clave].pop(f)
    for f in list(estado["evaluacion"]):
        if f not in estado["senales"]:
            estado["evaluacion"].pop(f)
    estado["actualizado"] = datetime.now(timezone.utc).isoformat()
    with open(RUTA, "w") as f:
        json.dump(estado, f)
    print(f"Guardado {RUTA}. Resumen: {estado['resumen']}")


if __name__ == "__main__":
    main()
