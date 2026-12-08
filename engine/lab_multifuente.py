"""
=============================================================================
 LABORATORIO MULTIFUENTE  --  prueba la propuesta de fuentes y pesos
=============================================================================

 Que hace
 --------
 Cada fin de mes, para cada accion que ESTABA en el S&P 500 ese dia
 (universo historico, sin sesgo de supervivencia), calcula una nota de
 -1 a +1 por fuente usando SOLO informacion publicada antes de esa fecha:

   1. tendencia    momentum 12-1 meses ajustado por volatilidad (precios)
   2. calidad      rentabilidad bruta/activos, deuda, calidad del beneficio
                   (SEC, cuentas anuales, por fecha de presentacion)
   3. resultados   sorpresa del ultimo trimestre + cambios de recomendacion
                   de analistas en 90 dias (Yahoo)
   4. valoracion   beneficio y caja operativa frente a capitalizacion (SEC)
   5. directivos   compras en mercado abierto de directivos en 90 dias
                   (SEC, formularios 3/4/5)

 Noticias e informes externos no tienen historico fiable: se miden en
 sombra hacia delante, no aqui.

 Luego mide:
   - IC de cada fuente: correlacion de rangos entre la nota de hoy y la
     rentabilidad del mes siguiente (y de los 3 meses siguientes).
   - Carteras: top 10 por la nota combinada con los pesos propuestos,
     rebalanceo mensual, costes 0,10% por lado, filtro de regimen.
     Comparada con SPY, con "solo tendencia" y con cada fuente sola.

 Tramos:
   24m    diciembre 2024 - noviembre 2026 (lo que pidio Borja)
   largo  2016 - 2026, como contexto: 24 meses son pocos para juzgar
=============================================================================
"""

import io
import json
import os
import time
import zipfile

import numpy as np
import pandas as pd

from universo_historico import (cargar_datos_historicos, mascara_pertenencia,
                                normalizar)

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "..", "public", "data", "lab_multifuente.json")
CACHE_SEC = os.path.join(DIR, "cache_sec_fundamentales.pkl")
CACHE_INSIDERS = os.path.join(DIR, "cache_sec_insiders.parquet")
CACHE_YAHOO = os.path.join(DIR, "cache_yahoo_eventos.pkl")

# La SEC exige identificarse en el User-Agent. Se puede fijar con el
# secreto SEC_USER_AGENT ("Nombre correo@dominio").
UA_SEC = os.environ.get("SEC_USER_AGENT") or "trading-signals-lab research@trading-signals.dev"

PESOS = {  # pesos propuestos (noticias e informes en sombra -> fuera)
    "tendencia": 25, "calidad": 20, "resultados": 20,
    "valoracion": 10, "directivos": 10,
}
TRAMOS = {
    "24m": ("2024-11-29", "2026-11-30"),
    "largo": ("2015-12-31", "2026-11-30"),
}
N_CARTERA = 10
COSTE = 0.001          # 0,10% por lado sobre el capital que rota
EXPOSICION_RIESGO = 0.5  # exposicion si SPY < media de 200 sesiones


# ---------------------------------------------------------------------------
#  Utilidades
# ---------------------------------------------------------------------------

def nota(serie):
    """Percentil transversal llevado a [-1, 1]. NaN se queda NaN."""
    s = serie.astype(float)
    r = s.rank(pct=True)
    return 2 * r - 1


def get(url, ua=None, intentos=3):
    import requests
    for i in range(intentos):
        try:
            r = requests.get(url, timeout=120,
                             headers={"User-Agent": ua or UA_SEC,
                                      "Accept-Encoding": "gzip, deflate"})
            if r.status_code == 200:
                return r
            if r.status_code == 404:
                return None
        except Exception:
            pass
        time.sleep(2 * (i + 1))
    return None


# ---------------------------------------------------------------------------
#  Fuente 2 y 4: fundamentales SEC (companyfacts)
# ---------------------------------------------------------------------------

CONCEPTOS = {
    "gp": ["GrossProfit"],
    "ingresos": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                 "SalesRevenueNet"],
    "coste_ventas": ["CostOfRevenue", "CostOfGoodsAndServicesSold"],
    "beneficio": ["NetIncomeLoss"],
    "cfo": ["NetCashProvidedByUsedInOperatingActivities"],
    "activos": ["Assets"],
    "pasivos": ["Liabilities"],
    "patrimonio": ["StockholdersEquity"],
}


def _hechos(facts, nombres, anual):
    """Devuelve DataFrame (end, filed, val) del primer concepto con datos."""
    gaap = facts.get("facts", {}).get("us-gaap", {})
    for n in nombres:
        unidades = gaap.get(n, {}).get("units", {}).get("USD")
        if not unidades:
            continue
        df = pd.DataFrame(unidades)
        if "form" in df:
            df = df[df["form"].isin(["10-K", "10-K/A", "10-Q", "10-Q/A",
                                     "20-F", "40-F"])]
        df["end"] = pd.to_datetime(df["end"], errors="coerce")
        df["filed"] = pd.to_datetime(df["filed"], errors="coerce")
        if anual:
            if "start" not in df:
                continue
            df["start"] = pd.to_datetime(df["start"], errors="coerce")
            dur = (df["end"] - df["start"]).dt.days
            df = df[(dur > 340) & (dur < 390)]
        df = df.dropna(subset=["end", "filed", "val"])
        if len(df):
            return df[["end", "filed", "val"]].sort_values(["filed", "end"])
    return None


def _acciones(facts):
    dei = facts.get("facts", {}).get("dei", {})
    u = dei.get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares")
    if not u:
        return None
    df = pd.DataFrame(u)
    df["end"] = pd.to_datetime(df["end"], errors="coerce")
    df["filed"] = pd.to_datetime(df["filed"], errors="coerce")
    df = df.dropna(subset=["end", "filed", "val"])
    # varias clases de accion en la misma fecha -> se suman
    df = df.groupby(["end", "filed"], as_index=False)["val"].sum()
    return df.sort_values(["filed", "end"])


def cargar_sec(tickers):
    """{ticker: {campo: DataFrame(end, filed, val)}} con cache en disco."""
    cache = pd.read_pickle(CACHE_SEC) if os.path.exists(CACHE_SEC) else {}
    faltan = [t for t in tickers if t not in cache]
    if not faltan:
        return cache
    r = get("https://www.sec.gov/files/company_tickers.json")
    if r is None:
        print("    SEC: no se pudo bajar la tabla ticker->CIK")
        return cache
    cik = {normalizar(v["ticker"]): int(v["cik_str"]) for v in r.json().values()}
    print(f"    SEC: {len(faltan)} empresas por descargar "
          f"({sum(t in cik for t in faltan)} con CIK actual)")
    for i, t in enumerate(faltan):
        cache[t] = None
        if t in cik:
            rr = get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik[t]:010d}.json")
            if rr is not None:
                try:
                    f = rr.json()
                    d = {k: _hechos(f, v, anual=k in ("gp", "ingresos", "coste_ventas",
                                                     "beneficio", "cfo"))
                         for k, v in CONCEPTOS.items()}
                    d["acciones"] = _acciones(f)
                    cache[t] = d
                except Exception as e:
                    print(f"    SEC {t}: {type(e).__name__}")
            time.sleep(0.12)   # limite SEC: 10 peticiones/segundo
        if (i + 1) % 100 == 0:
            print(f"    SEC: {i + 1}/{len(faltan)}")
            pd.to_pickle(cache, CACHE_SEC)
    pd.to_pickle(cache, CACHE_SEC)
    return cache


def _ultimo(df, fecha):
    """Ultimo valor presentado (filed) antes de 'fecha'."""
    if df is None:
        return np.nan
    v = df[df["filed"] <= fecha]
    if not len(v):
        return np.nan
    v = v[v["end"] == v["end"].max()]
    if (fecha - v["end"].iloc[-1]).days > 550:   # dato demasiado viejo
        return np.nan
    return float(v["val"].iloc[-1])


def fundamentales_en(sec, tickers, fecha, precios):
    filas = {}
    for t in tickers:
        d = sec.get(t)
        if not d:
            continue
        a = _ultimo(d["activos"], fecha)
        if not a or np.isnan(a) or a <= 0:
            continue
        gp = _ultimo(d["gp"], fecha)
        if np.isnan(gp):
            gp = _ultimo(d["ingresos"], fecha) - _ultimo(d["coste_ventas"], fecha)
        ni = _ultimo(d["beneficio"], fecha)
        cfo = _ultimo(d["cfo"], fecha)
        pas = _ultimo(d["pasivos"], fecha)
        if np.isnan(pas):
            pas = a - _ultimo(d["patrimonio"], fecha)
        acc = _ultimo(d["acciones"], fecha)
        px = precios.get(t, np.nan)
        cap = acc * px if acc and not np.isnan(acc) else np.nan
        filas[t] = {
            "gp_a": gp / a if not np.isnan(gp) else ni / a,
            "deuda": -pas / a,
            "devengo": -(ni - cfo) / a,
            "ey": ni / cap if cap and cap > 0 else np.nan,
            "cfy": cfo / cap if cap and cap > 0 else np.nan,
        }
    return pd.DataFrame(filas).T


# ---------------------------------------------------------------------------
#  Fuente 5: compras de directivos (SEC Form 3/4/5 data sets)
# ---------------------------------------------------------------------------

def _trimestres(ini, fin):
    p = pd.Period(pd.Timestamp(ini), "Q")
    while p <= pd.Period(pd.Timestamp(fin), "Q"):
        yield f"{p.year}q{p.quarter}"
        p += 1


def _leer_tsv(z, nombre, cols):
    with z.open(nombre) as f:
        return pd.read_csv(f, sep="\t", usecols=cols, dtype=str,
                           on_bad_lines="skip", low_memory=False)


def cargar_insiders(ini, fin):
    previo = pd.read_parquet(CACHE_INSIDERS) if os.path.exists(CACHE_INSIDERS) else None
    hechos = set(previo["trimestre"].unique()) if previo is not None else set()
    partes = [previo] if previo is not None else []
    ultimo_q = f"{pd.Timestamp.today().year}q{pd.Timestamp.today().quarter}"
    for q in _trimestres(ini, fin):
        if q in hechos or q >= ultimo_q:
            continue
        url = ("https://www.sec.gov/files/structureddata/data/"
               f"insider-transactions-data-sets/{q}_form345.zip")
        r = get(url)
        if r is None:
            print(f"    insiders {q}: no disponible")
            continue
        try:
            z = zipfile.ZipFile(io.BytesIO(r.content))
            nombres = {n.split("/")[-1].upper(): n for n in z.namelist()}
            sub = _leer_tsv(z, nombres["SUBMISSION.TSV"],
                            ["ACCESSION_NUMBER", "FILING_DATE", "ISSUERTRADINGSYMBOL"])
            tr = _leer_tsv(z, nombres["NONDERIV_TRANS.TSV"],
                           ["ACCESSION_NUMBER", "TRANS_CODE", "TRANS_SHARES",
                            "TRANS_PRICEPERSHARE"])
            ow = _leer_tsv(z, nombres["REPORTINGOWNER.TSV"],
                           ["ACCESSION_NUMBER", "RPTOWNERCIK"])
            tr = tr[tr["TRANS_CODE"] == "P"]
            ow = ow.drop_duplicates("ACCESSION_NUMBER")
            df = tr.merge(sub, on="ACCESSION_NUMBER").merge(ow, on="ACCESSION_NUMBER")
            df["fecha"] = pd.to_datetime(df["FILING_DATE"], format="%d-%b-%Y",
                                         errors="coerce")
            df["importe"] = (pd.to_numeric(df["TRANS_SHARES"], errors="coerce")
                             * pd.to_numeric(df["TRANS_PRICEPERSHARE"], errors="coerce"))
            df["ticker"] = df["ISSUERTRADINGSYMBOL"].fillna("").map(normalizar)
            df = df[["ticker", "fecha", "RPTOWNERCIK", "importe"]].dropna(subset=["fecha"])
            df["trimestre"] = q
            partes.append(df)
            print(f"    insiders {q}: {len(df)} compras")
        except Exception as e:
            print(f"    insiders {q}: {type(e).__name__} {e}")
        time.sleep(0.5)
    if not partes:
        return pd.DataFrame(columns=["ticker", "fecha", "RPTOWNERCIK", "importe"])
    todo = pd.concat(partes, ignore_index=True)
    todo.to_parquet(CACHE_INSIDERS)
    return todo


def directivos_en(ins, tickers, fecha):
    v = ins[(ins["fecha"] <= fecha) & (ins["fecha"] > fecha - pd.Timedelta(days=90))]
    v = v[v["ticker"].isin(tickers)]
    s = pd.Series(np.nan, index=tickers)
    s[:] = 0.0                               # sin compras = neutral
    if len(v):
        g = v.groupby("ticker").agg(n=("RPTOWNERCIK", "nunique"),
                                    imp=("importe", "sum"))
        bruto = g["n"] + np.log1p(g["imp"].fillna(0)) / 20
        # solo los que compran reciben nota positiva (0, 1]
        s.loc[g.index] = bruto.rank(pct=True)
    return s


# ---------------------------------------------------------------------------
#  Fuente 3: sorpresas de resultados y cambios de recomendacion (Yahoo)
# ---------------------------------------------------------------------------

def cargar_yahoo(tickers):
    import yfinance as yf
    cache = pd.read_pickle(CACHE_YAHOO) if os.path.exists(CACHE_YAHOO) else {}
    faltan = [t for t in tickers if t not in cache]
    print(f"    Yahoo eventos: {len(faltan)} por descargar")
    for i, t in enumerate(faltan):
        d = {"sorpresas": None, "ratings": None}
        try:
            tk = yf.Ticker(t)
            try:
                e = tk.get_earnings_dates(limit=40)
                if e is not None and len(e):
                    e = e.copy()
                    e.index = pd.to_datetime(e.index).tz_localize(None)
                    col = [c for c in e.columns if "Surprise" in c]
                    if col:
                        d["sorpresas"] = e[col[0]].dropna().astype(float)
            except Exception:
                pass
            try:
                u = tk.upgrades_downgrades
                if u is not None and len(u):
                    u = u.copy()
                    u.index = pd.to_datetime(u.index).tz_localize(None)
                    d["ratings"] = u[["Action"]]
            except Exception:
                pass
        except Exception:
            pass
        cache[t] = d
        time.sleep(0.4)
        if (i + 1) % 100 == 0:
            print(f"    Yahoo eventos: {i + 1}/{len(faltan)}")
            pd.to_pickle(cache, CACHE_YAHOO)
    pd.to_pickle(cache, CACHE_YAHOO)
    return cache


def resultados_en(yh, tickers, fecha):
    sor, rat = {}, {}
    for t in tickers:
        d = yh.get(t) or {}
        s = d.get("sorpresas")
        if s is not None:
            v = s[(s.index <= fecha) & (s.index > fecha - pd.Timedelta(days=100))]
            if len(v):
                sor[t] = float(np.clip(v.iloc[-1], -50, 50))
        r = d.get("ratings")
        if r is not None:
            v = r[(r.index <= fecha) & (r.index > fecha - pd.Timedelta(days=90))]
            if len(v):
                rat[t] = int((v["Action"] == "up").sum() - (v["Action"] == "down").sum())
    a = nota(pd.Series(sor, dtype=float)).reindex(tickers)
    b = nota(pd.Series(rat, dtype=float)).reindex(tickers)
    return pd.concat([a, b], axis=1).mean(axis=1)   # media de lo disponible


# ---------------------------------------------------------------------------
#  Motor de evaluacion
# ---------------------------------------------------------------------------

def fechas_mensuales(indice, ini, fin):
    s = pd.Series(indice, index=indice)
    s = s[(s >= pd.Timestamp(ini)) & (s <= pd.Timestamp(fin))]
    return list(s.groupby(s.dt.to_period("M")).max())


def notas_en(fecha, cierres, mascara, sec, ins, yh):
    hist = cierres.loc[:fecha]
    if len(hist) < 260:
        return None
    px = hist.iloc[-1]
    miembros = mascara.loc[fecha]
    elegibles = [t for t in cierres.columns
                 if miembros.get(t, False) and pd.notna(px[t])
                 and hist[t].iloc[-253:].notna().sum() > 240]
    if not elegibles:
        return None
    h = hist[elegibles]
    ret = h.iloc[-22] / h.iloc[-253] - 1
    vol = h.iloc[-253:].pct_change().std() * np.sqrt(252)
    mom = nota(ret / vol)
    bajo_sma = h.iloc[-1] < h.iloc[-200:].mean()
    mom[bajo_sma] = mom[bajo_sma].clip(upper=0) - 0.25
    mom = mom.clip(-1, 1)

    notas = pd.DataFrame(index=elegibles)
    notas["tendencia"] = mom
    f = fundamentales_en(sec, elegibles, fecha, px)
    if len(f):
        notas["calidad"] = (pd.concat([nota(f[c]) for c in ("gp_a", "deuda", "devengo")],
                                      axis=1).mean(axis=1)).reindex(elegibles)
        notas["valoracion"] = (pd.concat([nota(f[c]) for c in ("ey", "cfy")],
                                         axis=1).mean(axis=1)).reindex(elegibles)
    else:
        notas["calidad"] = np.nan
        notas["valoracion"] = np.nan
    notas["resultados"] = resultados_en(yh, elegibles, fecha)
    notas["directivos"] = directivos_en(ins, elegibles, fecha)
    return notas


def combinar(notas, pesos):
    w = pd.Series(pesos, dtype=float)
    n = notas[w.index].fillna(0.0)
    return (n * w).sum(axis=1) / w.sum()


def spearman(a, b):
    m = a.notna() & b.notna()
    if m.sum() < 30 or a[m].nunique() < 5:
        return np.nan
    return float(a[m].rank().corr(b[m].rank()))


def simular(fechas, cierres_ff, bench, score_por_fecha, regimen=True, n=N_CARTERA):
    """Curva diaria de una cartera top-N equiponderada, rebalanceo mensual."""
    valor, curva, pesos_prev, rotacion = 1.0, [], pd.Series(dtype=float), []
    sma = bench.rolling(200).mean()
    for i, d in enumerate(fechas[:-1]):
        sig = fechas[i + 1]
        sc = score_por_fecha.get(d)
        if sc is None or not len(sc):
            continue
        top = sc.sort_values(ascending=False).index[:n]
        expo = 1.0
        if regimen and bench.loc[d] < sma.loc[d]:
            expo = EXPOSICION_RIESGO
        pesos = pd.Series(expo / len(top), index=top)
        giro = pesos.subtract(pesos_prev, fill_value=0).abs().sum()
        rotacion.append(giro)
        valor *= (1 - COSTE * giro)
        tramo = cierres_ff.loc[d:sig, top]
        rel = tramo / tramo.iloc[0]
        dia = (rel * pesos).sum(axis=1) + (1 - expo)
        for f, v in (valor * dia).iloc[1:].items():
            curva.append((f, v))
        # los pesos derivan con los precios hasta el siguiente rebalanceo
        deriva = pesos * rel.iloc[-1]
        pesos_prev = deriva / deriva.sum() * expo if deriva.sum() > 0 else pesos
        valor = valor * dia.iloc[-1]
    if not curva:
        return None
    s = pd.Series(dict(curva)).sort_index()
    s = pd.concat([pd.Series({fechas[0]: 1.0}), s])
    return s, float(np.mean(rotacion)) if rotacion else 0.0


def metricas(curva):
    años = (curva.index[-1] - curva.index[0]).days / 365.25
    total = curva.iloc[-1] / curva.iloc[0] - 1
    cagr = (1 + total) ** (1 / años) - 1 if años > 0 else np.nan
    dd = float((curva / curva.cummax() - 1).min())
    r = curva.pct_change().dropna()
    sharpe = float(r.mean() / r.std() * np.sqrt(252)) if r.std() > 0 else np.nan
    return {"total": round(100 * total, 1), "cagr": round(100 * cagr, 1),
            "dd": round(100 * dd, 1), "sharpe": round(sharpe, 2)}


def evaluar_tramo(nombre, ini, fin, cierres, cierres_ff, bench, mascara, sec, ins, yh):
    print(f"\n=== Tramo {nombre}: {ini} a {fin} ===")
    fechas = fechas_mensuales(cierres.index, ini, fin)
    notas = {}
    for i, d in enumerate(fechas):
        n = notas_en(d, cierres, mascara, sec, ins, yh)
        if n is not None:
            notas[d] = n
        if (i + 1) % 12 == 0:
            print(f"    notas: {i + 1}/{len(fechas)} meses")

    fuentes = list(PESOS)
    # --- IC por fuente ------------------------------------------------------
    ic1, ic3, cob = {f: [] for f in fuentes}, {f: [] for f in fuentes}, {f: [] for f in fuentes}
    for i, d in enumerate(fechas[:-1]):
        if d not in notas:
            continue
        n = notas[d]
        p0 = cierres_ff.loc[d, n.index]
        r1 = cierres_ff.loc[fechas[i + 1], n.index] / p0 - 1
        r3 = (cierres_ff.loc[fechas[min(i + 3, len(fechas) - 1)], n.index] / p0 - 1
              if i + 3 < len(fechas) else None)
        for f in fuentes:
            s = n[f]
            if f == "directivos":
                s = s.where(s > 0)       # el IC solo tiene sentido donde hay compras
            cob[f].append(float(n[f].notna().mean() if f != "directivos"
                                else (n[f] > 0).mean()))
            ic1[f].append(spearman(s, r1))
            if r3 is not None:
                ic3[f].append(spearman(s, r3))

    def resumen(v):
        v = np.array([x for x in v if not np.isnan(x)])
        if len(v) < 3:
            return {"media": None, "t": None, "pos": None, "meses": int(len(v))}
        return {"media": round(float(v.mean()), 4),
                "t": round(float(v.mean() / (v.std(ddof=1) / np.sqrt(len(v)))), 2),
                "pos": round(float((v > 0).mean()) * 100, 0), "meses": int(len(v))}

    tabla_ic = {f: {"ic_1m": resumen(ic1[f]), "ic_3m": resumen(ic3[f]),
                    "cobertura": round(100 * float(np.mean(cob[f])), 1) if cob[f] else 0}
                for f in fuentes}

    print(f"\n  {'fuente':<12} {'cobert.':>8} {'IC 1m':>8} {'t':>6} {'%>0':>5}"
          f" {'IC 3m':>8} {'t':>6}")
    for f, v in tabla_ic.items():
        a, b = v["ic_1m"], v["ic_3m"]
        fmt = lambda x, d=4: "   -" if x is None else f"{x:.{d}f}"
        print(f"  {f:<12} {v['cobertura']:>7}% {fmt(a['media']):>8} {fmt(a['t'], 2):>6}"
              f" {fmt(a['pos'], 0):>5} {fmt(b['media']):>8} {fmt(b['t'], 2):>6}")

    # --- Carteras -----------------------------------------------------------
    variantes = {
        "combinado (pesos propuestos)": PESOS,
        "combinado sin filtro de regimen": PESOS,
        "solo tendencia": {"tendencia": 1},
        "tendencia + calidad": {"tendencia": 25, "calidad": 20},
        "pesos iguales": {f: 1 for f in fuentes},
    }
    for f in fuentes:
        if f not in ("tendencia", "directivos"):
            variantes[f"solo {f}"] = {f: 1}
    carteras = {}
    for nom, w in variantes.items():
        sc = {d: combinar(n, w) for d, n in notas.items()}
        res = simular(fechas, cierres_ff, bench, sc,
                      regimen="sin filtro" not in nom)
        if res is None:
            continue
        curva, giro = res
        m = metricas(curva)
        m["rotacion_mensual"] = round(100 * giro, 0)
        carteras[nom] = m
    b = bench.loc[fechas[0]:fechas[-1]]
    carteras["SPY (comprar y mantener)"] = metricas(b / b.iloc[0])
    # universo equiponderado: la media de todos los elegibles
    sc_ew = {d: pd.Series(1.0, index=n.index) for d, n in notas.items()}
    res = simular(fechas, cierres_ff, bench, sc_ew, regimen=False, n=10 ** 6)
    if res is not None:
        carteras["S&P 500 equiponderado"] = metricas(res[0])

    print(f"\n  {'cartera':<34} {'total':>7} {'anual':>7} {'caida':>7} {'sharpe':>7}")
    for nom, m in carteras.items():
        print(f"  {nom:<34} {m['total']:>6}% {m['cagr']:>6}% {m['dd']:>6}% {m['sharpe']:>7}")

    # Ultima foto: que compraria hoy el modelo combinado
    ultima = max(notas)
    top = combinar(notas[ultima], PESOS).sort_values(ascending=False).head(N_CARTERA)
    foto = notas[ultima].loc[top.index].round(2)
    foto["combinada"] = top.round(3)
    return {"desde": str(fechas[0].date()), "hasta": str(fechas[-1].date()),
            "meses": len(fechas) - 1, "ic": tabla_ic, "carteras": carteras,
            "top_ultima_fecha": {"fecha": str(ultima.date()),
                                 "valores": foto.reset_index(names="ticker")
                                 .to_dict(orient="records")}}


def main():
    print("Precios (universo historico del S&P 500)...")
    datos, bench_df, comp, _ = cargar_datos_historicos("2014-01-01")
    cierres = pd.DataFrame({t: d["Close"] for t, d in datos.items()}).sort_index()
    bench = bench_df["Close"].reindex(cierres.index).ffill()
    cierres = cierres.loc[bench.dropna().index]
    bench = bench.dropna()
    # Relleno de huecos cortos; un valor deslistado conserva su ultimo
    # precio (la operacion se cierra ahi en lugar de desaparecer)
    cierres_ff = cierres.ffill()
    mascara = mascara_pertenencia(comp, cierres.index, list(cierres.columns))

    ini_global = min(v[0] for v in TRAMOS.values())
    fin_global = max(v[1] for v in TRAMOS.values())
    m = mascara.loc[ini_global:fin_global]
    tickers = sorted(c for c in m.columns if m[c].any())
    print(f"  {len(tickers)} valores pasaron por el indice en el periodo")

    print("Fundamentales SEC...")
    sec = cargar_sec(tickers)
    print(f"  con datos: {sum(1 for t in tickers if sec.get(t))}/{len(tickers)}")
    print("Compras de directivos SEC...")
    ins = cargar_insiders(pd.Timestamp(ini_global) - pd.Timedelta(days=120), fin_global)
    print(f"  {len(ins)} compras registradas")
    print("Sorpresas y recomendaciones (Yahoo)...")
    yh = cargar_yahoo(tickers)
    con_s = sum(1 for t in tickers if (yh.get(t) or {}).get("sorpresas") is not None)
    con_r = sum(1 for t in tickers if (yh.get(t) or {}).get("ratings") is not None)
    print(f"  sorpresas: {con_s}, recomendaciones: {con_r} de {len(tickers)}")

    salida = {"generado": pd.Timestamp.now(tz="UTC").isoformat(),
              "pesos": PESOS, "n_cartera": N_CARTERA, "coste_por_lado": COSTE,
              "tramos": {}}
    for nombre, (ini, fin) in TRAMOS.items():
        salida["tramos"][nombre] = evaluar_tramo(nombre, ini, fin, cierres, cierres_ff,
                                                 bench, mascara, sec, ins, yh)
    os.makedirs(os.path.dirname(SALIDA), exist_ok=True)
    with open(SALIDA, "w") as f:
        json.dump(salida, f, indent=1, default=str)
    print(f"\nGuardado {SALIDA}")


if __name__ == "__main__":
    main()
