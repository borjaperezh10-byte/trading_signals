"""
=============================================================================
 LABORATORIO DE CARTERA  --  como convertir las notas en una cartera
=============================================================================

 El laboratorio multifuente mostro que elegir acciones con notas apenas
 bate al indice, y que el problema principal son las CAIDAS. Aqui no se
 cambian las notas: se cambia COMO se construye la cartera.

   n_valores      10, 20 o 30 acciones
   reparto        igual, o inverso a la volatilidad (menos peso a las
                  acciones nerviosas)
   tope sector    sin tope, o maximo un 30% de los valores por sector
   objetivo vol   sin objetivo, o reducir exposicion cuando la volatilidad
                  reciente de la cartera supera el 15% anual
   notas          pesos adaptativos o pesos iguales entre fuentes

 Protocolo honesto (igual que siempre):
   1. Se elige con DISENYO (2016-2022): las 5 mejores por Calmar
      (rentabilidad anual / caida maxima).
   2. Se miran UNA vez en VALIDACION (2023-2026) y en los ultimos 24 meses.
   3. Exito = batir al SPY en rentabilidad con menor caida en validacion.
=============================================================================
"""

import itertools
import json
import os
import time

import numpy as np
import pandas as pd

import lab_multifuente as L
from universo_historico import cargar_datos_historicos, mascara_pertenencia

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "..", "public", "data", "lab_cartera.json")
CACHE_SECTORES = os.path.join(DIR, "cache_sectores.json")
OBJ_VOL = 0.15
ULTIMO_DIA = {}   # ticker -> ultimo dia con precio (si dejo de cotizar)
CAPS = {}   # fecha -> capitalizacion de cada valor (para reparto "cap")

# Costes reales de Trade Republic para un inversor en euros:
# 1 EUR fijo por orden y un diferencial estimado del 0,15 % por lado
# (cambio EUR/USD incluido en el precio en euros + horquilla de compra/venta).
CAPITAL_EUR = 5000.0
ORDEN_EUR = 1.0
SPREAD_TR = 0.0015
# Interactive Brokers (IBKR Pro, escalonado): ~0,35 USD minimo por orden
# (0,0035 USD/accion) y cambio EUR/USD casi gratis (0,002 %, una sola vez).
# Ejecuta en bolsa de EEUU en dolares: horquilla estimada 0,05 % por lado.
ORDEN_IBKR = 0.35
SPREAD_IBKR = 0.0005


def cargar_sectores(tickers):
    import yfinance as yf
    sec = json.load(open(CACHE_SECTORES)) if os.path.exists(CACHE_SECTORES) else {}
    faltan = [t for t in tickers if t not in sec]
    print(f"    sectores por descargar: {len(faltan)}")
    for i, t in enumerate(faltan):
        try:
            sec[t] = yf.Ticker(t).info.get("sector") or "Desconocido"
        except Exception:
            sec[t] = "Desconocido"
        time.sleep(0.3)
        if (i + 1) % 100 == 0:
            json.dump(sec, open(CACHE_SECTORES, "w"))
    json.dump(sec, open(CACHE_SECTORES, "w"))
    return sec


def elegir(sc, n, tope, sectores, actuales=None, retener=None):
    """retener: un valor que ya esta en cartera se mantiene mientras siga
    entre los n*retener mejores (histeresis: menos rotacion y menos ordenes)."""
    if retener and actuales:
        puesto = sc.rank(ascending=False)
        quedan = [t for t in actuales if t in puesto.index and puesto[t] <= n * retener]
        if quedan:
            sc = sc.copy()
            sc[quedan] = sc.max() + 1 + sc[quedan]
    orden = sc.sort_values(ascending=False).index
    if not tope:
        return list(orden[:n])
    maximo = max(1, int(round(n * tope)))
    cuenta, elegidos = {}, []
    for t in orden:
        s = sectores.get(t, "Desconocido")
        if cuenta.get(s, 0) >= maximo and s != "Desconocido":
            continue
        elegidos.append(t)
        cuenta[s] = cuenta.get(s, 0) + 1
        if len(elegidos) == n:
            break
    return elegidos


def simular(fechas, cierres_ff, rets, sc_por_fecha, n, reparto, tope, obj_vol, sectores,
            freno=None, costes="ibkr", banda=0.0, estres=None, retener=None, expo_estres=0.5,
            stop_atr=None, penal_deslistada=0.0):
    """freno: si la cartera cae mas de este porcentaje desde su maximo, la
    exposicion se reduce a la mitad hasta que recupere ese maximo.
    costes: "ibkr" (por defecto, broker elegido por Borja) = Interactive Brokers;
    "tr" = Trade Republic (1 EUR por orden + 0,15 % por lado sobre
    5.000 EUR iniciales); "basico" = 0,10 % por lado sin coste fijo.
    banda: no se retoca un valor que sigue en cartera si su peso solo cambia
    menos que esto (ahorra ordenes de 1 EUR para ajustes pequenos)."""
    valor, curva, prev, giros = 1.0, [], pd.Series(dtype=float), []
    ordenes = []
    maximo = 1.0
    for i, d in enumerate(fechas[:-1]):
        sig = fechas[i + 1]
        sc = sc_por_fecha.get(d)
        if sc is None or not len(sc):
            continue
        actuales = [t for t in prev.index if prev[t] > 0] if len(prev) else None
        top = elegir(sc, n, tope, sectores, actuales, retener)
        r63 = rets.loc[:d, top].iloc[-63:]
        if reparto == "cap":
            cap = CAPS.get(d, pd.Series(dtype=float)).reindex(top)
            w = cap.fillna(cap.median() if cap.notna().any() else 1.0)
            w = w / w.sum()
        elif reparto == "inv_vol":
            v = r63.std().replace(0, np.nan)
            w = (1 / v).fillna(0)
            w = w / w.sum() if w.sum() > 0 else pd.Series(1 / len(top), index=top)
        else:
            w = pd.Series(1 / len(top), index=top)
        expo = 1.0
        maximo = max(maximo, valor)
        if freno and valor < maximo * (1 - freno):
            expo = 0.5
        if estres is not None:
            e = estres.loc[:d]
            if len(e) and bool(e.iloc[-1]):
                expo = expo_estres
        if obj_vol:
            vol = float((r63.fillna(0) @ w).std() * np.sqrt(252))
            if vol > 0:
                expo = min(1.0, obj_vol / vol)
        w = w * expo
        if banda and len(prev):
            sigue = [t for t in w.index if t in prev.index and prev[t] > 0
                     and abs(w[t] - prev[t]) < banda]
            if sigue:
                fijo = prev[sigue]
                resto = [t for t in w.index if t not in sigue]
                libre = max(expo - fijo.sum(), 0.0)
                wr = w[resto]
                wr = wr / wr.sum() * libre if wr.sum() > 0 else wr
                w = pd.concat([fijo, wr])
        delta = w.subtract(prev, fill_value=0).abs()
        giro = delta.sum()
        giros.append(giro)
        if costes in ("tr", "ibkr"):
            n_ord = int((delta > 1e-4).sum())
            ordenes.append(n_ord)
            fijo, spread = (ORDEN_EUR, SPREAD_TR) if costes == "tr" else (ORDEN_IBKR, SPREAD_IBKR)
            valor *= (1 - spread * giro)
            valor -= n_ord * fijo / CAPITAL_EUR
        else:
            valor *= (1 - L.COSTE * giro)
        tramo = cierres_ff.loc[d:sig, top]
        rel = tramo / tramo.iloc[0]
        parados = []
        if penal_deslistada:
            # si un valor deja de cotizar dentro del mes (salida del indice sin
            # precio posterior), se asume que se vendio con esta perdida extra
            for t in top:
                fin_t = ULTIMO_DIA.get(t)
                if fin_t is not None and d < fin_t < sig:
                    rel.loc[fin_t:, t] = rel.loc[fin_t, t] * (1 - penal_deslistada)
                    parados.append(t)
        if stop_atr:
            # salida si cae mas de k veces su movimiento diario medio (14 sesiones)
            atr = rets.loc[:d, top].abs().iloc[-14:].mean()
            umbral = 1 - stop_atr * atr
            for t in top:
                toca = rel[t] < umbral.get(t, -1)
                if toca.any():
                    f0 = toca.idxmax()
                    rel.loc[f0:, t] = rel.loc[f0, t]
                    parados.append(t)
        dia = (rel * w).sum(axis=1) + (1 - expo)
        for f, x in (valor * dia).iloc[1:].items():
            curva.append((f, x))
        deriva = w * rel.iloc[-1]
        efectivo = 1 - expo
        if parados:
            # lo vendido por stop queda en efectivo y paga su orden
            efectivo += float(deriva[parados].sum())
            if costes in ("tr", "ibkr"):
                fijo, spread = (ORDEN_EUR, SPREAD_TR) if costes == "tr" else (ORDEN_IBKR, SPREAD_IBKR)
                valor_fin = valor * dia.iloc[-1]
                coste = len(parados) * fijo / CAPITAL_EUR + spread * float(deriva[parados].sum()) * valor_fin
                dia = dia * (1 - coste / valor_fin) if valor_fin > 0 else dia
            deriva = deriva.drop(parados)
        tot = deriva.sum() + efectivo
        prev = deriva / tot if tot > 0 else w
        valor *= dia.iloc[-1]
    if not curva:
        return None
    s = pd.Series(dict(curva)).sort_index()
    return pd.concat([pd.Series({fechas[0]: 1.0}), s]), float(np.mean(giros))


def spy_vol_objetivo(fechas, bench):
    """Referencia: el propio SPY con el mismo objetivo de volatilidad."""
    r = bench.pct_change()
    valor, curva = 1.0, []
    for i, d in enumerate(fechas[:-1]):
        vol = float(r.loc[:d].iloc[-63:].std() * np.sqrt(252))
        expo = min(1.0, OBJ_VOL / vol) if vol > 0 else 1.0
        tramo = bench.loc[d:fechas[i + 1]]
        dia = expo * tramo / tramo.iloc[0] + (1 - expo)
        for f, x in (valor * dia).iloc[1:].items():
            curva.append((f, x))
        valor *= dia.iloc[-1]
    s = pd.Series(dict(curva)).sort_index()
    return pd.concat([pd.Series({fechas[0]: 1.0}), s])


def preparar():
    """Carga datos y calcula notas, IC y pesos adaptativos. Devuelve un dict."""
    print("Datos...")
    datos, bench_df, comp, _ = cargar_datos_historicos("2014-01-01")
    cierres = pd.DataFrame({t: d["Close"] for t, d in datos.items()}).sort_index()
    _ult = cierres.apply(lambda c: c.last_valid_index())
    ULTIMO_DIA.update({t: f for t, f in _ult.items() if f is not None and f < cierres.index[-1] - pd.Timedelta(days=10)})
    L.VOLUMENES = pd.DataFrame({t: d["Volume"] for t, d in datos.items() if "Volume" in d}).sort_index()
    bench = bench_df["Close"].reindex(cierres.index).ffill().dropna()
    cierres = cierres.loc[bench.index]
    cierres_ff = cierres.ffill()
    rets = cierres.pct_change()
    mascara = mascara_pertenencia(comp, cierres.index, list(cierres.columns))
    ini, fin = L.TRAMOS["largo"]
    m = mascara.loc[ini:fin]
    tickers = sorted(c for c in m.columns if m[c].any())
    sec = L.cargar_sec(tickers)
    ins = L.cargar_insiders(pd.Timestamp(ini) - pd.Timedelta(days=120), fin)
    yh = L.cargar_yahoo(tickers)
    sectores = cargar_sectores(tickers)

    todas = L.fechas_mensuales(cierres.index, ini, fin)
    notas = {}
    for d in todas:
        n, _ = L.notas_en(d, cierres, mascara, sec, ins, yh)
        if n is not None:
            notas[d] = n
    ic = L.serie_ic(todas, notas, cierres_ff)
    adapt = L.pesos_adaptativos(todas, ic)
    scores = {
        "adaptativo": {d: L.combinar(notas[d], adapt[d].to_dict()) for d in notas},
        "iguales": {d: L.combinar(notas[d], {f: 1 for f in L.PESOS}) for d in notas},
    }
    CAPS.update({d: n["_cap"] for d, n in notas.items()})
    return dict(bench=bench, cierres=cierres, cierres_ff=cierres_ff, rets=rets,
                sectores=sectores, todas=todas, notas=notas, ic=ic, adapt=adapt,
                scores=scores)


def analisis_fuentes(todas, notas, cierres_ff):
    """Al estilo alphalens: para cada fuente, IC a 1, 3 y 6 meses y
    rentabilidad mensual media de cada quintil (Q1 = peor nota, Q5 = mejor)."""
    tramos = {"disenyo": L.TRAMOS["disenyo"], "validacion": L.TRAMOS["validacion"],
              "24m": L.TRAMOS["24m"]}
    out = {}
    for f in L.TODAS:
        out[f] = {}
        for t, (a, b) in tramos.items():
            fechas = [d for d in todas if pd.Timestamp(a) <= d <= pd.Timestamp(b)]
            ics = {1: [], 3: [], 6: []}
            quint = []
            for i, d in enumerate(fechas):
                if d not in notas:
                    continue
                s = notas[d][f]
                if f == "directivos":
                    s = s.where(s > 0)
                s = s.dropna()
                if len(s) < 50 or s.nunique() < 5:
                    continue
                for h in (1, 3, 6):
                    j = todas.index(d) + h
                    if j < len(todas) and todas[j] <= pd.Timestamp(b) + pd.Timedelta(days=200):
                        r = cierres_ff.loc[todas[j], s.index] / cierres_ff.loc[d, s.index] - 1
                        ics[h].append(L.spearman(s, r))
                j = todas.index(d) + 1
                if j < len(todas):
                    r = cierres_ff.loc[todas[j], s.index] / cierres_ff.loc[d, s.index] - 1
                    q = pd.qcut(s.rank(method="first"), 5, labels=False)
                    quint.append(r.groupby(q).mean())
            res = {f"ic_{h}m": (round(float(np.nanmean(v)), 4) if len(v) else None)
                   for h, v in ics.items()}
            if quint:
                qm = pd.concat(quint, axis=1).mean(axis=1)
                res["quintiles_mensual_%"] = [round(100 * float(x), 2) for x in qm.values]
                res["q5_menos_q1_anual_%"] = round(100 * 12 * float(qm.iloc[-1] - qm.iloc[0]), 1)
            out[f][t] = res
    print("\n=== ANALISIS POR FUENTE (IC 1m/3m/6m y Q5-Q1 anual) ===")
    for f, v in out.items():
        print(f"  {f:<20} " + " | ".join(
            f"{t}: {x.get('ic_1m')}/{x.get('ic_3m')}/{x.get('ic_6m')} Q5-Q1 {x.get('q5_menos_q1_anual_%')}%"
            for t, x in v.items()))
    return out


def ultimos_meses(fechas, cierres_ff, rets, sc, cfg, sectores, bench):
    """Mes a mes de los ultimos 12 meses: que tenia el modelo y como le fue."""
    filas = []
    fechas = fechas[-13:]
    for i, d in enumerate(fechas[:-1]):
        sig = fechas[i + 1]
        r = simular([d, sig], cierres_ff, rets, sc, cfg[1], cfg[2], cfg[3], None, sectores)
        if r is None:
            continue
        top = elegir(sc[d], cfg[1], cfg[3], sectores)
        rv = (cierres_ff.loc[sig, top] / cierres_ff.loc[d, top] - 1).sort_values()
        filas.append({"mes": str(sig.date())[:7],
                      "modelo_%": round(100 * float(r[0].iloc[-1] - 1), 2),
                      "spy_%": round(100 * float(bench.loc[sig] / bench.loc[d] - 1), 2),
                      "cartera": top,
                      "mejor": f"{rv.index[-1]} {100 * rv.iloc[-1]:+.1f}%",
                      "peor": f"{rv.index[0]} {100 * rv.iloc[0]:+.1f}%"})
    print("\n=== ULTIMOS 12 MESES, MES A MES ===")
    for f in filas:
        print(f"  {f['mes']}  modelo {f['modelo_%']:>6}%  SPY {f['spy_%']:>6}%  "
              f"mejor {f['mejor']:<14} peor {f['peor']:<14} {', '.join(f['cartera'])}")
    return filas


def ventanas_versiones(ctx, extra=None):
    """Fase 7: cada version del historial recalculada sobre 1, 2, 5 y 10 anos
    hasta el ultimo mes de 'ctx'. Escribe public/data/versiones_ventanas.json."""
    bench, cierres_ff, rets, sectores = ctx["bench"], ctx["cierres_ff"], ctx["rets"], ctx["sectores"]
    todas, scores = ctx["todas"], ctx["scores"]
    print("\n=== FASE 7: VERSIONES EN 1, 2, 5 Y 10 ANOS ===")
    sma = bench.rolling(200).mean()
    bajista = (bench < sma).dropna()
    pesos_v1 = {"tendencia": 25, "calidad": 20, "resultados": 20, "valoracion": 10, "directivos": 10}
    sc_v1 = {d: L.combinar(ctx["notas"][d], pesos_v1) for d in ctx["notas"]}
    specs = {
        "1.0": (sc_v1, 10, "igual", None, dict(costes="basico", estres=bajista, expo_estres=0.0)),
        "1.1": (scores["iguales"], 10, "igual", None, dict(costes="basico")),
        "2.1": (scores["adaptativo"], 10, "inv_vol", 0.3, dict(costes="basico")),
        "3.0": (scores["adaptativo"], 20, "inv_vol", None, dict(costes="basico")),
        "4.0": (scores["iguales"], 10, "igual", 0.3, dict(costes="tr")),
        "4.1": (scores["iguales"], 10, "igual", 0.3, dict(costes="tr", retener=2, banda=0.02)),
        "4.2": (scores["iguales"], 10, "igual", 0.3, dict(costes="ibkr", retener=2, banda=0.02)),
        "4.3": (scores["iguales"], 10, "inv_vol", 0.3, dict(costes="ibkr", retener=2, banda=0.02)),
    }
    fin_v = todas[-1]
    ventanas = {}
    for años in (1, 2, 5, 10):
        ini_v = fin_v - pd.DateOffset(years=años)
        ventanas[años] = [d for d in todas if d >= ini_v]
    por_version = {"fin": str(pd.Timestamp(fin_v).date()), "spy": {}, "versiones": {}}
    for años, fv in ventanas.items():
        sp = bench.loc[fv[0]:fv[-1]]
        por_version["spy"][f"{años}a"] = L.metricas(sp / sp.iloc[0])
    for v, (sc_v, n_v, rep_v, tope_v, kw_v) in specs.items():
        fila = {}
        for años, fv in ventanas.items():
            r = simular(fv, cierres_ff, rets, sc_v, n_v, rep_v, tope_v, None, sectores, **kw_v)
            fila[f"{años}a"] = L.metricas(r[0]) if r else None
        por_version["versiones"][v] = fila
        print(f"  v{v:<4} " + " | ".join(f"{k}: {m['cagr']}%/{m['dd']}%" for k, m in fila.items() if m))
    print("  SPY   " + " | ".join(f"{k}: {m['cagr']}%/{m['dd']}%" for k, m in por_version["spy"].items()))
    ruta_v = os.path.join(DIR, "..", "public", "data", "versiones_ventanas.json")
    with open(ruta_v, "w") as f:
        json.dump(dict(por_version, **(extra or {})), f, indent=1)

    return por_version


def main():
    ctx = preparar()
    bench, cierres_ff, rets, sectores = (ctx["bench"], ctx["cierres_ff"], ctx["rets"],
                                         ctx["sectores"])
    todas, ic, adapt, scores = ctx["todas"], ctx["ic"], ctx["adapt"], ctx["scores"]
    print("\n=== IC A 1 MES POR FUENTE ===")
    tabla_ic = {}
    for t, (a, b) in L.TRAMOS.items():
        sub = ic[(ic.index >= pd.Timestamp(a)) & (ic.index < pd.Timestamp(b))]
        tabla_ic[t] = {f: L.resumen_ic(sub[f].values) for f in L.TODAS}
        print(f"  {t:<11} " + "  ".join(
            f"{f} {v['media'] if v['media'] is not None else '-'} (t {v['t']})"
            for f, v in tabla_ic[t].items()))
    print("  Pesos adaptativos hoy: " + ", ".join(
        f"{k} {100 * v:.0f}%" for k, v in adapt[todas[-1]].items()))

    rejilla = list(itertools.product(["adaptativo", "iguales"], [10, 20, 30],
                                     ["igual", "inv_vol", "cap"], [None, 0.3], [None]))
    tramos = {k: [d for d in todas if pd.Timestamp(a) <= d <= pd.Timestamp(b)]
              for k, (a, b) in L.TRAMOS.items()}

    def correr(cfg, fechas):
        nota, n, rep, tope, ov = cfg
        r = simular(fechas, cierres_ff, rets, scores[nota], n, rep, tope, ov, sectores)
        if r is None:
            return None
        mm = L.metricas(r[0])
        mm["calmar"] = round(mm["cagr"] / abs(mm["dd"]), 3) if mm["dd"] else None
        mm["rotacion"] = round(100 * r[1], 0)
        return mm

    def etq(cfg):
        nota, n, rep, tope, ov = cfg
        return (f"{nota[:5]}|n{n}|{rep}|{'sect30' if tope else 'sinsect'}"
                f"|{'vol15' if ov else 'sinvol'}")

    print("\n=== FASE 1: DISENYO 2016-2022 ===")
    dis = {}
    for cfg in rejilla:
        dis[etq(cfg)] = (cfg, correr(cfg, tramos["disenyo"]))
    orden = sorted(dis.items(), key=lambda kv: -(kv[1][1]["calmar"] or -9))
    print(f"  {'config':<42} {'anual':>7} {'caida':>7} {'sharpe':>7} {'calmar':>7}")
    for k, (_, mm) in orden:
        print(f"  {k:<42} {mm['cagr']:>6}% {mm['dd']:>6}% {mm['sharpe']:>7} {mm['calmar']:>7}")

    refs = {}
    for t, fechas in tramos.items():
        b = bench.loc[fechas[0]:fechas[-1]]
        refs[t] = {"SPY": L.metricas(b / b.iloc[0]),
                   "SPY objetivo vol 15%": L.metricas(spy_vol_objetivo(fechas, bench))}
    print(f"\n  Referencias disenyo: " + "; ".join(
        f"{k} {v['cagr']}% / {v['dd']}%" for k, v in refs["disenyo"].items()))

    finalistas = [k for k, _ in orden[:5]]
    print("\n=== FASE 2: FINALISTAS EN DATOS NO USADOS ===")
    res = {}
    for t in ("validacion", "24m", "largo"):
        print(f"\n  -- {t} -- referencias: " + "; ".join(
            f"{k} {v['cagr']}% / {v['dd']}%" for k, v in refs[t].items()))
        res[t] = {}
        for k in finalistas:
            mm = correr(dis[k][0], tramos[t])
            res[t][k] = mm
            ok = mm["cagr"] > refs[t]["SPY"]["cagr"] and mm["dd"] > refs[t]["SPY"]["dd"]
            print(f"  {k:<42} {mm['cagr']:>6}% {mm['dd']:>6}% {mm['sharpe']:>7}"
                  f"  {'BATE AL SPY' if ok else ''}")

    ganadores = [k for k in finalistas
                 if res["validacion"][k]["cagr"] > refs["validacion"]["SPY"]["cagr"]
                 and res["validacion"][k]["dd"] > refs["validacion"]["SPY"]["dd"]]
    print("\n=== VEREDICTO ===")
    if ganadores:
        print(f"  Superan el criterio en validacion: {', '.join(ganadores)}")
    else:
        print("  Ninguna finalista bate al SPY con menos caida en validacion.")

    # Configuracion recomendada para la cartera en sombra: la primera que
    # supera el criterio; si ninguna, la finalista con mejor Sharpe en
    # validacion (se sigue midiendo, no se da por buena).
    elegida = ganadores[0] if ganadores else max(
        finalistas, key=lambda k: res["validacion"][k]["sharpe"])
    nota_c, n_c, rep_c, tope_c, _ = dis[elegida][0]
    recomendada = {"etiqueta": elegida, "notas": nota_c, "n": n_c, "reparto": rep_c,
                   "tope": tope_c, "retener": 2, "banda": 0.02,
                   "supera_criterio": bool(ganadores)}
    print(f"  Recomendada para la cartera en sombra: {elegida}")

    # Fase 3: freno de caidas (regla de riesgo que solo puede endurecer)
    print("\n=== FASE 3: FRENO DE CAIDAS (-15% -> mitad de exposicion) ===")
    cfg = dis[elegida][0]
    frenos = {}
    for t in ("disenyo", "validacion", "24m", "largo"):
        fila = {}
        for fr in (None, 0.15, 0.10):
            r = simular(tramos[t], cierres_ff, rets, scores[cfg[0]], cfg[1], cfg[2], cfg[3],
                        None, sectores, freno=fr)
            fila[f"freno_{int(100 * fr) if fr else 0}"] = L.metricas(r[0])
        frenos[t] = fila
        print(f"  {t:<11} " + " | ".join(f"{k}: {v['cagr']}%/{v['dd']}%" for k, v in fila.items()))

    # Fase 4: costes reales de Trade Republic y banda de no-rebalanceo
    print("\n=== FASE 4: COSTES POR BROKER (IBKR por defecto; TR 1 EUR/orden + 0,15%) SOBRE 5.000 EUR ===")
    costes_tr = {}
    for n_ in sorted({10, 20, cfg[1]}):
        for etiqueta, kw in (("basico", {"costes": "basico"}), ("tr", {"costes": "tr"}),
                             ("tr_banda2", {"costes": "tr", "banda": 0.02}),
                             ("tr_retener2", {"costes": "tr", "retener": 2}),
                             ("tr_retener3", {"costes": "tr", "retener": 3}),
                             ("tr_ret2_banda2", {"costes": "tr", "retener": 2, "banda": 0.02}),
                             ("ibkr", {"costes": "ibkr"}),
                             ("ibkr_ret2_banda2", {"costes": "ibkr", "retener": 2, "banda": 0.02})):
            fila = {}
            for t in ("validacion", "24m", "largo"):
                r = simular(tramos[t], cierres_ff, rets, scores[cfg[0]], n_, cfg[2], cfg[3],
                            None, sectores, **kw)
                m = L.metricas(r[0])
                m["rotacion"] = round(100 * r[1], 0)
                fila[t] = m
            costes_tr[f"n{n_}|{etiqueta}"] = fila
            print(f"  n{n_:<3} {etiqueta:<10} " + " | ".join(
                f"{t}: {v['cagr']}%/{v['dd']}% rot {v['rotacion']}%" for t, v in fila.items()))

    # Fase 5: estres de credito (FRED BAA10Y sube > 0,5 pp en 3 meses -> mitad)
    filtro_credito = None
    try:
        import macro_fred
        est = macro_fred.riesgo_credito("2014-01-01")
    except Exception as e:
        print(f"  FRED no disponible: {type(e).__name__} {e}")
        est = None
    if est is not None:
        print("\n=== FASE 5: FILTRO DE ESTRES DE CREDITO (FRED BAA10Y) ===")
        filtro_credito = {}
        for t in ("disenyo", "validacion", "24m", "largo"):
            fila = {}
            for etq, e_ in (("sin_filtro", None), ("con_filtro", est)):
                r = simular(tramos[t], cierres_ff, rets, scores[cfg[0]], cfg[1], cfg[2], cfg[3],
                            None, sectores, estres=e_)
                fila[etq] = L.metricas(r[0])
            dias = est.loc[tramos[t][0]:tramos[t][-1]]
            fila["pct_dias_estres"] = round(100 * float(dias.mean()), 1) if len(dias) else None
            filtro_credito[t] = fila
            print(f"  {t:<11} sin: {fila['sin_filtro']['cagr']}%/{fila['sin_filtro']['dd']}% | "
                  f"con: {fila['con_filtro']['cagr']}%/{fila['con_filtro']['dd']}% | "
                  f"dias en estres {fila['pct_dias_estres']}%")

    # Informe quantstats del modelo recomendado frente al SPY (2016-hoy)
    try:
        import quantstats as qs
        r = simular(tramos["largo"], cierres_ff, rets, scores[cfg[0]], cfg[1], cfg[2],
                    cfg[3], None, sectores)
        rm = r[0].pct_change().dropna()
        rb = bench.reindex(r[0].index).pct_change().dropna()
        rm.index = pd.to_datetime(rm.index)
        rb.index = pd.to_datetime(rb.index)
        ruta = os.path.join(DIR, "..", "public", "informes", "multifuente_backtest.html")
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        qs.reports.html(rm, benchmark=rb, output=ruta,
                        title=f"Modelo multifuente ({elegida}) frente al SPY")
        print(f"  Informe quantstats: {ruta}")
    except Exception as e:
        print(f"  quantstats no disponible: {type(e).__name__} {e}")

    # Fase 6: candidatas a v4.4. Misma cartera recomendada (con retencion y
    # banda), cambiando solo la mezcla de fuentes. Se decide por el DISENYO.
    print("\n=== FASE 6: MEZCLAS CANDIDATAS (decidir por disenyo 2016-2022) ===")
    base_pesos = {f: 1 for f in L.PESOS}
    mezclas = {"actual": base_pesos,
               "sin_calidad": {f: 1 for f in L.PESOS if f != "calidad"},
               "calidad_es_rentab_bruta": {**{f: 1 for f in L.PESOS if f != "calidad"},
                                           "rentabilidad_bruta": 1}}
    for s_ in L.SOMBRA:
        mezclas[f"mas_{s_}"] = {**base_pesos, s_: 1}
    candidatas = {}
    for nombre_m, pesos_m in mezclas.items():
        sc_m = {d: L.combinar(ctx["notas"][d].reindex(columns=sorted(set(ctx["notas"][d].columns) | set(pesos_m))),
                              pesos_m) for d in ctx["notas"]}
        fila = {}
        for t in ("disenyo", "validacion", "24m", "largo"):
            r = simular(tramos[t], cierres_ff, rets, sc_m, cfg[1], cfg[2], cfg[3], None, sectores,
                        retener=2, banda=0.02)
            fila[t] = L.metricas(r[0])
        candidatas[nombre_m] = fila
        print(f"  {nombre_m:<30} " + " | ".join(f"{t}: {v['cagr']}%/{v['dd']}%" for t, v in fila.items()))

    # Fase 7: cada version del historial, recalculada con los datos actuales en
    # ventanas de 1, 2, 5 y 10 anos hasta hoy, frente al SPY (para la web).
    ventanas_versiones(ctx)

    # Fase 8: stop por volatilidad (ATR aproximado) frente a la rotacion mensual
    print("\n=== FASE 8: STOP POR VOLATILIDAD (salida si cae k x movimiento diario medio) ===")
    stops = {}
    for k in (None, 2, 3, 4, 6):
        fila = {}
        for t in ("disenyo", "validacion", "24m", "largo"):
            r = simular(tramos[t], cierres_ff, rets, scores[cfg[0]], cfg[1], cfg[2], cfg[3], None,
                        sectores, retener=2, banda=0.02, stop_atr=k)
            fila[t] = L.metricas(r[0])
        stops[f"k{k or 0}"] = fila
        print(f"  stop k={k or 'sin':<4} " + " | ".join(f"{t}: {v['cagr']}%/{v['dd']}%" for t, v in fila.items()))

    # Fase 9: auditoria de la v4.3
    print("\n=== FASE 9: AUDITORIA v4.3 ===")
    print(f"  Valores que dejan de cotizar en el historico: {len(ULTIMO_DIA)}")
    auditoria = {"penal_deslistadas": {}}
    for pen in (0.0, 0.3, 0.5, 1.0):
        fila = {}
        for t in ("disenyo", "validacion", "24m", "largo"):
            r = simular(tramos[t], cierres_ff, rets, scores[cfg[0]], cfg[1], cfg[2], cfg[3], None,
                        sectores, retener=2, banda=0.02, penal_deslistada=pen)
            fila[t] = L.metricas(r[0])
        auditoria["penal_deslistadas"][f"{int(pen * 100)}%"] = fila
        print(f"  deslistada pierde {int(pen * 100):>3}% extra: " + " | ".join(
            f"{t}: {v['cagr']}%/{v['dd']}%" for t, v in fila.items()))
    try:
        import pickle
        yh_aud = pd.read_pickle(L.CACHE_YAHOO)
        dens = L.densidad_yahoo(yh_aud)
        auditoria["densidad_yahoo"] = dens
        print("  Filas de Yahoo por ano (recomendaciones): " + ", ".join(f"{k}: {v}" for k, v in dens["recomendaciones"].items() if k >= 2012))
        print("  Filas de Yahoo por ano (sorpresas): " + ", ".join(f"{k}: {v}" for k, v in dens["sorpresas"].items() if k >= 2012))
    except Exception as e:
        print(f"  densidad Yahoo no disponible: {e}")
    # carcasa sin ranking: misma construccion con la nota de UNA sola fuente o al azar
    rng = np.random.default_rng(7)
    carcasa = []
    for _ in range(100):
        sc_r = {d: pd.Series(rng.random(len(n)), index=n.index) for d, n in ctx["notas"].items()}
        fila = {}
        for t in ("disenyo", "validacion", "24m"):
            r = simular(tramos[t], cierres_ff, rets, sc_r, cfg[1], cfg[2], cfg[3], None, sectores,
                        retener=2, banda=0.02)
            fila[t] = L.metricas(r[0])
        carcasa.append(fila)
    resumen_c = {t: {"cagr_mediana": round(float(np.median([c[t]["cagr"] for c in carcasa])), 1),
                     "dd_mediana": round(float(np.median([c[t]["dd"] for c in carcasa])), 1)}
                 for t in ("disenyo", "validacion", "24m")}
    auditoria["carcasa_al_azar"] = resumen_c
    # cartera mas diversificada: 15 valores, retencion hasta el puesto 30, max 25 % por sector
    fila15 = {}
    for t in ("disenyo", "validacion", "24m", "largo"):
        r = simular(tramos[t], cierres_ff, rets, scores[cfg[0]], 15, cfg[2], 0.25, None, sectores,
                    retener=2, banda=0.02)
        fila15[t] = L.metricas(r[0])
    auditoria["n15_sect25"] = fila15
    print("  n15 | retener 30 | sect25: " + " | ".join(f"{t}: {v['cagr']}%/{v['dd']}%" for t, v in fila15.items()))
    # rentabilidad en euros (lo que ve un inversor espanol)
    try:
        import yfinance as yf
        fx = yf.download("EURUSD=X", start="2015-01-01", auto_adjust=True, progress=False)["Close"]
        fx = (fx.iloc[:, 0] if hasattr(fx, "columns") else fx).dropna()
        eur = {}
        for t in ("validacion", "24m", "largo"):
            r = simular(tramos[t], cierres_ff, rets, scores[cfg[0]], cfg[1], cfg[2], cfg[3], None,
                        sectores, retener=2, banda=0.02)
            c = r[0]
            f_ = fx.reindex(c.index).ffill().bfill()
            sp = bench.reindex(c.index).ffill()
            eur[t] = {"modelo_usd": L.metricas(c), "modelo_eur": L.metricas(c / f_),
                      "spy_usd": L.metricas(sp), "spy_eur": L.metricas(sp / f_)}
            print(f"  EUR {t:<11} modelo {eur[t]['modelo_eur']['cagr']}%/{eur[t]['modelo_eur']['dd']}% "
                  f"(USD {eur[t]['modelo_usd']['cagr']}%) | SPY {eur[t]['spy_eur']['cagr']}%/{eur[t]['spy_eur']['dd']}% "
                  f"(USD {eur[t]['spy_usd']['cagr']}%)")
        auditoria["en_euros"] = eur
    except Exception as e:
        print(f"  EUR no disponible: {type(e).__name__} {e}")
    print("  Carcasa al azar (misma construccion, notas aleatorias), mediana de 100: " + " | ".join(
        f"{t}: {v['cagr_mediana']}%/{v['dd_mediana']}%" for t, v in resumen_c.items()))

    # Fase 10: lo que queda en el bolsillo de un residente en Espana
    print("\n=== FASE 10: DESPUES DE IRPF (FIFO en EUR) FRENTE A UN FONDO INDEXADO ===")
    try:
        import fiscalidad_espana as FE
        fiscal = FE.comparar(todas, cierres_ff, rets, scores[cfg[0]], sectores, bench, elegir)
        r_chk = simular(tramos["validacion"], cierres_ff, rets, scores[cfg[0]], cfg[1], cfg[2], cfg[3], None,
                        sectores, retener=2, banda=0.02)
        m_chk = FE.simular_neto(tramos["validacion"], cierres_ff, rets, scores[cfg[0]], sectores,
                                FE.cambio_eurusd()[0], elegir)
        c = m_chk["curva_bruta"]
        fiscal["control_replica"] = {"simular_cagr_usd": L.metricas(r_chk[0])["cagr"],
                                     "replica_bruta_cagr_eur": L.metricas(c)["cagr"]}
        print(f"  Control: motor normal {fiscal['control_replica']['simular_cagr_usd']}% USD | replica con "
              f"acciones {fiscal['control_replica']['replica_bruta_cagr_eur']}% EUR antes de impuestos")
    except Exception as e:
        import traceback
        traceback.print_exc()
        fiscal = {"error": f"{type(e).__name__}: {e}"}

    fuentes = analisis_fuentes(todas, ctx["notas"], cierres_ff)
    meses = ultimos_meses(todas, cierres_ff, rets, scores[cfg[0]], cfg, sectores, bench)

    salida = {"recomendada": recomendada, "frenos": frenos, "costes_tr": costes_tr,
              "filtro_credito": filtro_credito, "candidatas": candidatas, "stops_atr": stops, "auditoria": auditoria, "fiscal_espana": fiscal, "analisis_fuentes": fuentes,
              "ultimos_meses": meses, "generado": pd.Timestamp.now(tz="UTC").isoformat(),
              "disenyo": {k: v[1] for k, v in dis.items()},
              "finalistas": finalistas, "resultados": res, "referencias": refs,
              "ganadores": ganadores, "ic": tabla_ic,
              "pesos_hoy": adapt[todas[-1]].round(3).to_dict()}
    with open(SALIDA, "w") as f:
        json.dump(salida, f, indent=1, default=str)
    print(f"\nGuardado {SALIDA}")


if __name__ == "__main__":
    main()
