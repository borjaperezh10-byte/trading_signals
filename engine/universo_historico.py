"""
=============================================================================
 UNIVERSO HISTORICO  --  corrige el sesgo de supervivencia
=============================================================================

 EL PROBLEMA
 -----------
 Hasta ahora el laboratorio usaba la lista ACTUAL del S&P 500 para simular
 2015-2026. Eso es hacer trampa sin querer: las empresas de hoy son las que
 sobrevivieron y crecieron. Las que se hundieron y salieron del indice no
 estan en la lista, asi que el backtest nunca pudo comprarlas. Resultado:
 cifras historicas mas bonitas que la realidad.

 LA SOLUCION
 -----------
 El repositorio publico fja05680/sp500 mantiene la composicion del indice
 en cada fecha desde 1996. Con el construimos una mascara fecha x ticker:
 "este valor estaba en el S&P 500 este dia, si o no". El motor solo puede
 comprar un valor si la mascara dice que si en esa fecha. Si un valor sale
 del indice, se vende en el siguiente rebalanceo, como haria un fondo.

 LIMITE QUE NO SE PUEDE ARREGLAR GRATIS
 ---------------------------------------
 Saber QUIEN estaba en el indice no basta: hacen falta sus PRECIOS. Yahoo
 Finance solo guarda historico de empresas que siguen cotizando. Las que
 quebraron o fueron absorbidas no tienen precio, asi que siguen invisibles.
 Por eso este modulo mide la COBERTURA: que porcentaje de los miembros de
 cada fecha tiene precio disponible. Cuanto mas baja, mas sesgo residual.
 Para eliminarlo del todo hace falta un proveedor de pago (Norgate, EODHD).
=============================================================================
"""

import io
import os
import time

import pandas as pd

URL_COMPOSICION = (
    "https://raw.githubusercontent.com/fja05680/sp500/master/"
    "S%26P%20500%20Historical%20Components.csv"  # renombrado el 2026-12-21 (antes "... & Changes (Updated).csv")
)
URL_INTERVALOS = (
    "https://raw.githubusercontent.com/fja05680/sp500/master/"
    "S%26P%20500%20Ticker%20Intervals.csv"  # antes sp500_ticker_start_end.csv
)

# El 2026-12-21 ese repositorio rehizo la historia anterior a 2019 con los
# tickers de cada epoca (antes, el ticker posterior de cada empresa). Yahoo solo
# tiene precios con el ticker actual, asi que para antes de 2019 se usa la
# version fijada con la que se validaron v1.0-v4.3. El universo de hoy no cambia.
URL_ANTES_2019 = (
    "https://raw.githubusercontent.com/fja05680/sp500/a2430f2af0c79ddf0748e91de11bdeb1616ab5a7/"
    "S%26P%20500%20Historical%20Components%20%26%20Changes%20(Updated).csv"
)
CORTE_HISTORIA = pd.Timestamp("2019-01-01")

DIR = os.path.dirname(__file__)
CACHE_COMPOSICION = os.path.join(DIR, "cache_composicion_sp500.csv")
CACHE_PRECIOS_HIST = os.path.join(DIR, "cache_precios_hist.parquet")


def normalizar(ticker):
    """fja05680 escribe BRK.B; Yahoo espera BRK-B."""
    return str(ticker).strip().upper().replace(".", "-")


# ---------------------------------------------------------------------------
#  Composicion historica
# ---------------------------------------------------------------------------

def _descargar_texto(url):
    import requests
    r = requests.get(url, timeout=60,
                     headers={"User-Agent": "Mozilla/5.0 (swing-signals)"})
    r.raise_for_status()
    return r.text


def _desde_intervalos(texto):
    """Respaldo: reconstruye la tabla fecha -> tickers a partir del archivo
    de intervalos (ticker, alta, baja) del mismo repositorio."""
    iv = pd.read_csv(io.StringIO(texto), parse_dates=["start_date", "end_date"])
    fechas = sorted(set(iv["start_date"].dropna()) | set(iv["end_date"].dropna()))
    filas = []
    for f in fechas:
        dentro = iv[(iv["start_date"] <= f)
                    & (iv["end_date"].isna() | (iv["end_date"] > f))]
        filas.append({"date": f, "tickers": ",".join(sorted(dentro["ticker"]))})
    return pd.DataFrame(filas)


def _con_historia_validada(df):
    """Cambia las filas anteriores a 2019 por las de la version fijada."""
    try:
        vieja = pd.read_csv(io.StringIO(_descargar_texto(URL_ANTES_2019)), parse_dates=["date"])
    except Exception as e:
        print(f"    AVISO historia anterior a 2019 sin fijar: {type(e).__name__}")
        return df
    return pd.concat([vieja[vieja["date"] < CORTE_HISTORIA], df[df["date"] >= CORTE_HISTORIA]],
                     ignore_index=True)


def cargar_composicion():
    """Devuelve un DataFrame con columnas date, tickers (lista separada por
    comas). Cada fila es la composicion vigente desde esa fecha.

    Orden de intento: archivo principal -> archivo de intervalos -> copia
    local de la ultima descarga correcta."""
    df = None
    for nombre, url, parser in (
        ("composicion", URL_COMPOSICION,
         lambda t: pd.read_csv(io.StringIO(t), parse_dates=["date"])),
        ("intervalos", URL_INTERVALOS, _desde_intervalos),
    ):
        try:
            df = _con_historia_validada(parser(_descargar_texto(url)))
            print(f"    Composicion historica via {nombre}: {len(df)} cambios, "
                  f"{df['date'].min().date()} a {df['date'].max().date()}")
            df.to_csv(CACHE_COMPOSICION, index=False)
            break
        except Exception as e:
            print(f"    {nombre} fallo: {type(e).__name__} {e}")

    if df is None:
        if not os.path.exists(CACHE_COMPOSICION):
            raise RuntimeError("No hay composicion historica disponible")
        df = pd.read_csv(CACHE_COMPOSICION, parse_dates=["date"])
        print(f"    Composicion historica desde copia local ({len(df)} cambios)")

    return df.sort_values("date").reset_index(drop=True)


def tickers_en_periodo(comp, desde):
    """Todos los tickers que estuvieron en el indice en algun momento
    a partir de 'desde' (incluida la composicion vigente en esa fecha)."""
    previas = comp[comp["date"] <= pd.Timestamp(desde)]
    inicio = previas.index.max() if len(previas) else 0
    todos = set()
    for fila in comp.loc[inicio:, "tickers"]:
        todos |= {normalizar(t) for t in str(fila).split(",") if t.strip()}
    return sorted(todos)


def mascara_pertenencia(comp, calendario, columnas):
    """Matriz booleana (fechas del calendario x tickers): True si el valor
    pertenecia al S&P 500 ese dia. Un dia sin cambio hereda la composicion
    del ultimo cambio anterior."""
    filas = {}
    for _, f in comp.iterrows():
        miembros = {normalizar(t) for t in str(f["tickers"]).split(",") if t.strip()}
        filas[f["date"]] = pd.Series(True, index=sorted(miembros))
    tabla = pd.DataFrame(filas).T.fillna(False).astype(bool).sort_index()
    tabla = tabla.reindex(columns=columnas, fill_value=False)
    # Cada dia de mercado toma la ultima composicion conocida
    return (tabla.reindex(tabla.index.union(calendario)).ffill()
            .reindex(calendario).fillna(False).astype(bool))


def mascara_actual(calendario, columnas, miembros_hoy):
    """Lo que haciamos antes: los miembros de HOY aplicados a toda la
    historia. Se conserva para medir cuanto inflaba los resultados."""
    hoy = {normalizar(t) for t in miembros_hoy}
    fila = pd.Series([c in hoy for c in columnas], index=columnas)
    return pd.DataFrame([fila.values] * len(calendario),
                        index=calendario, columns=columnas)


# ---------------------------------------------------------------------------
#  Cobertura: cuanta parte del indice real podemos ver
# ---------------------------------------------------------------------------

def cobertura(mascara, cierres, ini, fin):
    """Para cada fecha del tramo, que porcentaje de los miembros del indice
    tiene precio. Devuelve un resumen y los tickers invisibles."""
    m = mascara.loc[(mascara.index >= pd.Timestamp(ini))
                    & (mascara.index <= pd.Timestamp(fin))]
    if len(m) == 0:
        return {"media": 0.0, "minima": 0.0, "invisibles": []}
    con_precio = cierres.reindex(index=m.index, columns=m.columns).notna()
    miembros = m.sum(axis=1)
    visibles = (m & con_precio).sum(axis=1)
    ratio = (visibles / miembros.replace(0, pd.NA)).astype(float)
    invisibles = sorted(c for c in m.columns
                        if m[c].any() and not (m[c] & con_precio[c]).any())
    return {"media": float(ratio.mean()), "minima": float(ratio.min()),
            "invisibles": invisibles}


# ---------------------------------------------------------------------------
#  Carga completa para el laboratorio
# ---------------------------------------------------------------------------

def descargar_por_lotes(tickers, inicio, lote=150):
    """Igual que descargar() pero en lotes, para que una peticion de 800
    tickers no falle entera por saturar a Yahoo."""
    from backtest_v1 import descargar
    datos = {}
    for i in range(0, len(tickers), lote):
        trozo = tickers[i:i + lote]
        datos.update(descargar(trozo, inicio, None))
        print(f"    lote {i // lote + 1}: {len(datos)} con precio de "
              f"{min(i + lote, len(tickers))} pedidos")
        time.sleep(2)
    return datos


CACHE_TIINGO = os.path.join(DIR, "cache_tiingo_v2.parquet")


def ultima_pertenencia(comp):
    """Ultima fecha en que cada ticker figuraba en el indice."""
    ultima = {}
    for _, f in comp.iterrows():
        for t in str(f["tickers"]).split(","):
            if t.strip():
                ultima[normalizar(t)] = f["date"]
    return ultima


def precios_tiingo(faltan, comp, inicio="2014-01-01"):
    """Precios de empresas que Yahoo ya no tiene (deslistadas), desde Tiingo.
    Necesita el secreto TIINGO_API_KEY; sin el, no hace nada.

    Proteccion contra tickers reciclados: si la serie de Tiingo sigue
    cotizando mucho despues de la salida del indice, probablemente es OTRA
    empresa que ahora usa ese ticker, y se descarta."""
    import requests
    clave = os.environ.get("TIINGO_API_KEY")
    if not clave or not faltan:
        if faltan:
            print(f"  Tiingo: sin clave, {len(faltan)} valores siguen sin precio")
        return {}
    previos = pd.read_parquet(CACHE_TIINGO) if os.path.exists(CACHE_TIINGO) else None
    hechos = set(previos.index.get_level_values(0)) if previos is not None else set()
    descartes_previos = set()
    ruta_desc = CACHE_TIINGO + ".descartes"
    if os.path.exists(ruta_desc):
        descartes_previos = set(open(ruta_desc).read().split())
    salida = {t: previos.loc[t] for t in hechos & set(faltan)} if previos is not None else {}
    ultima = ultima_pertenencia(comp)
    hoy = pd.Timestamp.today().normalize()
    nuevos, descartes = 0, set(descartes_previos)
    motivos = {}
    for t in faltan:
        if t in hechos or t in descartes_previos:
            continue
        try:
            r = requests.get(f"https://api.tiingo.com/tiingo/daily/{t}/prices",
                             params={"startDate": inicio},
                             headers={"Authorization": f"Token {clave}",
                                      "Content-Type": "application/json"}, timeout=60)
        except Exception as e:
            motivos[type(e).__name__] = motivos.get(type(e).__name__, 0) + 1
            continue
        if r.status_code in (401, 403, 429):
            motivos[f"http_{r.status_code}"] = motivos.get(f"http_{r.status_code}", 0) + 1
            if motivos[f"http_{r.status_code}"] == 1:
                print(f"  Tiingo {t}: {r.status_code} {r.text[:150]}")
            if r.status_code == 429:
                break
            continue
        if r.status_code != 200:
            motivos[f"http_{r.status_code}"] = motivos.get(f"http_{r.status_code}", 0) + 1
            descartes.add(t)
            continue
        df = pd.DataFrame(r.json())
        if df.empty or "adjClose" not in df:
            motivos["vacio"] = motivos.get("vacio", 0) + 1
            descartes.add(t)
            continue
        df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None).dt.normalize()
        df = df.set_index("date")
        salida_idx = ultima.get(t)
        reciclado = (salida_idx is not None and df.index[-1] > salida_idx + pd.Timedelta(days=120)
                     and df.index[-1] > hoy - pd.Timedelta(days=10))
        if reciclado or len(df) < 60:
            clave_m = "reciclado" if reciclado else "pocos_datos"
            motivos[clave_m] = motivos.get(clave_m, 0) + 1
            descartes.add(t)
            continue
        d = pd.DataFrame({"Open": df["adjOpen"], "High": df["adjHigh"], "Low": df["adjLow"],
                          "Close": df["adjClose"], "Volume": df["adjVolume"]})
        salida[t] = d
        nuevos += 1
        time.sleep(0.5)
    if salida:
        pd.concat(salida, names=["ticker", "fecha"]).to_parquet(CACHE_TIINGO)
    open(ruta_desc, "w").write("\n".join(sorted(descartes)))
    print(f"  Tiingo: {len(salida)} deslistados con precio ({nuevos} nuevos), "
          f"{len(descartes)} descartados; motivos esta vez: {motivos}")
    return salida


def cargar_datos_historicos(inicio="2014-01-01"):
    """Precios de TODOS los valores que pasaron por el S&P 500 desde
    'inicio', mas los actuales del S&P 500 y Nasdaq 100, mas el SPY.
    Devuelve (datos, bench, composicion, miembros_actuales_sp500)."""
    from backtest_v1 import obtener_universo, descargar

    print("Composicion historica del S&P 500 (fja05680/sp500)...")
    comp = cargar_composicion()
    historicos = tickers_en_periodo(comp, inicio)
    actuales = obtener_universo()
    ultima = comp.iloc[-1]["tickers"]
    sp500_hoy = [normalizar(t) for t in str(ultima).split(",") if t.strip()]

    pedidos = sorted(set(historicos) | {normalizar(t) for t in actuales})
    print(f"  {len(historicos)} tickers pasaron por el indice desde {inicio}; "
          f"{len(pedidos)} en total con los actuales")

    if os.path.exists(CACHE_PRECIOS_HIST):
        print("  Leyendo precios de la cache historica...")
        panel = pd.read_parquet(CACHE_PRECIOS_HIST)
        ya = set(panel.index.get_level_values(0).unique())
        faltan = [t for t in pedidos if t not in ya]
        # Los que faltan son casi siempre empresas deslistadas: Yahoo no
        # tiene su historico, asi que no se reintentan.
        datos = {t: panel.loc[t] for t in ya}
        print(f"  {len(datos)} en cache, {len(faltan)} sin precio")
    else:
        print("  Descargando precios por lotes (solo la primera vez)...")
        datos = descargar_por_lotes(pedidos, inicio)
        if "SPY" not in datos:
            datos.update(descargar(["SPY"], inicio, None))
        # el dia de hoy puede ser un precio a media sesion: no se guarda
        hoy = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
        datos = {t: d[d.index < hoy] for t, d in datos.items()}
        panel = pd.concat(datos, names=["ticker", "fecha"])
        panel.to_parquet(CACHE_PRECIOS_HIST)
        print(f"  Cache historica guardada: {len(datos)} valores con precio")

    datos.update(precios_tiingo([t for t in pedidos if t not in datos], comp))

    bench = datos.pop("SPY", None)
    if bench is None:
        bench = descargar(["SPY"], inicio, None)["SPY"]
    return datos, bench, comp, sp500_hoy
