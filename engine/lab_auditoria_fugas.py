"""Auditoria de fugas de la v4.3 (propuesta de Borja, 2026-12-09).

Cuatro pruebas para saber si el backtest de la v4.3 esta inflado:

  1. Forense de las empresas del S&P 500 que salieron sin precio en Tiingo
     (y comprobacion de tickers reciclados en toda la matriz de precios).
  2. Recuperacion de esas series desde Stooq / Yahoo (simbolos OTC tipo
     SIVBQ) y repeticion del backtest con ellas, mas una perdida pesimista
     (estilo Shumway: -35 % y -50 %) al dejar de cotizar. Mira a mano SIVB,
     FRC, SBNY, LUMN, PARA y WBA en 2023.
  3. Cobertura de Yahoo (cambios de recomendacion y sorpresas) ano a ano,
     y efecto de retrasar un dia habil las recomendaciones.
  4. Ablacion de la tercera fuente ("resultados") con la carcasa fija
     (n10 | inv_vol | sect30 | retener 2 | banda 2 % | IBKR).

Al final aplica la matriz de decision cerrada y guarda todo en
public/data/lab_auditoria_fugas.json. Las series recuperadas a mano se
guardan en data/manual_delistings.csv (con su fuente) para que los
laboratorios no vuelvan a perdonar una quiebra.
"""
import io
import json
import os
import time

import numpy as np
import pandas as pd
import requests

import lab_cartera as C
import lab_multifuente as L
import universo_historico as U

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "..", "public", "data", "lab_auditoria_fugas.json")
MANUAL = os.path.join(DIR, "..", "data", "manual_delistings.csv")
CLAVE_2023 = ["SIVB", "FRC", "SBNY", "LUMN", "PARA", "WBA"]
# simbolos con los que siguieron cotizando tras la quiebra (OTC)
OTC = {"SIVB": ["SIVBQ"], "FRC": ["FRCB"], "SBNY": ["SBNY"]}
CIK_MANUAL = {"SIVB": 719739}   # SVB Financial Group (FRC y SBNY reportaban al FDIC, no a la SEC)
SECTOR_MANUAL = {"SIVB": "Financial Services", "FRC": "Financial Services",
                 "SBNY": "Financial Services"}
CARCASA = dict(n=10, reparto="inv_vol", tope=0.3, retener=2, banda=0.02)
RECUPERADAS = {}      # ticker -> {"fuente", "filas", "desde", "hasta"}
SIN_PRECIO = []       # pedidos que siguen sin precio tras todo


# ---------------------------------------------------------------------------
#  Recuperacion de precios de deslistadas
# ---------------------------------------------------------------------------

def _stooq(t):
    try:
        r = requests.get(f"https://stooq.com/q/d/l/?s={t.lower().replace('-', '.')}.us&i=d",
                         timeout=30, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200 or not r.text.startswith("Date"):
            return None
        df = pd.read_csv(io.StringIO(r.text), parse_dates=["Date"]).set_index("Date")
        return df[["Open", "High", "Low", "Close", "Volume"]] if len(df) else None
    except Exception:
        return None


def _yahoo(sim):
    try:
        import yfinance as yf
        df = yf.download(sim, start="2014-01-01", auto_adjust=True, progress=False)
        if df is None or not len(df):
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df.index = pd.to_datetime(df.index).tz_localize(None)
        return df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
    except Exception:
        return None


def recuperar(faltan, comp):
    """Intenta Stooq y despues Yahoo con el simbolo OTC. Une las piezas
    (precio antes de la quiebra + cotizacion OTC despues) escalando la pieza
    OTC para que empalme. Descarta tickers reciclados."""
    ultima = U.ultima_pertenencia(comp)
    hoy = pd.Timestamp.today().normalize()
    previas = pd.read_csv(MANUAL, parse_dates=["fecha"]) if os.path.exists(MANUAL) else None
    salida, filas_csv = {}, []
    for t in faltan:
        if previas is not None and t in set(previas["ticker"]):
            p = previas[previas["ticker"] == t].set_index("fecha")
            salida[t] = p[["Open", "High", "Low", "Close", "Volume"]]
            RECUPERADAS[t] = {"fuente": str(p["fuente"].iloc[0]), "filas": len(p),
                              "desde": str(p.index[0].date()), "hasta": str(p.index[-1].date())}
            continue
        sal = ultima.get(t)
        base, fuente = _stooq(t), "stooq"
        if base is None and t not in OTC:
            base, fuente = _yahoo(t), "yahoo"
        if base is not None and sal is not None:
            # ticker reciclado: la serie sigue viva mucho despues de salir del indice
            # y no empieza antes de la salida -> es otra empresa
            if base.index[0] > sal - pd.Timedelta(days=30):
                base = None
            elif base.index[-1] > sal + pd.Timedelta(days=120) and base.index[-1] > hoy - pd.Timedelta(days=10):
                base = base.loc[:sal + pd.Timedelta(days=5)]
                fuente += "_cortada_en_salida"
        for sim in OTC.get(t, []) + ([t + "Q"] if t not in OTC else []):
            otc = _yahoo(sim)
            if otc is None or not len(otc):
                continue
            if base is not None and len(base):
                otc = otc.loc[otc.index > base.index[-1]]
                if not len(otc):
                    continue
                # empalme: el primer dia OTC parte del ultimo cierre conocido
                # (el hueco de la suspension se asume ya perdido: prudente)
                base = pd.concat([base, otc])
                fuente += f"+yahoo_{sim}"
            break
        if base is None or len(base) < 60:
            continue
        base = base[~base.index.duplicated()].sort_index()
        salida[t] = base
        RECUPERADAS[t] = {"fuente": fuente, "filas": len(base),
                          "desde": str(base.index[0].date()), "hasta": str(base.index[-1].date())}
        filas_csv.append(base.assign(ticker=t, fuente=fuente).rename_axis("fecha").reset_index())
        time.sleep(0.5)
    if filas_csv:
        nuevo = pd.concat(filas_csv)
        if previas is not None:
            nuevo = pd.concat([previas, nuevo])
        os.makedirs(os.path.dirname(MANUAL), exist_ok=True)
        nuevo[["ticker", "fecha", "Open", "High", "Low", "Close", "Volume", "fuente"]].to_csv(MANUAL, index=False)
    print(f"  Recuperadas fuera de Tiingo: {len(salida)} de {len(faltan)}: {sorted(salida)}")
    return salida


_tiingo_original = U.precios_tiingo


def _precios_tiingo_y_manual(faltan, comp, inicio="2014-01-01"):
    out = _tiingo_original(faltan, comp, inicio)
    resto = [t for t in faltan if t not in out and t != "SPY"]
    extra = recuperar(resto, comp)
    out.update(extra)
    SIN_PRECIO.extend(t for t in resto if t not in extra)
    return out


U.precios_tiingo = _precios_tiingo_y_manual

_sec_original = L.cargar_sec


def _cargar_sec_y_manual(tickers):
    cache = _sec_original(tickers)
    for t, cik in CIK_MANUAL.items():
        if t in tickers and not cache.get(t):
            rr = L.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")
            if rr is None:
                continue
            try:
                f = rr.json()
                d = {k: L._hechos(f, v, anual=k in ("gp", "ingresos", "coste_ventas", "beneficio", "cfo"))
                     for k, v in L.CONCEPTOS.items()}
                d["acciones"] = L._acciones(f)
                d["eps"] = L._eps_trimestral(f)
                cache[t] = d
                print(f"  SEC manual {t}: CIK {cik} cargado")
            except Exception as e:
                print(f"  SEC manual {t}: {type(e).__name__}")
    return cache


L.cargar_sec = _cargar_sec_y_manual


# ---------------------------------------------------------------------------
#  Utilidades
# ---------------------------------------------------------------------------

def tenencias(fechas, sc_por_fecha, sectores):
    """Que valores tuvo la cartera cada mes (misma regla de seleccion)."""
    out, prev = {}, None
    for d in fechas:
        sc = sc_por_fecha.get(d)
        if sc is None or not len(sc):
            continue
        prev = C.elegir(sc, CARCASA["n"], CARCASA["tope"], sectores, prev, CARCASA["retener"])
        out[d] = prev
    return out


def correr(fechas, sc, ctx, penal=0.0):
    r = C.simular(fechas, ctx["cierres_ff"], ctx["rets"], sc, CARCASA["n"], CARCASA["reparto"],
                  CARCASA["tope"], None, ctx["sectores"], retener=CARCASA["retener"],
                  banda=CARCASA["banda"], penal_deslistada=penal)
    if r is None:
        return None
    m = L.metricas(r[0])
    m["calmar"] = round(m["cagr"] / abs(m["dd"]), 2) if m["dd"] else None
    return m


def ic_serie(fechas, sc_por_fecha, cierres_ff):
    v = []
    for i, d in enumerate(fechas[:-1]):
        s = sc_por_fecha.get(d)
        if s is None:
            continue
        r = cierres_ff.loc[fechas[i + 1], s.index] / cierres_ff.loc[d, s.index] - 1
        v.append(L.spearman(s, r))
    v = np.array([x for x in v if pd.notna(x)])
    if not len(v):
        return {"ic": None, "t": None}
    return {"ic": round(float(v.mean()), 4),
            "t": round(float(v.mean() / (v.std(ddof=1) / np.sqrt(len(v)))), 2) if len(v) > 2 else None}


def recomendaciones_con_retraso(yh, tickers, fecha, dias_habiles):
    corte = fecha - pd.offsets.BDay(dias_habiles)
    rat = {}
    for t in tickers:
        r = (yh.get(t) or {}).get("ratings")
        if r is not None:
            v = r[(r.index <= corte) & (r.index > corte - pd.Timedelta(days=90))]
            if len(v):
                rat[t] = int((v["Action"] == "up").sum() - (v["Action"] == "down").sum())
    return L.nota(pd.Series(rat, dtype=float)).reindex(tickers)


def fiscal(tramos, sc, ctx, bench, tipos=(0.19, 0.21)):
    """Aproximacion: con ~65 % de rotacion mensual casi todo lo ganado se
    realiza cada ano, asi que el modelo tributa cada 31-dic por la ganancia
    neta del ano (con perdidas compensables 4 anos). Un fondo indexado
    (traspasable) solo tributa al vender, al final. Los dividendos sufren lo
    mismo en ambos (retencion 15 % en EE. UU., deducible en Espana), asi que
    se dejan fuera de la comparacion."""
    out = {}
    for tr in ("validacion", "largo"):
        r = C.simular(tramos[tr], ctx["cierres_ff"], ctx["rets"], sc, CARCASA["n"], CARCASA["reparto"],
                      CARCASA["tope"], None, ctx["sectores"], retener=CARCASA["retener"], banda=CARCASA["banda"])
        curva = r[0]
        sp = bench.reindex(curva.index).ffill()
        sp = sp / sp.iloc[0]
        anos = (curva.index[-1] - curva.index[0]).days / 365.25
        fila = {"anos": round(anos, 1)}
        for tipo in tipos:
            valor, perdidas = 1.0, []
            fin_ano = curva.groupby(curva.index.year).last()
            ini = 1.0
            previo = curva.iloc[0]
            for y, v in fin_ano.items():
                g = valor * (v / previo - 1)
                valor += g
                if g > 0:
                    comp = min(g, sum(p for _, p in perdidas))
                    resto = comp
                    nuevas = []
                    for yy, p in perdidas:
                        usa = min(p, resto)
                        resto -= usa
                        if p - usa > 0 and y - yy < 4:
                            nuevas.append((yy, p - usa))
                    perdidas = nuevas
                    valor -= tipo * (g - comp)
                else:
                    perdidas = [(yy, p) for yy, p in perdidas if y - yy < 4] + [(y, -g)]
                previo = v
            spy_final = 1 + (sp.iloc[-1] - 1) * (1 - tipo) if sp.iloc[-1] > 1 else sp.iloc[-1]
            fila[f"tipo_{int(tipo * 100)}"] = {
                "modelo_cagr_neto": round(100 * (valor ** (1 / anos) - 1), 1),
                "fondo_spy_cagr_neto_vendiendo_al_final": round(100 * (spy_final ** (1 / anos) - 1), 1)}
        fila["modelo_cagr_bruto"] = round(100 * (curva.iloc[-1] ** (1 / anos) - 1), 1)
        fila["spy_cagr_bruto"] = round(100 * (sp.iloc[-1] ** (1 / anos) - 1), 1)
        out[tr] = fila
        print(f"  {tr}: {fila}")
    return out


# ---------------------------------------------------------------------------

def main():
    ctx = C.preparar()
    for t, s in SECTOR_MANUAL.items():
        if ctx["sectores"].get(t, "Desconocido") == "Desconocido":
            ctx["sectores"][t] = s
    cierres, cierres_ff, bench, notas = ctx["cierres"], ctx["cierres_ff"], ctx["bench"], ctx["notas"]
    todas = ctx["todas"]
    tramos = {k: [d for d in todas if pd.Timestamp(a) <= d <= pd.Timestamp(b)]
              for k, (a, b) in L.TRAMOS.items()}
    spy = {k: L.metricas(bench.loc[v[0]:v[-1]]) for k, v in tramos.items() if v}
    comp = U.cargar_composicion()
    ultima = U.ultima_pertenencia(comp)
    out = {"generado": pd.Timestamp.now(tz="UTC").isoformat(), "spy": spy, "carcasa": CARCASA}

    def sin(tickers, sc):
        return {d: s.drop([t for t in tickers if t in s.index]) for d, s in sc.items()}

    iguales = ctx["scores"]["iguales"]
    base = sin(list(RECUPERADAS), iguales)          # la v4.3 tal como se publico
    tiene = tenencias(todas, iguales, ctx["sectores"])

    # ---------------- Test 1: forense ----------------
    print("\n=== TEST 1: FORENSE DE DESLISTADAS ===")
    descartes_tiingo = []
    ruta_desc = U.CACHE_TIINGO + ".descartes"
    if os.path.exists(ruta_desc):
        descartes_tiingo = open(ruta_desc).read().split()
    forense = []
    for t in sorted(set(descartes_tiingo) | set(SIN_PRECIO) | set(RECUPERADAS)):
        sal = ultima.get(t)
        fila = {"ticker": t, "salida_sp500": str(sal.date()) if sal is not None else None,
                "recuperada": RECUPERADAS.get(t), "sin_precio": t in SIN_PRECIO}
        meses = [d for d, top in tiene.items() if t in top]
        fila["meses_en_cartera"] = len(meses)
        fila["ultimo_mes_en_cartera"] = str(meses[-1].date()) if meses else None
        puestos = [int(s.rank(ascending=False)[t]) for d, s in iguales.items() if t in s.index
                   and sal is not None and sal - pd.Timedelta(days=365) <= d <= sal]
        fila["mejor_puesto_ultimo_ano"] = min(puestos) if puestos else None
        if t in cierres.columns and sal is not None:
            s = cierres[t].dropna().loc[:sal]
            fila["ret_3m_antes_salida_%"] = round(100 * float(s.iloc[-1] / s.iloc[-63] - 1), 1) if len(s) > 63 else None
        forense.append(fila)
    # tickers reciclados o rotos en TODA la matriz (Yahoo incluido)
    mascara = U.mascara_pertenencia(comp, cierres.index, list(cierres.columns))
    sospechosos = []
    for t in cierres.columns:
        m = mascara[t]
        if not m.any():
            continue
        dentro = cierres[t][m]
        if dentro.isna().all():
            continue
        primero_dentro = m.idxmax()
        primer_precio = cierres[t].first_valid_index()
        hueco = dentro.isna().mean()
        saltos = dentro.dropna().pct_change().abs()
        motivo = []
        if primer_precio > primero_dentro + pd.Timedelta(days=60) and primero_dentro > cierres.index[300]:
            motivo.append("precio_empieza_tarde")
        if hueco > 0.2:
            motivo.append(f"hueco_{int(100 * hueco)}%")
        if (saltos > 0.6).any():
            motivo.append(f"salto_{int(100 * saltos.max())}%_{saltos.idxmax().date()}")
        if motivo:
            meses = sum(t in top for top in tiene.values())
            sospechosos.append({"ticker": t, "motivo": motivo, "meses_en_cartera": meses})
    out["test1"] = {"deslistadas": forense, "n_descartes_tiingo": len(descartes_tiingo),
                    "n_sin_precio_final": len(SIN_PRECIO), "recuperadas": RECUPERADAS,
                    "series_sospechosas": sospechosos,
                    "sospechosas_en_cartera": [s for s in sospechosos if s["meses_en_cartera"]]}
    print(f"  Descartes Tiingo: {len(descartes_tiingo)} | recuperadas ahora: {len(RECUPERADAS)} | "
          f"siguen sin precio: {len(SIN_PRECIO)}")
    for f in forense:
        if f["meses_en_cartera"] or (f["mejor_puesto_ultimo_ano"] or 999) <= 40:
            print(f"  {f['ticker']}: salida {f['salida_sp500']}, en cartera {f['meses_en_cartera']} meses, "
                  f"mejor puesto {f['mejor_puesto_ultimo_ano']}, fuente {f['recuperada']}")
    print(f"  Series sospechosas en la matriz: {len(sospechosos)}; de ellas en cartera alguna vez: "
          f"{len(out['test1']['sospechosas_en_cartera'])}")
    for s in out["test1"]["sospechosas_en_cartera"]:
        print(f"    {s}")

    # ---------------- Test 2: estres de deslistadas ----------------
    print("\n=== TEST 2: QUIEBRAS RECUPERADAS Y PERDIDA PESIMISTA ===")
    t2 = {}
    for nombre, sc, pen in (("publicada_v43", base, 0.0), ("con_recuperadas", iguales, 0.0),
                            ("con_recuperadas_pen35", iguales, 0.35),
                            ("con_recuperadas_pen50", iguales, 0.5)):
        t2[nombre] = {k: correr(v, sc, ctx, pen) for k, v in tramos.items() if k in ("disenyo", "validacion", "24m", "largo")}
        print(f"  {nombre:<24} " + " | ".join(f"{k}: {m['cagr']}%/{m['dd']}%" for k, m in t2[nombre].items() if m))
    # SVB y compania en 2023
    crisis = {}
    fechas_c = [d for d in todas if pd.Timestamp("2022-10-01") <= d <= pd.Timestamp("2023-06-30")]
    for t in CLAVE_2023:
        crisis[t] = {"tiene_precio": t in cierres.columns, "fuente": RECUPERADAS.get(t, {}).get("fuente") if t in RECUPERADAS else ("yahoo/tiingo" if t in cierres.columns else None),
                     "puestos": {str(d.date()): (int(iguales[d].rank(ascending=False)[t]) if d in iguales and t in iguales[d].index else None) for d in fechas_c},
                     "en_cartera": [str(d.date()) for d in fechas_c if t in tiene.get(d, [])]}
        print(f"  {t}: precio {crisis[t]['tiene_precio']} ({crisis[t]['fuente']}), puestos {list(crisis[t]['puestos'].values())}, "
              f"en cartera {crisis[t]['en_cartera']}")
    t2["crisis_2023"] = crisis
    out["test2"] = t2

    # ---------------- Test 3: cobertura de Yahoo ----------------
    print("\n=== TEST 3: COBERTURA DE YAHOO Y RETRASO DE UN DIA ===")
    yh = pd.read_pickle(L.CACHE_YAHOO)
    cob = []
    for d in todas:
        if d not in notas:
            continue
        uni = list(notas[d].index)
        con_rat = con_sor = eventos = sin_from = 0
        for t in uni:
            e = yh.get(t) or {}
            r = e.get("ratings")
            if r is not None:
                v = r[(r.index <= d) & (r.index > d - pd.Timedelta(days=90))]
                if len(v):
                    con_rat += 1
                    eventos += len(v)
                    if "FromGrade" in v:
                        sin_from += int((v["FromGrade"].isna() | (v["FromGrade"] == "")).sum())
            s = e.get("sorpresas")
            if s is not None and ((s.index <= d) & (s.index > d - pd.Timedelta(days=100))).any():
                con_sor += 1
        cob.append({"fecha": d, "ano": d.year, "rat_%": 100 * con_rat / len(uni),
                    "sor_%": 100 * con_sor / len(uni), "eventos": eventos,
                    "sin_from_%": 100 * sin_from / eventos if eventos else 0.0})
    cob = pd.DataFrame(cob)
    anual = cob.groupby("ano")[["rat_%", "sor_%", "eventos", "sin_from_%"]].mean().round(1)
    out["test3"] = {"cobertura_anual": {int(k): v for k, v in anual.to_dict(orient="index").items()}}
    print(anual.to_string())
    c_ant = anual.loc[2016:2019, "rat_%"].mean()
    c_new = anual.loc[2024:2026, "rat_%"].mean()
    out["test3"]["cobertura_rat_2016_19"] = round(float(c_ant), 1)
    out["test3"]["cobertura_rat_2024_26"] = round(float(c_new), 1)
    out["test3"]["sesgo_cobertura"] = bool(c_ant < c_new / 2)
    lag = {}
    for k in (0, 1):
        sc_rat = {d: recomendaciones_con_retraso(yh, list(notas[d].index), d, k).dropna() for d in notas}
        lag[f"retraso_{k}d"] = {tr: ic_serie(tramos[tr], sc_rat, cierres_ff) for tr in ("disenyo", "validacion", "24m")}
        print(f"  IC recomendaciones con retraso {k} dia habil: " + " | ".join(
            f"{tr}: {v['ic']} (t {v['t']})" for tr, v in lag[f"retraso_{k}d"].items()))
    out["test3"]["ic_recomendaciones"] = lag

    # ---------------- Test 4: ablacion de la tercera fuente ----------------
    print("\n=== TEST 4: ABLACION DE 'RESULTADOS' (carcasa fija) ===")
    def variante(col):
        sc = {}
        for d, n in notas.items():
            m = n[["tendencia", "calidad", "valoracion"]].copy()
            if col == "lag1":
                rat = recomendaciones_con_retraso(yh, list(n.index), d, 1)
                m["r"] = pd.concat([n["solo_sorpresa_yahoo"], rat], axis=1).mean(axis=1)
            elif col:
                m["r"] = n[col]
            sc[d] = m.fillna(0.0).mean(axis=1)
        return sin(list(RECUPERADAS), sc)
    variantes = {"A_v43_actual": base,
                 "B_solo_sorpresa_yahoo": variante("solo_sorpresa_yahoo"),
                 "C_solo_recomendaciones_yahoo": variante("solo_recomendaciones_yahoo"),
                 "D_tres_fuentes": variante(None),
                 "E_sorpresa_sec": variante("sorpresa_sec"),
                 "F_recomendaciones_retraso_1d": variante("lag1")}
    t4 = {}
    for nombre, sc in variantes.items():
        t4[nombre] = {}
        for tr in ("disenyo", "validacion", "24m", "largo"):
            m = correr(tramos[tr], sc, ctx)
            m.update(ic_serie(tramos[tr], sc, cierres_ff))
            t4[nombre][tr] = m
        print(f"  {nombre:<30} " + " | ".join(
            f"{tr}: {v['cagr']}%/{v['dd']}% IC {v['ic']}" for tr, v in t4[nombre].items()))
    out["test4"] = t4

    # ---------------- Test 5: que valores en cartera dejaron de cotizar ----------------
    print("\n=== TEST 5: VALORES EN CARTERA QUE DEJAN DE COTIZAR A MITAD DE MES ===")
    paradas = []
    fechas_l = tramos["largo"]
    for i, d in enumerate(fechas_l[:-1]):
        sig = fechas_l[i + 1]
        for t in tiene.get(d, []):
            fin_t = C.ULTIMO_DIA.get(t)
            if fin_t is not None and d < fin_t < sig:
                p0, p1 = cierres_ff.loc[d, t], cierres_ff.loc[fin_t, t]
                paradas.append({"ticker": t, "mes": str(d.date()), "ultimo_precio": str(fin_t.date()),
                                "ret_mes_hasta_parar_%": round(100 * float(p1 / p0 - 1), 1),
                                "salida_sp500": str(ultima[t].date()) if t in ultima else None})
    for x in paradas:
        print(f"  {x}")
    out["test5_paradas_en_cartera"] = paradas

    # ---------------- Test 6: picos de un dia que se deshacen (errores de datos) ----------------
    print("\n=== TEST 6: PICOS DE PRECIO DE UN DIA (errores de Yahoo) ===")
    r = cierres.pct_change()
    picos = (r.abs() > 0.4) & ((1 + r) * (1 + r.shift(-1)) - 1).abs().lt(0.15)
    lista = [(t, f) for t in picos.columns for f in picos.index[picos[t].fillna(False)]]
    lista_out = []
    limpio = cierres.copy()
    for t, f in lista:
        en = any(t in tiene.get(d, []) and d <= f for d in todas if d > f - pd.Timedelta(days=35))
        lista_out.append({"ticker": t, "fecha": str(f.date()), "salto_%": round(100 * float(r.at[f, t]), 1),
                          "en_cartera": bool(en)})
        limpio.at[f, t] = np.nan
    print(f"  Picos de un dia que se deshacen al siguiente: {len(lista_out)}; en cartera: "
          f"{[x for x in lista_out if x['en_cartera']]}")
    ctx_l = dict(ctx, cierres_ff=limpio.ffill(), rets=limpio.ffill().pct_change())
    t6 = {tr: correr(tramos[tr], base, ctx_l) for tr in ("disenyo", "validacion", "24m", "largo")}
    print("  v4.3 con precios limpios: " + " | ".join(f"{k}: {m['cagr']}%/{m['dd']}%" for k, m in t6.items()))
    out["test6_picos"] = {"lista": lista_out, "v43_precios_limpios": t6}

    # ---------------- Test 7: impuestos para un residente en Espana ----------------
    print("\n=== TEST 7: DESPUES DE IMPUESTOS (residente en Espana) ===")
    out["test7_fiscal"] = fiscal(tramos, base, ctx, bench)

    # ---------------- Matriz de decision ----------------
    A, B, Cc = t4["A_v43_actual"], t4["B_solo_sorpresa_yahoo"], t4["C_solo_recomendaciones_yahoo"]
    peor = t2["con_recuperadas_pen35"]["validacion"]
    reglas = {
        "yahoo_aporta_poco": all(B[tr]["cagr"] >= A[tr]["cagr"] - 1.0 and B[tr]["dd"] >= A[tr]["dd"] - 1.5
                                 for tr in ("disenyo", "validacion")),
        "fuga_por_cobertura": (Cc["validacion"]["cagr"] > A["validacion"]["cagr"]
                               and Cc["disenyo"]["cagr"] < A["disenyo"]["cagr"]
                               and out["test3"]["sesgo_cobertura"]),
        "punto_ciego_quiebras": peor["dd"] < spy["validacion"]["dd"],
        "resiste": peor["dd"] > -15 and peor["cagr"] > spy["validacion"]["cagr"],
    }
    if reglas["punto_ciego_quiebras"]:
        veredicto = "v4.3 cumplia gracias a un punto ciego de datos: incorporar las quiebras recuperadas al motor (v4.3.1)."
    elif reglas["fuga_por_cobertura"]:
        veredicto = "Fuga por cobertura de Yahoo: quitar recomendaciones de Yahoo del historico y quedarse con la sorpresa (v4.3.1)."
    elif reglas["yahoo_aporta_poco"]:
        veredicto = "Las recomendaciones de Yahoo aportan poco y no son reproducibles: dejar la tercera fuente solo con la sorpresa (v4.3.1)."
    elif reglas["resiste"]:
        veredicto = "Luz verde: la v4.3 resiste. Congelar parametros y dejarla correr 6 meses en paper."
    else:
        veredicto = "Resultado mixto: revisar a mano antes de tocar nada."
    out["matriz"] = {"reglas": reglas, "veredicto": veredicto}
    print(f"\n=== MATRIZ DE DECISION ===\n  {reglas}\n  {veredicto}")
    with open(SALIDA, "w") as f:
        json.dump(out, f, indent=1, default=str)
    print(f"Guardado {SALIDA}")


if __name__ == "__main__":
    main()
