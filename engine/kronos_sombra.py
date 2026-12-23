"""
=============================================================================
 KRONOS EN SOMBRA  --  modelo fundacional de velas, medido solo hacia delante
=============================================================================

 Kronos (github shiyu-coder/Kronos, MIT, version fijada en el workflow) es
 un modelo entrenado con velas de 45 bolsas. Cada dia de mercado predice el
 cierre dentro de 20 sesiones para los valores actuales del S&P 500 y guarda
 la prediccion CON FECHA.

 No se hace backtest hacia atras: no sabemos hasta que fecha se entreno,
 asi que cualquier prueba anterior a su publicacion (agosto de 2025) podria
 estar contaminada. Cuando pasan 20 sesiones se calcula el IC (correlacion
 de rangos entre lo predicho y lo ocurrido). Si en 6 meses no da un IC
 positivo y estable, se descarta. No influye en ninguna decision.
=============================================================================
"""

import json
import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from universo_historico import cargar_composicion, normalizar

DIR = os.path.dirname(os.path.abspath(__file__))
RUTA = os.path.join(DIR, "..", "public", "data", "kronos_sombra.json")
LOOKBACK, HORIZONTE, LOTE = 400, 20, 32
MAX_POR_EJECUCION = 2   # unos 40 min por sesion; el workflow se corta a los 150
MIN_PREDICCIONES = 400   # menos que esto no es un dia valido: no se guarda


def sesion_completa(crudo):
    """Quita del final las filas sin cierre definitivo: la sesion de hoy si aun
    no ha cerrado y los dias en que Yahoo todavia no ha publicado los precios
    de casi todos los valores (pasa hasta las 03:00 UTC aprox.)."""
    ny = pd.Timestamp.now(tz="America/New_York")
    if crudo.index[-1].date() == ny.date() and ny.hour < 17:
        crudo = crudo.iloc[:-1]
    completas = pd.concat([crudo[c].notna().mean(axis=1) for c in ("Open", "High", "Low", "Close")],
                          axis=1).min(axis=1) >= 0.9
    return crudo.loc[:completas[completas].index[-1]]


def sesiones_pendientes(indice, hechas):
    """La ultima sesion y las anteriores sin prediccion, entre las diez
    ultimas y nunca antes de la primera guardada."""
    primera = min(hechas) if hechas else str(indice[-1].date())
    faltan = [d for d in indice[-10:] if str(d.date()) >= primera and str(d.date()) not in hechas]
    return faltan[-MAX_POR_EJECUCION:][::-1]


def predecir(predictor, crudo, miembros):
    dia = crudo.index[-1]
    futuro = pd.Series(pd.bdate_range(dia + pd.Timedelta(days=1), periods=HORIZONTE))
    dfs, tks = [], []
    for t in miembros:
        try:
            df = pd.DataFrame({c.lower(): crudo[c][t] for c in
                               ("Open", "High", "Low", "Close", "Volume")}).dropna()
        except KeyError:
            continue
        if len(df) < LOOKBACK or df.index[-1] != dia:
            continue
        df = df.iloc[-LOOKBACK:].copy()
        df["amount"] = df["close"] * df["volume"]
        dfs.append(df)
        tks.append(t)
    pred = {}
    for i in range(0, len(dfs), LOTE):
        lote = dfs[i:i + LOTE]
        res = predictor.predict_batch(
            df_list=[d.reset_index(drop=True) for d in lote],
            x_timestamp_list=[pd.Series(d.index) for d in lote],
            y_timestamp_list=[futuro] * len(lote),
            pred_len=HORIZONTE, T=1.0, top_p=0.9, sample_count=1, verbose=False)
        for t, d, r in zip(tks[i:i + LOTE], lote, res):
            pred[t] = round(float(r["close"].iloc[-1] / d["close"].iloc[-1] - 1), 5)
        print(f"  prediccion {min(i + LOTE, len(dfs))}/{len(dfs)}")
    return pred


def main():
    import yfinance as yf
    from model import Kronos, KronosPredictor, KronosTokenizer

    comp = cargar_composicion()
    miembros = sorted({normalizar(t) for t in str(comp.iloc[-1]["tickers"]).split(",") if t})
    crudo = yf.download(miembros, period="2y", auto_adjust=True, progress=False, threads=True)
    crudo = sesion_completa(crudo)
    cierres = crudo["Close"]
    hoy = cierres.index[-1]
    estado = json.load(open(RUTA)) if os.path.exists(RUTA) else {
        "predicciones": {}, "evaluacion": {}}

    # dias guardados sin predicciones (17, 18 y 22-dic-2026): no cuentan
    estado["predicciones"] = {f: p for f, p in estado["predicciones"].items() if p}

    # 1) Evaluar las predicciones que ya han cumplido 20 sesiones
    for f, pred in estado["predicciones"].items():
        if f in estado["evaluacion"]:
            continue
        fecha = pd.Timestamp(f)
        if fecha not in cierres.index:
            continue
        pos = cierres.index.get_loc(fecha)
        if pos + HORIZONTE >= len(cierres.index):
            continue
        fin = cierres.index[pos + HORIZONTE]
        p = pd.Series(pred, dtype=float)
        p = p[p.index.isin(cierres.columns)]
        real = (cierres.loc[fin, p.index] / cierres.loc[fecha, p.index] - 1).dropna()
        p = p.reindex(real.index)
        if len(real) > 50:
            ic = float(p.rank().corr(real.rank()))
            q = pd.qcut(p.rank(method="first"), 5, labels=False)
            g = real.groupby(q).mean()
            estado["evaluacion"][f] = {"ic": round(ic, 4),
                                       "q5_menos_q1": round(float(g.iloc[-1] - g.iloc[0]), 4),
                                       "n": int(len(real))}
            print(f"  {f}: IC {ic:.3f}")

    # 2) Predicciones de la ultima sesion y de las que quedaron sin hacer porque
    #    Yahoo tardo en dar el cierre. Cada una usa solo velas hasta su fecha.
    pendientes = sesiones_pendientes(cierres.index, estado["predicciones"])
    if pendientes:
        tokenizer = KronosTokenizer.from_pretrained("NeoQuasar/Kronos-Tokenizer-base")
        model = Kronos.from_pretrained("NeoQuasar/Kronos-small")
        predictor = KronosPredictor(model, tokenizer, device="cpu", max_context=512)
        for dia in pendientes:
            print(f"Sesion {dia.date()}")
            pred = predecir(predictor, crudo.loc[:dia], miembros)
            if len(pred) >= MIN_PREDICCIONES:
                estado["predicciones"][str(dia.date())] = pred
            elif dia == hoy:
                raise SystemExit(f"Solo {len(pred)} predicciones para {dia.date()}: no se guarda el dia")
            else:
                print(f"  solo {len(pred)} predicciones: no se guarda")
        estado["predicciones"] = dict(sorted(estado["predicciones"].items()))

    ev = pd.DataFrame(estado["evaluacion"]).T
    estado["resumen"] = {
        "actualizado": datetime.now(timezone.utc).isoformat(),
        "dias_predichos": len(estado["predicciones"]),
        "dias_evaluados": int(len(ev)),
        "ic_medio": round(float(ev["ic"].mean()), 4) if len(ev) else None,
        "nota": "Predicciones diarias a 20 sesiones (solapadas): juzgar con 6 meses de datos.",
    }
    with open(RUTA, "w") as f:
        json.dump(estado, f)
    print(f"Guardado. Resumen: {estado['resumen']}")


if __name__ == "__main__":
    main()
