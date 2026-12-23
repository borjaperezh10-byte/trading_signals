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
CACHE_SEC = os.path.join(DIR, "cache_sec_fundamentales_v2.pkl")
CACHE_INSIDERS = os.path.join(DIR, "cache_sec_insiders_v2.parquet")
CACHE_YAHOO = os.path.join(DIR, "cache_yahoo_eventos_v3.pkl")

# La SEC exige identificarse en el User-Agent. Se puede fijar con el
# secreto SEC_USER_AGENT ("Nombre correo@dominio").
UA_SEC = os.environ.get("SEC_USER_AGENT") or "trading-signals-lab research@trading-signals.dev"

PESOS = {  # fuentes activas y pesos iniciales; los datos los ajustan despues
    "tendencia": 25, "calidad": 20, "resultados": 35, "valoracion": 20,
}
# Valoracion baja de 30 a 20: en los datos de Ken French (que SI incluyen
# empresas deslistadas) el factor valor rinde ~0% al anyo desde 2016, asi que
# parte de lo que vemos en nuestros datos es sesgo de supervivencia.
# Fuentes en sombra: se calculan y se mide su IC, pero no deciden.
# Pasaron a sombra porque su IC fue <= 0 en el tramo de disenyo (2016-2022):
#   directivos (compras de consejeros y altos cargos), estabilidad (baja
#   volatilidad) y sorpresa_sec (BPA frente al mismo trimestre, SEC).
SOMBRA = ["directivos", "estabilidad", "sorpresa_sec",
          "reaccion_resultados", "maximo_52s", "precio_objetivo", "casas_buenas", "cortos", "rentabilidad_bruta", "inversores_13f", "pead_volumen", "solo_sorpresa_yahoo", "solo_recomendaciones_yahoo"]
TODAS = list(PESOS) + SOMBRA
TRAMOS = {
    "24m": ("2024-11-29", "2026-11-30"),
    "largo": ("2015-12-31", "2026-11-30"),
}
N_CARTERA = 10
AUDITORIA = {"valoracion_descartada": 0, "valoracion_total": 0}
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


def _eps_trimestral(facts):
    """BPA diluido trimestral (duracion ~3 meses) con su fecha de presentacion."""
    gaap = facts.get("facts", {}).get("us-gaap", {})
    for n in ("EarningsPerShareDiluted", "EarningsPerShareBasic"):
        u = gaap.get(n, {}).get("units", {}).get("USD/shares")
        if not u:
            continue
        df = pd.DataFrame(u)
        if "start" not in df:
            continue
        for c in ("start", "end", "filed"):
            df[c] = pd.to_datetime(df[c], errors="coerce")
        dur = (df["end"] - df["start"]).dt.days
        df = df[(dur > 80) & (dur < 100)].dropna(subset=["end", "filed", "val"])
        if len(df):
            return df[["end", "filed", "val"]].sort_values(["filed", "end"])
    return None


def sue_en(sec, tickers, fecha):
    """Sorpresa estandarizada: BPA del ultimo trimestre frente al mismo
    trimestre del anyo anterior, dividido por la volatilidad historica de
    esa diferencia. Solo con lo presentado a la SEC antes de 'fecha'."""
    out = {}
    for t in tickers:
        d = sec.get(t)
        e = d.get("eps") if d else None
        if e is None:
            continue
        v = e[e["filed"] <= fecha]
        if not len(v):
            continue
        v = v.sort_values("filed").drop_duplicates("end", keep="first")  # dato original
        v = v.set_index("end")["val"].sort_index()
        if (fecha - v.index[-1]).days > 150 or len(v) < 9:
            continue
        cambios = []
        fechas = list(v.index)
        for i in range(len(fechas) - 1, -1, -1):
            obj = fechas[i] - pd.Timedelta(days=365)
            prev = [f for f in fechas if abs((f - obj).days) <= 20]
            if prev:
                cambios.append(v[fechas[i]] - v[prev[0]])
            if len(cambios) == 9:
                break
        if len(cambios) < 5:
            continue
        sd = np.std(cambios[1:], ddof=1)
        if sd > 0:
            out[t] = float(np.clip(cambios[0] / sd, -10, 10))
    return nota(pd.Series(out, dtype=float)).reindex(tickers)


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
                    d["eps"] = _eps_trimestral(f)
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
        ey = ni / cap if cap and cap > 0 else np.nan
        cfy = cfo / cap if cap and cap > 0 else np.nan
        # Auditoria: una empresa del S&P 500 con menos de 2.000 M$ de
        # capitalizacion, o rentabilidades de beneficio/caja absurdas, casi
        # siempre es un dato de acciones erroneo (unidades, clase de accion,
        # ticker reutilizado). Se descarta en vez de premiarlo como "barato".
        sospechoso = (not cap or np.isnan(cap) or cap < 2e9
                      or (not np.isnan(ey) and abs(ey) > 0.4)
                      or (not np.isnan(cfy) and abs(cfy) > 0.6))
        if sospechoso:
            AUDITORIA["valoracion_descartada"] += 1
            ey = cfy = np.nan
        AUDITORIA["valoracion_total"] += 1
        filas[t] = {
            "gp_a": gp / a if not np.isnan(gp) else ni / a,
            "deuda": -pas / a,
            "devengo": -(ni - cfo) / a,
            "ey": ey, "cfy": cfy, "cap": cap,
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
        # desde 2026q2 la SEC publica en otra carpeta; se prueban las dos
        for carpeta in ("structureddata", "datastandardsinnovation"):
            r = get(f"https://www.sec.gov/files/{carpeta}/data/"
                    f"insider-transactions-data-sets/{q}_form345.zip")
            if r is not None:
                break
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
                           ["ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNER_RELATIONSHIP"])
            # Solo consejeros y directivos: los accionistas del 10% compran
            # por motivos distintos y diluyen la senyal
            rel = ow["RPTOWNER_RELATIONSHIP"].fillna("")
            ow = ow[rel.str.contains("Director|Officer", case=False)]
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

def cargar_yahoo(tickers, max_dias=None):
    """max_dias: vuelve a bajar los valores cuya copia tenga mas de esos dias
    (cada uno lleva su fecha en "bajado"). La fecha del fichero no sirve para
    saberlo, porque se reescribe en cada ejecucion. Si la nueva descarga viene
    vacia, se conserva lo que habia."""
    import yfinance as yf
    cache = pd.read_pickle(CACHE_YAHOO) if os.path.exists(CACHE_YAHOO) else {}
    ahora = pd.Timestamp.now(tz="UTC").tz_localize(None)

    def viejo(t):
        if max_dias is None:
            return False
        b = (cache[t] or {}).get("bajado")
        return b is None or (ahora - b).total_seconds() / 86400 > max_dias

    faltan = [t for t in tickers if t not in cache or viejo(t)]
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
                    cols = [c for c in ("Firm", "ToGrade", "FromGrade", "Action",
                                        "currentPriceTarget", "priorPriceTarget")
                            if c in u.columns]
                    d["ratings"] = u[cols]
            except Exception:
                pass
        except Exception:
            pass
        previo = cache.get(t) or {}
        for k in ("sorpresas", "ratings"):
            if d[k] is None:
                d[k] = previo.get(k)
        d["bajado"] = ahora
        cache[t] = d
        time.sleep(0.4)
        if (i + 1) % 100 == 0:
            print(f"    Yahoo eventos: {i + 1}/{len(faltan)}")
            pd.to_pickle(cache, CACHE_YAHOO)
    pd.to_pickle(cache, CACHE_YAHOO)
    return cache


def reaccion_en(yh, h, tickers, fecha):
    """Reaccion del precio a los ultimos resultados: rentabilidad del dia
    anterior al dia siguiente a la publicacion, menos la media del universo
    en esa misma ventana. Solo publicaciones de los ultimos 100 dias."""
    idx = h.index
    media = h.pct_change().mean(axis=1)
    out = {}
    for t in tickers:
        s = (yh.get(t) or {}).get("sorpresas")
        if s is None:
            continue
        f = [x for x in s.index if fecha - pd.Timedelta(days=100) < x <= fecha - pd.Timedelta(days=2)]
        if not f:
            continue
        pos = idx.searchsorted(max(f).normalize())
        if pos < 1 or pos + 1 >= len(idx) or idx[pos + 1] > fecha:
            continue
        p = h[t]
        r = p.iloc[pos + 1] / p.iloc[pos - 1] - 1
        rm = (1 + media.iloc[pos:pos + 2]).prod() - 1
        if pd.notna(r):
            out[t] = float(r - rm)
    return nota(pd.Series(out, dtype=float)).reindex(tickers)


VOLUMENES = None   # DataFrame de volumen diario; lo rellena quien carga los datos


def pead_en(yh, h, tickers, fecha, rvol_min=3.0, dias=60):
    """Deriva tras resultados (PEAD) solo con volumen anormal: reaccion del
    precio a los ultimos resultados (frente a la media) cuando el volumen del
    dia del anuncio o el siguiente fue >= 3 veces su media de 50 sesiones.
    Sin volumen anormal la nota es 0 (neutra); sin resultados recientes, vacia."""
    if VOLUMENES is None:
        return pd.Series(np.nan, index=tickers)
    idx = h.index
    media = h.pct_change().mean(axis=1)
    out = {}
    for t in tickers:
        s = (yh.get(t) or {}).get("sorpresas")
        if s is None or t not in VOLUMENES.columns:
            continue
        f = [x for x in s.index if fecha - pd.Timedelta(days=dias) < x <= fecha - pd.Timedelta(days=2)]
        if not f:
            continue
        pos = idx.searchsorted(max(f).normalize())
        if pos < 52 or pos + 1 >= len(idx) or idx[pos + 1] > fecha:
            continue
        v = VOLUMENES[t].reindex(idx)
        base = v.iloc[pos - 51:pos - 1].mean()
        rvol = max(v.iloc[pos], v.iloc[pos + 1]) / base if base and base > 0 else np.nan
        if pd.isna(rvol):
            continue
        p = h[t]
        r = p.iloc[pos + 1] / p.iloc[pos - 1] - 1 - ((1 + media.iloc[pos:pos + 2]).prod() - 1)
        out[t] = float(r) if rvol >= rvol_min and pd.notna(r) else 0.0
    sc = pd.Series(out, dtype=float)
    return (sc.rank(pct=True) * 2 - 1).where(sc != 0, 0.0).reindex(tickers) if len(sc) else pd.Series(np.nan, index=tickers)


def objetivo_en(yh, tickers, fecha):
    """Cambio medio del precio objetivo de los analistas en 90 dias."""
    out = {}
    for t in tickers:
        r = (yh.get(t) or {}).get("ratings")
        if r is None or "currentPriceTarget" not in r:
            continue
        v = r[(r.index <= fecha) & (r.index > fecha - pd.Timedelta(days=90))]
        v = v[(v["priorPriceTarget"] > 0) & (v["currentPriceTarget"] > 0)]
        if len(v):
            out[t] = float((v["currentPriceTarget"] / v["priorPriceTarget"] - 1).clip(-0.5, 0.5).mean())
    return nota(pd.Series(out, dtype=float)).reindex(tickers)


CACHE_CORTOS = os.path.join(DIR, "cache_finra_cortos.parquet")
_CORTOS = {}


def cargar_cortos(tickers):
    """Short interest quincenal de FINRA (API publica, sin clave).
    Devuelve filas: fecha de liquidacion, ticker, dias para cubrir y % del
    volumen. Si la API no responde, devuelve vacio (la fuente queda sin nota)."""
    import requests
    if "df" in _CORTOS:
        return _CORTOS["df"]
    previo = pd.read_parquet(CACHE_CORTOS) if os.path.exists(CACHE_CORTOS) else pd.DataFrame()
    if len(previo) and "_descargado" in previo:
        # se vuelve a pedir lo descargado hace mas de 10 dias (datos nuevos cada quincena)
        viejo = previo.groupby("ticker")["_descargado"].max() < pd.Timestamp.today() - pd.Timedelta(days=10)
        previo = previo[~previo["ticker"].isin(viejo[viejo].index)]
    hechos = set(previo["ticker"].unique()) if len(previo) else set()
    hoy = pd.Timestamp.today().normalize()
    url = "https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest"
    nuevos, fallos = [], 0
    for i, t in enumerate(sorted(set(tickers) - hechos)):
        try:
            r = requests.post(url, timeout=30, headers={"Accept": "application/json"}, json={
                "limit": 5000,
                "fields": ["settlementDate", "symbolCode", "currentShortPositionQuantity",
                           "averageDailyVolumeQuantity", "daysToCoverQuantity"],
                "compareFilters": [{"compareType": "equal", "fieldName": "symbolCode",
                                    "fieldValue": t.replace("-", ".")}]})
        except Exception:
            fallos += 1
            continue
        if r.status_code != 200:
            fallos += 1
            if fallos == 1:
                print(f"    FINRA {t}: {r.status_code} {r.text[:150]}")
            if fallos > 20 and not nuevos:
                break
            continue
        filas = r.json() if r.text.strip() else []
        for f in filas:
            nuevos.append({"fecha": f.get("settlementDate"), "ticker": t,
                           "dias_cubrir": f.get("daysToCoverQuantity"),
                           "cortos": f.get("currentShortPositionQuantity"), "_descargado": hoy})
        if not filas:
            nuevos.append({"fecha": None, "ticker": t, "dias_cubrir": None, "cortos": None,
                           "_descargado": hoy})
        time.sleep(0.2)
        if (i + 1) % 100 == 0:
            print(f"    FINRA: {i + 1} valores")
    df = pd.concat([previo, pd.DataFrame(nuevos)], ignore_index=True) if nuevos else previo
    if len(df):
        df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
        df["dias_cubrir"] = pd.to_numeric(df["dias_cubrir"], errors="coerce")
        df.to_parquet(CACHE_CORTOS)
        v = df.dropna(subset=["fecha"])
        print(f"    FINRA cortos: {v['ticker'].nunique()} valores, desde "
              f"{v['fecha'].min().date() if len(v) else '-'}; fallos {fallos}")
    _CORTOS["df"] = df
    return df


def cortos_en(df, tickers, fecha, retraso=12):
    """Dias para cubrir del ultimo dato publicado (se publica ~8 sesiones
    despues de la liquidacion; se usan 12 dias naturales). Mas cortos = peor."""
    if df is None or not len(df):
        return pd.Series(np.nan, index=tickers)
    v = df[(df["fecha"] <= fecha - pd.Timedelta(days=retraso))
           & (df["fecha"] > fecha - pd.Timedelta(days=45))].dropna(subset=["dias_cubrir"])
    if v.empty:
        return pd.Series(np.nan, index=tickers)
    ult = v.sort_values("fecha").groupby("ticker")["dias_cubrir"].last()
    return nota(-ult.clip(upper=30)).reindex(tickers)


CACHE_13F = os.path.join(DIR, "cache_13f.pkl")
GESTORES_13F = {   # CIK en EDGAR -> nombre esperado (se comprueba al descargar)
    "1067983": "Berkshire Hathaway (Buffett)",
    "1061768": "Baupost (Klarman)",
    "1079114": "Greenlight (Einhorn)",
    "1656456": "Appaloosa (Tepper)",
}
_13F = {}


def _sec_json(url):
    import requests
    r = requests.get(url, headers={"User-Agent": UA_SEC}, timeout=60)
    time.sleep(0.15)
    r.raise_for_status()
    return r.json()


def _cusip_a_ticker(cusips, previo):
    """CUSIP -> ticker con OpenFIGI (gratis, sin clave, 25 peticiones/min)."""
    import requests
    faltan = [c for c in cusips if c not in previo]
    for i in range(0, len(faltan), 10):
        lote = faltan[i:i + 10]
        try:
            r = requests.post("https://api.openfigi.com/v3/mapping", timeout=60,
                              json=[{"idType": "ID_CUSIP", "idValue": c, "exchCode": "US"} for c in lote])
            res = r.json() if r.status_code == 200 else []
        except Exception:
            res = []
        for c, x in zip(lote, res):
            datos = (x or {}).get("data") or []
            previo[c] = datos[0].get("ticker", "").replace("/", "-").replace(".", "-") if datos else None
        time.sleep(2.6)
    return previo


def cargar_13f(desde="2013-01-01"):
    """Las 10 mayores posiciones de cada gestor en cada 13F-HR, con su fecha
    de PRESENTACION (ya incluye los ~45 dias de retraso). Sin opciones."""
    import xml.etree.ElementTree as ET
    if "df" in _13F:
        return _13F["df"]
    cache = pd.read_pickle(CACHE_13F) if os.path.exists(CACHE_13F) else {"filas": [], "hechos": set(), "cusip": {}}
    filas, hechos = cache["filas"], cache["hechos"]
    for cik, nombre in GESTORES_13F.items():
        try:
            sub = _sec_json(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")
        except Exception as e:
            print(f"    13F {nombre}: sin datos ({type(e).__name__})")
            continue
        print(f"    13F {nombre}: EDGAR dice '{sub.get('name')}'")
        bloques = [sub["filings"]["recent"]]
        for f in sub["filings"].get("files", []):
            try:
                bloques.append(_sec_json("https://data.sec.gov/submissions/" + f["name"]))
            except Exception:
                pass
        for b in bloques:
            for forma, acc, fecha in zip(b["form"], b["accessionNumber"], b["filingDate"]):
                if forma != "13F-HR" or fecha < desde or acc in hechos:
                    continue
                base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}"
                try:
                    idx = _sec_json(base + "/index.json")
                    xmls = [x["name"] for x in idx["directory"]["item"]
                            if x["name"].lower().endswith(".xml") and "primary_doc" not in x["name"].lower()]
                    if not xmls:
                        continue
                    import requests
                    r = requests.get(f"{base}/{xmls[0]}", headers={"User-Agent": UA_SEC}, timeout=60)
                    time.sleep(0.15)
                    raiz = ET.fromstring(r.content)
                except Exception:
                    continue
                pos = {}
                for it in raiz.iter():
                    if not it.tag.endswith("infoTable"):
                        continue
                    campos = {c.tag.split("}")[-1]: c for c in it.iter()}
                    if "putCall" in campos and (campos["putCall"].text or "").strip():
                        continue
                    cusip = (campos.get("cusip").text or "").strip().upper() if "cusip" in campos else None
                    try:
                        valor = float(campos["value"].text)
                    except (KeyError, TypeError, ValueError):
                        continue
                    if cusip:
                        pos[cusip] = pos.get(cusip, 0) + valor
                if pos:
                    total = sum(pos.values())
                    for c, v in sorted(pos.items(), key=lambda x: -x[1])[:10]:
                        filas.append({"gestor": nombre, "fecha": pd.Timestamp(fecha), "cusip": c, "peso": v / total})
                hechos.add(acc)
    cache["cusip"] = _cusip_a_ticker(sorted({f["cusip"] for f in filas}), cache.get("cusip", {}))
    cache.update(filas=filas, hechos=hechos)
    pd.to_pickle(cache, CACHE_13F)
    df = pd.DataFrame(filas)
    if len(df):
        df["ticker"] = df["cusip"].map(cache["cusip"])
        print(f"    13F: {df['gestor'].nunique()} gestores, {df['fecha'].nunique()} informes, "
              f"{df['ticker'].notna().mean():.0%} de posiciones con ticker, desde {df['fecha'].min().date()}")
    _13F["df"] = df
    return df


def inversores_en(df, tickers, fecha):
    """Suma del peso que tiene cada valor en el ultimo 13F conocido de cada
    gestor (top 10). Valores fuera de esas carteras = 0."""
    if df is None or not len(df):
        return pd.Series(np.nan, index=tickers)
    v = df[(df["fecha"] <= fecha) & (df["fecha"] > fecha - pd.Timedelta(days=200))].dropna(subset=["ticker"])
    if v.empty:
        return pd.Series(np.nan, index=tickers)
    ult = v[v["fecha"] == v.groupby("gestor")["fecha"].transform("max")]
    sc = ult.groupby("ticker")["peso"].sum().reindex(tickers).fillna(0.0)
    return nota(sc).reindex(tickers)


_EVENTOS_CASAS = {}


def eventos_casas(yh, cierres, horizonte=63):
    """Todas las subidas/bajadas de recomendacion con su casa de analisis y la
    rentabilidad extra (frente a la media del universo) de las 63 sesiones
    siguientes, con signo segun la direccion. Se calcula una vez por ejecucion."""
    clave = (id(cierres), horizonte)
    if clave in _EVENTOS_CASAS:
        return _EVENTOS_CASAS[clave]
    idx = cierres.index
    mercado = (1 + cierres.pct_change().mean(axis=1).fillna(0)).cumprod()
    filas = []
    for t, d in yh.items():
        r = (d or {}).get("ratings")
        if r is None or "Firm" not in r or t not in cierres.columns:
            continue
        v = r[r["Action"].isin(["up", "down"])]
        if v.empty:
            continue
        serie = cierres[t]
        for f, fila in v.iterrows():
            pos = idx.searchsorted(f.normalize())
            sentido = 1 if fila["Action"] == "up" else -1
            if pos + horizonte >= len(idx):
                # reciente: aun sin resultado, pero es la senal de hoy
                filas.append((f, pd.NaT, fila["Firm"], t, sentido, np.nan))
                continue
            p0, p1 = serie.iloc[pos], serie.iloc[pos + horizonte]
            if not (p0 > 0 and p1 > 0):
                continue
            extra = (p1 / p0 - 1) - (mercado.iloc[pos + horizonte] / mercado.iloc[pos] - 1)
            filas.append((f, idx[pos + horizonte], fila["Firm"], t, sentido, sentido * extra))
    ev = pd.DataFrame(filas, columns=["fecha", "fin", "casa", "ticker", "sentido", "acierto"])
    _EVENTOS_CASAS[clave] = ev
    print(f"    Casas de analisis: {len(ev)} cambios con resultado, {ev['casa'].nunique() if len(ev) else 0} casas")
    return ev


def casas_en(ev, tickers, fecha, ventana_años=3, minimo=20, reciente=30):
    """Solo cambios recientes (30 dias) de casas cuyo historial (3 anos,
    resultados ya conocidos en `fecha`) es positivo con t > 1."""
    if ev is None or ev.empty:
        return pd.Series(np.nan, index=tickers)
    pasado = ev[(ev["fin"] <= fecha) & (ev["fecha"] > fecha - pd.DateOffset(years=ventana_años))]
    g = pasado.groupby("casa")["acierto"].agg(["mean", "std", "count"])
    g = g[g["count"] >= minimo]
    t = g["mean"] / (g["std"] / np.sqrt(g["count"]))
    buenas = g.loc[t > 1, "mean"]
    rec = ev[(ev["fecha"] <= fecha) & (ev["fecha"] > fecha - pd.Timedelta(days=reciente))
             & ev["casa"].isin(buenas.index)]
    if rec.empty:
        return pd.Series(np.nan, index=tickers)
    sc = (rec["sentido"] * rec["casa"].map(buenas)).groupby(rec["ticker"]).sum()
    return nota(sc).reindex(tickers)


def resultados_partes(yh, tickers, fecha):
    """Las dos mitades de 'resultados' por separado, para auditarlas."""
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
    return (nota(pd.Series(sor, dtype=float)).reindex(tickers),
            nota(pd.Series(rat, dtype=float)).reindex(tickers))


def densidad_yahoo(yh):
    """Filas por ano de cambios de recomendacion y de sorpresas en Yahoo: si
    los anos antiguos tienen muchas menos filas, la senal esta sesgada."""
    rat, sor = {}, {}
    for d in yh.values():
        d = d or {}
        if d.get("ratings") is not None:
            for y, n in d["ratings"].index.year.value_counts().items():
                rat[int(y)] = rat.get(int(y), 0) + int(n)
        if d.get("sorpresas") is not None:
            for y, n in d["sorpresas"].index.year.value_counts().items():
                sor[int(y)] = sor.get(int(y), 0) + int(n)
    return {"recomendaciones": dict(sorted(rat.items())), "sorpresas": dict(sorted(sor.items()))}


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

TRAMOS = {
    "24m": ("2024-11-29", "2026-11-30"),
    "disenyo": ("2015-12-31", "2022-12-30"),
    "validacion": ("2022-12-30", "2026-11-30"),
    "largo": ("2015-12-31", "2026-11-30"),
}
VENTANA_IC = 36      # meses de historia para recalibrar
MIN_IC = 12          # meses minimos antes de abandonar los pesos iniciales
MEZCLA = 0.5         # mitad pesos iniciales, mitad lo que dicen los datos


def fechas_mensuales(indice, ini, fin):
    s = pd.Series(indice, index=indice)
    s = s[(s >= pd.Timestamp(ini)) & (s <= pd.Timestamp(fin))]
    return list(s.groupby(s.dt.to_period("M")).max())


def notas_en(fecha, cierres, mascara, sec, ins, yh):
    hist = cierres.loc[:fecha]
    if len(hist) < 260:
        return None, None
    px = hist.iloc[-1]
    miembros = mascara.loc[fecha]
    socios = [t for t in cierres.columns if miembros.get(t, False)]
    elegibles = [t for t in socios if pd.notna(px[t])
                 and hist[t].iloc[-253:].notna().sum() > 240]
    # cobertura: miembros reales del indice frente a los que podemos ver
    n_miembros = int(mascara.loc[fecha].sum())
    cob = len([t for t in socios if pd.notna(px[t])]) / max(n_miembros, 1)
    if not elegibles:
        return None, cob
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
        notas["rentabilidad_bruta"] = nota(f["gp_a"]).reindex(elegibles)
        notas["_ey"] = f["ey"].reindex(elegibles)
        notas["_cap"] = f["cap"].reindex(elegibles)
    else:
        notas["calidad"] = np.nan
        notas["valoracion"] = np.nan
        notas["_ey"] = np.nan
        notas["_cap"] = np.nan
        notas["rentabilidad_bruta"] = np.nan
    notas["resultados"] = resultados_en(yh, elegibles, fecha)
    notas["directivos"] = directivos_en(ins, elegibles, fecha)
    notas["estabilidad"] = nota(-vol).reindex(elegibles)
    notas["sorpresa_sec"] = sue_en(sec, elegibles, fecha)
    notas["reaccion_resultados"] = reaccion_en(yh, h, elegibles, fecha)
    notas["maximo_52s"] = nota(h.iloc[-1] / h.iloc[-252:].max()).reindex(elegibles)
    notas["precio_objetivo"] = objetivo_en(yh, elegibles, fecha)
    notas["casas_buenas"] = casas_en(eventos_casas(yh, cierres), elegibles, fecha)
    notas["cortos"] = cortos_en(cargar_cortos(list(cierres.columns)), elegibles, fecha)
    notas["inversores_13f"] = inversores_en(cargar_13f(), elegibles, fecha)
    notas["pead_volumen"] = pead_en(yh, h, elegibles, fecha)
    _sor, _rat = resultados_partes(yh, elegibles, fecha)
    notas["solo_sorpresa_yahoo"] = _sor
    notas["solo_recomendaciones_yahoo"] = _rat
    return notas, cob


def combinar(notas, pesos):
    w = pd.Series(pesos, dtype=float)
    w = w[w > 0]
    if not len(w):
        return pd.Series(0.0, index=notas.index)
    n = notas[w.index].fillna(0.0)
    return (n * w).sum(axis=1) / w.sum()


def spearman(a, b):
    m = a.notna() & b.notna()
    if m.sum() < 30 or a[m].nunique() < 5:
        return np.nan
    return float(a[m].rank().corr(b[m].rank()))


def serie_ic(fechas, notas, cierres_ff):
    """IC a 1 mes de cada fuente en cada fecha (se conoce un mes despues)."""
    filas = {}
    for i, d in enumerate(fechas[:-1]):
        if d not in notas:
            continue
        n = notas[d]
        r1 = cierres_ff.loc[fechas[i + 1], n.index] / cierres_ff.loc[d, n.index] - 1
        fila = {}
        for f in TODAS:
            s = n[f].where(n[f] > 0) if f == "directivos" else n[f]
            fila[f] = spearman(s, r1)
        filas[d] = fila
    return pd.DataFrame(filas).T


def pesos_adaptativos(fechas, ic):
    """Para cada fecha, pesos calculados SOLO con IC ya conocidos.
    Peso de datos ~ IC medio / volatilidad del IC (si es positivo), mezclado
    al 50% con los pesos iniciales y con cambio maximo de 5 puntos al mes
    respecto al anterior para no perseguir el ruido."""
    prior = pd.Series(PESOS, dtype=float)
    prior = prior / prior.sum()
    actual = prior.copy()
    salida = {}
    ic = ic[list(PESOS)]
    for i, d in enumerate(fechas):
        conocidos = ic[ic.index < d].iloc[:-1] if len(ic[ic.index < d]) else ic.iloc[:0]
        conocidos = conocidos.tail(VENTANA_IC)
        if len(conocidos) >= MIN_IC:
            icir = (conocidos.mean() / conocidos.std()).clip(lower=0).fillna(0)
            datos = icir / icir.sum() if icir.sum() > 0 else prior * 0
            objetivo = MEZCLA * prior + (1 - MEZCLA) * datos
            objetivo = objetivo / objetivo.sum()
            actual = actual + (objetivo - actual).clip(-0.05, 0.05)
            actual = actual / actual.sum()
        salida[d] = actual.copy()
    return salida


def exposicion(regla, d, bench, sma):
    if regla == "ninguno":
        return 1.0
    abajo = bench.loc[d] < sma.loc[d]
    if regla == "sma200":
        return EXPOSICION_RIESGO if abajo else 1.0
    if regla == "doble":
        # solo se reduce si el SPY esta bajo su media Y ademas pierde en 12 meses
        h = bench.loc[:d]
        r12 = h.iloc[-1] / h.iloc[-253] - 1 if len(h) > 253 else 0
        return EXPOSICION_RIESGO if (abajo and r12 < 0) else 1.0
    raise ValueError(regla)


def simular(fechas, cierres_ff, bench, score_por_fecha, regla="sma200", n=N_CARTERA,
            registro=None):
    """Curva diaria de una cartera top-N equiponderada, rebalanceo mensual."""
    valor, curva, pesos_prev, rotacion = 1.0, [], pd.Series(dtype=float), []
    sma = bench.rolling(200).mean()
    for i, d in enumerate(fechas[:-1]):
        sig = fechas[i + 1]
        sc = score_por_fecha.get(d)
        if sc is None or not len(sc):
            continue
        top = sc.sort_values(ascending=False).index[:n]
        expo = exposicion(regla, d, bench, sma)
        if registro is not None:
            registro[str(d.date())] = list(top)
        pesos = pd.Series(expo / len(top), index=top)
        giro = pesos.subtract(pesos_prev, fill_value=0).abs().sum()
        rotacion.append(giro)
        valor *= (1 - COSTE * giro)
        tramo = cierres_ff.loc[d:sig, top]
        rel = tramo / tramo.iloc[0]
        dia = (rel * pesos).sum(axis=1) + (1 - expo)
        for f, v in (valor * dia).iloc[1:].items():
            curva.append((f, v))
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


def resumen_ic(v):
    v = np.array([x for x in v if not np.isnan(x)])
    if len(v) < 3:
        return {"media": None, "t": None, "pos": None, "meses": int(len(v))}
    return {"media": round(float(v.mean()), 4),
            "t": round(float(v.mean() / (v.std(ddof=1) / np.sqrt(len(v)))), 2),
            "pos": round(float((v > 0).mean()) * 100, 0), "meses": int(len(v))}


def evaluar_tramo(nombre, ini, fin, todas, notas, cob, ic, adapt, cierres_ff, bench):
    fechas = [d for d in todas if pd.Timestamp(ini) <= d <= pd.Timestamp(fin)]
    print(f"\n=== Tramo {nombre}: {fechas[0].date()} a {fechas[-1].date()} ===")
    c = [cob[d] for d in fechas if d in cob]
    print(f"  Cobertura media del indice con precio: {100 * np.mean(c):.1f}% "
          f"(minima {100 * np.min(c):.1f}%)")

    sub = ic[(ic.index >= fechas[0]) & (ic.index < fechas[-1])]
    tabla_ic = {f: resumen_ic(sub[f].values) for f in TODAS}
    print(f"\n  {'fuente':<12} {'IC 1m':>8} {'t':>6} {'%>0':>5}")
    for f, a in tabla_ic.items():
        fmt = lambda x, d=4: "   -" if x is None else f"{x:.{d}f}"
        print(f"  {f:<12} {fmt(a['media']):>8} {fmt(a['t'], 2):>6} {fmt(a['pos'], 0):>5}")

    fuentes = list(PESOS)
    variantes = [
        ("adaptativo | regimen doble", "adapt", "doble"),
        ("adaptativo | sin regimen", "adapt", "ninguno"),
        ("adaptativo | regimen sma200", "adapt", "sma200"),
        ("pesos iniciales | regimen doble", PESOS, "doble"),
        ("pesos iniciales | sin regimen", PESOS, "ninguno"),
        ("pesos iniciales | sma200 (v1)", PESOS, "sma200"),
        ("pesos iguales | sin regimen", {f: 1 for f in fuentes}, "ninguno"),
        ("solo tendencia | sin regimen", {"tendencia": 1}, "ninguno"),
        ("solo valoracion | sin regimen", {"valoracion": 1}, "ninguno"),
        ("solo resultados | sin regimen", {"resultados": 1}, "ninguno"),
        ("solo calidad | sin regimen", {"calidad": 1}, "ninguno"),
    ]
    carteras, registros = {}, {}
    for nom, w, regla in variantes:
        if w == "adapt":
            sc = {d: combinar(notas[d], adapt[d].to_dict()) for d in fechas if d in notas}
        else:
            sc = {d: combinar(notas[d], w) for d in fechas if d in notas}
        reg = {} if nom.startswith(("adaptativo | regimen doble", "solo valoracion")) else None
        res = simular(fechas, cierres_ff, bench, sc, regla=regla, registro=reg)
        if res is None:
            continue
        m = metricas(res[0])
        m["rotacion_mensual"] = round(100 * res[1], 0)
        carteras[nom] = m
        if reg is not None:
            registros[nom] = reg
    b = bench.loc[fechas[0]:fechas[-1]]
    carteras["SPY (comprar y mantener)"] = metricas(b / b.iloc[0])
    sc_ew = {d: pd.Series(1.0, index=notas[d].index) for d in fechas if d in notas}
    res = simular(fechas, cierres_ff, bench, sc_ew, regla="ninguno", n=10 ** 6)
    if res is not None:
        carteras["S&P 500 equiponderado"] = metricas(res[0])

    print(f"\n  {'cartera':<36} {'total':>7} {'anual':>7} {'caida':>7} {'sharpe':>7}")
    for nom, m in carteras.items():
        print(f"  {nom:<36} {m['total']:>6}% {m['cagr']:>6}% {m['dd']:>6}% {m['sharpe']:>7}")

    pesos_fin = adapt[fechas[-1]].round(3).to_dict()
    print(f"\n  Pesos adaptativos al final del tramo: "
          + ", ".join(f"{k} {100 * v:.0f}%" for k, v in pesos_fin.items()))
    return {"desde": str(fechas[0].date()), "hasta": str(fechas[-1].date()),
            "meses": len(fechas) - 1, "cobertura_media": round(100 * float(np.mean(c)), 1),
            "ic": tabla_ic, "carteras": carteras, "pesos_adaptativos_fin": pesos_fin,
            "carteras_mes_a_mes": registros}


def auditoria_valor(notas, fechas, cierres_ff):
    """Que compraba 'solo valoracion' y cuanto aportaron sus mejores apuestas.
    Si el resultado depende de unos pocos valores, no es fiable."""
    aport = {}
    for i, d in enumerate(fechas[:-1]):
        if d not in notas:
            continue
        top = notas[d]["valoracion"].sort_values(ascending=False).index[:N_CARTERA]
        r = cierres_ff.loc[fechas[i + 1], top] / cierres_ff.loc[d, top] - 1
        for t, v in r.items():
            aport[t] = aport.get(t, 0) + np.log1p(v) / N_CARTERA
    s = pd.Series(aport).sort_values(ascending=False)
    total = s.sum()
    sin_top5 = s.iloc[5:].sum()
    print("\n=== Auditoria de la valoracion (2016-2026) ===")
    print(f"  Datos de valoracion descartados por sospechosos: "
          f"{AUDITORIA['valoracion_descartada']} de {AUDITORIA['valoracion_total']}")
    print(f"  Rentabilidad log acumulada: {total:.2f}; sin los 5 mejores valores: {sin_top5:.2f}")
    print("  Mayores contribuyentes: " + ", ".join(f"{t} {v:+.2f}" for t, v in s.head(8).items()))
    print("  Peores: " + ", ".join(f"{t} {v:+.2f}" for t, v in s.tail(5).items()))
    return {"descartados": AUDITORIA["valoracion_descartada"],
            "evaluados": AUDITORIA["valoracion_total"],
            "log_total": round(float(total), 3), "log_sin_top5": round(float(sin_top5), 3),
            "mejores": s.head(10).round(3).to_dict(), "peores": s.tail(10).round(3).to_dict()}


def main():
    print("Precios (universo historico del S&P 500)...")
    datos, bench_df, comp, _ = cargar_datos_historicos("2014-01-01")
    cierres = pd.DataFrame({t: d["Close"] for t, d in datos.items()}).sort_index()
    bench = bench_df["Close"].reindex(cierres.index).ffill()
    cierres = cierres.loc[bench.dropna().index]
    bench = bench.dropna()
    cierres_ff = cierres.ffill()
    mascara = mascara_pertenencia(comp, cierres.index, list(cierres.columns))
    # la mascara de cobertura necesita TODOS los miembros, tengan o no precio
    mascara_total = mascara_pertenencia(
        comp, cierres.index,
        sorted({normalizar(t) for fila in comp["tickers"] for t in str(fila).split(",")}))

    ini_global = min(v[0] for v in TRAMOS.values())
    fin_global = max(v[1] for v in TRAMOS.values())
    m = mascara.loc[ini_global:fin_global]
    tickers = sorted(c for c in m.columns if m[c].any())
    print(f"  {len(tickers)} valores con precio pasaron por el indice en el periodo")

    print("Fundamentales SEC...")
    sec = cargar_sec(tickers)
    print("Compras de directivos SEC...")
    ins = cargar_insiders(pd.Timestamp(ini_global) - pd.Timedelta(days=120), fin_global)
    print("Sorpresas y recomendaciones (Yahoo)...")
    yh = cargar_yahoo(tickers)

    todas = fechas_mensuales(cierres.index, ini_global, fin_global)
    notas, cob = {}, {}
    for i, d in enumerate(todas):
        n, c = notas_en(d, cierres, mascara, sec, ins, yh)
        if c is not None:
            mt = mascara_total.loc[d]
            con_px = sum(1 for t in mt.index[mt.values] if t in cierres.columns
                         and pd.notna(cierres.at[d, t]))
            cob[d] = con_px / max(int(mt.sum()), 1)
        if n is not None:
            notas[d] = n
        if (i + 1) % 24 == 0:
            print(f"    notas: {i + 1}/{len(todas)} meses")
    ic = serie_ic(todas, notas, cierres_ff)
    adapt = pesos_adaptativos(todas, ic)

    salida = {"generado": pd.Timestamp.now(tz="UTC").isoformat(),
              "pesos_iniciales": PESOS, "n_cartera": N_CARTERA, "coste_por_lado": COSTE,
              "auditoria_valoracion": auditoria_valor(notas, todas, cierres_ff),
              "tramos": {}}
    for nombre, (ini, fin) in TRAMOS.items():
        salida["tramos"][nombre] = evaluar_tramo(nombre, ini, fin, todas, notas, cob,
                                                 ic, adapt, cierres_ff, bench)
    salida["pesos_adaptativos_historia"] = {
        str(d.date()): v.round(3).to_dict() for d, v in adapt.items() if d.month in (6, 12)}
    os.makedirs(os.path.dirname(SALIDA), exist_ok=True)
    with open(SALIDA, "w") as f:
        json.dump(salida, f, indent=1, default=str)
    print(f"\nGuardado {SALIDA}")


if __name__ == "__main__":
    main()
