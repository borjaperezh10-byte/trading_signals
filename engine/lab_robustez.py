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
    rng = np.random.default_rng(42)

    print("\n=== 1. MODELO FRENTE A 300 CARTERAS AL AZAR ===")
    for t, fechas in tramos.items():
        curva, _ = correr(sc_modelo, fechas)
        m = L.metricas(curva)
        azar, azar_dd = [], []
        for _ in range(N_AZAR):
            sc = {d: pd.Series(rng.random(len(n)), index=n.index)
                  for d, n in ctx["notas"].items() if d in set(fechas)}
            r = correr(sc, fechas)
            if r is not None:
                mm = L.metricas(r[0])
                azar.append(mm["cagr"])
                azar_dd.append(mm["dd"])
        azar, azar_dd = np.array(azar), np.array(azar_dd)
        pctl = float((azar < m["cagr"]).mean() * 100)
        pctl_dd = float((azar_dd < m["dd"]).mean() * 100)
        print(f"  {t:<11} CAIDA: modelo {m['dd']}% | azar mediana {np.median(azar_dd):.1f}% "
              f"(p10 {np.percentile(azar_dd, 10):.1f}%, p90 {np.percentile(azar_dd, 90):.1f}%) "
              f"| el modelo cae menos que el {pctl_dd:.0f}% de las carteras al azar")
        salida["azar"][t] = {"modelo_cagr": m["cagr"], "modelo_dd": m["dd"],
                             "azar_mediana": round(float(np.median(azar)), 1),
                             "azar_p10": round(float(np.percentile(azar, 10)), 1),
                             "azar_p90": round(float(np.percentile(azar, 90)), 1),
                             "percentil_modelo": round(pctl, 0),
                             "azar_dd_mediana": round(float(np.median(azar_dd)), 1),
                             "percentil_caida": round(pctl_dd, 0)}
        print(f"  {t:<11} modelo {m['cagr']:>5}% | azar mediana {np.median(azar):5.1f}% "
              f"(p10 {np.percentile(azar, 10):5.1f}%, p90 {np.percentile(azar, 90):5.1f}%) "
              f"| el modelo supera al {pctl:.0f}% de las carteras al azar")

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
