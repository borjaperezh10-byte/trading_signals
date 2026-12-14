"""
=============================================================================
 LABORATORIO DE ROBUSTEZ  --  ¿es habilidad o suerte?
=============================================================================

 Toma la configuracion recomendada por el laboratorio de cartera y la
 somete a tres pruebas:

 1. AZAR. 300 carteras que eligen 10 valores al azar cada mes con las
    MISMAS reglas (reparto por volatilidad, tope por sector, costes). Si el
    modelo no queda claramente por encima de la mayoria, sus notas no
    aportan nada que no aporte el azar.

 2. NUCLEO Y SATELITE. Mezclas de SPY y modelo (70/30, 50/50, 30/70).
    Si el modelo se correlaciona poco con el indice, una mezcla puede
    tener menos caida que el SPY solo con rentabilidad parecida.

 3. CONTRASTE SIN SESGO. Factores academicos de Ken French (base CRSP,
    que SI incluye empresas deslistadas): valor (HML), rentabilidad (RMW),
    inversion (CMA) y momentum (Mom), antes y despues de 2015. Dice si la
    ventaja de la valoracion que vemos es real o un efecto de nuestros datos.
=============================================================================
"""

import io
import json
import os
import zipfile

import numpy as np
import pandas as pd

import lab_multifuente as L
from lab_cartera import preparar, simular

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "..", "public", "data", "lab_robustez.json")
RUTA_LAB = os.path.join(DIR, "..", "public", "data", "lab_cartera.json")
N_AZAR = 300

URL_FF = ("https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
          "F-F_Research_Data_5_Factors_2x3_CSV.zip")
URL_MOM = ("https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
           "F-F_Momentum_Factor_CSV.zip")


def leer_french(url):
    import requests
    r = requests.get(url, timeout=120, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(r.content))
    texto = z.read(z.namelist()[0]).decode("latin-1").splitlines()
    filas, cab = [], None
    for linea in texto:
        partes = [p.strip() for p in linea.split(",")]
        if cab is None and len(partes) > 1 and partes[0] == "" and partes[1]:
            cab = partes[1:]
            continue
        if cab is not None:
            if len(partes) >= 2 and len(partes[0]) == 6 and partes[0].isdigit():
                filas.append([partes[0]] + partes[1:len(cab) + 1])
            elif filas:
                break   # fin de la tabla mensual (empieza la anual)
    df = pd.DataFrame(filas, columns=["mes"] + cab).set_index("mes").astype(float) / 100
    df.index = pd.to_datetime(df.index, format="%Y%m")
    return df


def contraste_french():
    try:
        ff = leer_french(URL_FF).join(leer_french(URL_MOM), how="inner")
    except Exception as e:
        print(f"  Ken French no disponible: {type(e).__name__} {e}")
        return None
    ff.columns = [c.strip() for c in ff.columns]
    tramos = {"1963-2015": ("1963-07-01", "2015-12-31"),
              "2016-hoy": ("2016-01-01", "2030-01-01"),
              "2023-hoy": ("2023-01-01", "2030-01-01")}
    out = {}
    print(f"\n  {'factor':<8}" + "".join(f"{t:>14}" for t in tramos))
    for f in ("HML", "RMW", "CMA", "Mom"):
        if f not in ff:
            continue
        fila = {}
        for t, (a, b) in tramos.items():
            s = ff.loc[a:b, f]
            fila[t] = round(100 * float(s.mean() * 12), 1)
        out[f] = fila
        print(f"  {f:<8}" + "".join(f"{v:>13}%" for v in fila.values()))
    print("  (rentabilidad anual media de comprar el quintil alto y vender el bajo)")
    return out


EULER = 0.5772156649015329
ENSAYOS_DECLARADOS = 366   # +1 emision neta de acciones en sombra (busqueda semanal 14-dic-2026); +2 aspirantes en vivo (10-dic-2026); ~350 en 9 versiones + 6 de la ablacion de "resultados" + 4 del PEAD con volumen


def mensual(curva):
    return curva.groupby(curva.index.to_period("M")).last().pct_change().dropna()


def dsr(r, n_eff, var_sr_anual):
    """DSR con el Sharpe en escala MENSUAL (no anualizado), asimetria y
    curtosis total. Devuelve la confianza de que el Sharpe real supera al
    maximo esperado por azar entre n_eff ensayos independientes."""
    from scipy.stats import norm, skew, kurtosis
    r = pd.Series(r).dropna().astype(float)
    T = len(r)
    sr = r.mean() / r.std(ddof=1)
    g3 = float(skew(r, bias=False))
    g4 = float(kurtosis(r, fisher=False, bias=False))
    var_m = var_sr_anual / 12
    sr0 = 0.0
    if n_eff > 1 and var_m > 0:
        sr0 = np.sqrt(var_m) * ((1 - EULER) * norm.ppf(1 - 1 / n_eff) + EULER * norm.ppf(1 - 1 / (n_eff * np.e)))
    se = np.sqrt(max(1 - g3 * sr + (g4 - 1) / 4 * sr ** 2, 1e-8) / (T - 1))
    z = (sr - sr0) / se
    return {"meses": T, "n_eff": round(float(n_eff), 1), "sharpe_anual": round(float(sr * np.sqrt(12)), 3),
            "liston_azar_anual": round(float(sr0 * np.sqrt(12)), 3), "asimetria": round(g3, 3),
            "curtosis": round(g4, 3), "psr_vs_0_%": round(100 * float(norm.cdf(sr / se)), 1),
            "dsr_%": round(100 * float(norm.cdf(z)), 1), "aprueba_95": bool(norm.cdf(z) >= 0.95)}


def dsr_completo(ctx, correr, sc_modelo, tramos, rec):
    """Rehace una muestra representativa de los ensayos (rejilla de cartera,
    retencion/banda y mezclas con cada fuente en sombra) para medir cuanto se
    parecen entre si (correlacion media) y cuanto varian sus Sharpes. Con eso
    estima los ensayos INDEPENDIENTES efectivos de los ~350 declarados."""
    import itertools
    fechas = tramos["validacion"]
    curvas = {}
    for nota, n, rep, tope in itertools.product(["adaptativo", "iguales"], [10, 20, 30],
                                                 ["igual", "inv_vol", "cap"], [None, 0.3]):
        r = simular(fechas, ctx["cierres_ff"], ctx["rets"], ctx["scores"][nota], n, rep, tope, None,
                    ctx["sectores"])
        if r is not None:
            curvas[f"{nota}|n{n}|{rep}|{tope}"] = mensual(r[0])
    for ret, banda in itertools.product([None, 2, 3], [0.0, 0.02]):
        r = simular(fechas, ctx["cierres_ff"], ctx["rets"], sc_modelo, rec["n"], rec["reparto"], rec["tope"],
                    None, ctx["sectores"], retener=ret, banda=banda)
        curvas[f"v43|ret{ret}|banda{banda}"] = mensual(r[0])
    for f in L.SOMBRA:
        sc = {d: L.combinar(n, {**{k: 1 for k in L.PESOS}, f: 1}) for d, n in ctx["notas"].items()
              if f in n.columns}
        r = correr(sc, fechas)
        if r is not None:
            curvas[f"mas_{f}"] = mensual(r[0])
    df = pd.DataFrame(curvas).dropna()
    c = df.corr().values
    rho = float(np.clip(np.nanmean(c[np.triu_indices(len(c), 1)]), 0, 0.9999))
    sr = df.mean() / df.std(ddof=1) * np.sqrt(12)
    var_sr = float(sr.var(ddof=1))
    n_eff = 1 + (1 - rho) * (ENSAYOS_DECLARADOS - 1)
    print(f"  Ensayos rehechos: {df.shape[1]} | correlacion media {rho:.2f} | desviacion de Sharpes "
          f"{np.sqrt(var_sr):.2f} | ensayos independientes efectivos de {ENSAYOS_DECLARADOS}: {n_eff:.0f}")
    out = {"ensayos_declarados": ENSAYOS_DECLARADOS, "ensayos_rehechos": int(df.shape[1]),
           "correlacion_media": round(rho, 3), "desv_sharpe_ensayos": round(float(np.sqrt(var_sr)), 3),
           "n_eff": round(n_eff, 1)}
    for t in ("validacion", "largo"):
        r = mensual(correr(sc_modelo, tramos[t])[0])
        out[t] = dsr(r, n_eff, var_sr)
        out[t]["sensibilidad"] = {str(k): dsr(r, k, var_sr)["dsr_%"] for k in (25, 50, 100, 200, 350)}
        print(f"  {t}: Sharpe {out[t]['sharpe_anual']} frente a liston {out[t]['liston_azar_anual']} -> DSR "
              f"{out[t]['dsr_%']}% ({'APRUEBA' if out[t]['aprueba_95'] else 'no aprueba'} el 95%); "
              f"sensibilidad {out[t]['sensibilidad']}")
    return out


def main():
    ctx = preparar()
    lab = json.load(open(RUTA_LAB)) if os.path.exists(RUTA_LAB) else {}
    rec = lab.get("recomendada") or {"notas": "adaptativo", "n": 10,
                                     "reparto": "inv_vol", "tope": 0.3}
    print(f"\nConfiguracion evaluada: {rec}")
    sc_modelo = ctx["scores"][rec["notas"]]
    tramos = {k: [d for d in ctx["todas"] if pd.Timestamp(a) <= d <= pd.Timestamp(b)]
              for k, (a, b) in L.TRAMOS.items() if k != "largo"}

    def correr(sc, fechas):
        return simular(fechas, ctx["cierres_ff"], ctx["rets"], sc, rec["n"],
                       rec["reparto"], rec["tope"], None, ctx["sectores"],
                       retener=rec.get("retener"), banda=rec.get("banda") or 0.0)

    salida = {"config": rec, "azar": {}, "mezclas": {}}
    tramos["largo"] = [d for d in ctx["todas"] if pd.Timestamp(L.TRAMOS["largo"][0]) <= d <= pd.Timestamp(L.TRAMOS["largo"][1])]

    def met(r):
        m = L.metricas(r[0])
        m["calmar"] = round(m["cagr"] / abs(m["dd"]), 3) if m["dd"] else 0.0
        m["rotacion"] = round(100 * r[1], 1)
        return m

    def azar_ar1(fechas, rho, rng):
        """Notas al azar PERSISTENTES (AR(1) por valor): con rho alto un valor
        que hoy sale bien colocado suele seguir arriba el mes siguiente, como
        pasa con las notas reales. Asi la regla de retencion 2n ahorra la
        misma rotacion a las carteras al azar que al modelo."""
        z, out, k = {}, {}, np.sqrt(1 - rho ** 2)
        for d in fechas:
            n = ctx["notas"].get(d)
            if n is None:
                continue
            e = rng.standard_normal(len(n.index))
            v = np.array([rho * z[t] + k * e[i] if t in z else e[i] for i, t in enumerate(n.index)])
            z.update(zip(n.index, v))
            out[d] = pd.Series(v, index=n.index)
        return out

    print("\n=== 1. MODELO FRENTE A 300 CARTERAS AL AZAR (misma carcasa) ===")
    m_val = met(correr(sc_modelo, tramos["validacion"]))
    rng = np.random.default_rng(20261209)
    calib = {}
    for rho in (0.0, 0.5, 0.7, 0.8, 0.9, 0.95):
        rot = [correr(azar_ar1(tramos["validacion"], rho, rng), tramos["validacion"])[1] for _ in range(8)]
        calib[rho] = round(100 * float(np.mean(rot)), 1)
        print(f"  rho {rho}: rotacion media al azar {calib[rho]}% (modelo {m_val['rotacion']}%)")
    rho = min(calib, key=lambda r: abs(calib[r] - m_val["rotacion"]))
    salida["calibracion_rho"] = {"elegido": rho, "rotacion_modelo": m_val["rotacion"],
                                 "rotacion_por_rho": {str(k): v for k, v in calib.items()}}
    print(f"  rho elegido {rho}: rotacion al azar {calib[rho]}% frente a {m_val['rotacion']}% del modelo")
    for t in ("validacion", "24m", "largo"):
        fechas = tramos[t]
        m = met(correr(sc_modelo, fechas))
        sims = [met(correr(azar_ar1(fechas, rho, rng), fechas)) for _ in range(N_AZAR)]
        res = {"modelo": m}
        for k in ("cagr", "dd", "sharpe", "calmar", "rotacion"):
            v = np.array([x[k] for x in sims], dtype=float)
            res[f"azar_{k}"] = {"p10": round(float(np.nanpercentile(v, 10)), 2),
                                "mediana": round(float(np.nanmedian(v)), 2),
                                "p90": round(float(np.nanpercentile(v, 90)), 2)}
            res[f"percentil_{k}"] = round(float((v < m[k]).mean() * 100), 0)
        res["supera_p90"] = bool(res["percentil_sharpe"] >= 90 and res["percentil_calmar"] >= 90)
        # compatibilidad con la web actual
        res.update({"modelo_cagr": m["cagr"], "modelo_dd": m["dd"],
                    "azar_mediana": res["azar_cagr"]["mediana"], "azar_p10": res["azar_cagr"]["p10"],
                    "azar_p90": res["azar_cagr"]["p90"], "percentil_modelo": res["percentil_cagr"],
                    "azar_dd_mediana": res["azar_dd"]["mediana"], "percentil_caida": res["percentil_dd"]})
        salida["azar"][t] = res
        print(f"  {t:<11} modelo {m['cagr']}%/{m['dd']}% Sharpe {m['sharpe']} Calmar {m['calmar']} | "
              f"azar mediana {res['azar_cagr']['mediana']}%/{res['azar_dd']['mediana']}% "
              f"Sharpe {res['azar_sharpe']['mediana']} | percentiles CAGR {res['percentil_cagr']} "
              f"caida {res['percentil_dd']} Sharpe {res['percentil_sharpe']} Calmar {res['percentil_calmar']}"
              f" -> {'SUPERA p90' if res['supera_p90'] else 'no llega a p90'}")

    print("\n=== 1b. DEFLATED SHARPE RATIO (Bailey y Lopez de Prado, 2014) ===")
    salida["dsr"] = dsr_completo(ctx, correr, sc_modelo, tramos, rec)

    print("\n=== 2. NUCLEO (SPY) Y SATELITE (MODELO) ===")
    for t, fechas in tramos.items():
        curva, _ = correr(sc_modelo, fechas)
        b = ctx["bench"].loc[curva.index[0]:curva.index[-1]]
        rm = curva.pct_change().fillna(0)
        rb = b.reindex(curva.index).ffill().pct_change().fillna(0)
        corr = float(rm.corr(rb))
        salida["mezclas"][t] = {"correlacion": round(corr, 2)}
        linea = []
        for w in (0.0, 0.3, 0.5, 0.7, 1.0):
            mix = (1 + w * rm + (1 - w) * rb).cumprod()
            mm = L.metricas(mix)
            salida["mezclas"][t][f"modelo_{int(w * 100)}"] = mm
            linea.append(f"{int(w * 100)}%: {mm['cagr']}%/{mm['dd']}%")
        print(f"  {t:<11} correlacion {corr:.2f} | " + " | ".join(linea))
    print("  (porcentaje en el modelo: rentabilidad anual / caida maxima)")

    print("\n=== 3. FACTORES ACADEMICOS SIN SESGO (Ken French) ===")
    salida["french"] = contraste_french()

    with open(SALIDA, "w") as f:
        json.dump(salida, f, indent=1, default=str)
    print(f"\nGuardado {SALIDA}")


if __name__ == "__main__":
    main()
