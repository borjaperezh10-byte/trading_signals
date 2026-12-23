"""Estado del mercado para la cabecera de la web: SPY frente a su media de 200
sesiones, con el ultimo cierre ya procesado por el modelo. Solo informativo.
La web lee el estado del mercado y su fecha de results.json, que escribia el workflow
"Señales diarias"; al desactivarlo el 2026-12-18 se quedaron congelados. Aqui se
actualizan solo esos campos; el resto del fichero (estrategias retiradas) no se toca.
"""
import json
import os
import sys
from datetime import datetime, timezone

import pandas as pd

DIR = os.path.dirname(os.path.abspath(__file__))
DATOS = os.path.join(DIR, "..", "public", "data")


def calcular(cierres, fecha):
    s = cierres.dropna()
    s = s[s.index <= pd.Timestamp(fecha)]
    if len(s) < 200 or str(s.index[-1].date()) != fecha:
        raise ValueError(f"SPY sin datos suficientes hasta {fecha}")
    spy, sma = float(s.iloc[-1]), float(s.iloc[-200:].mean())
    return {"alcista": spy > sma, "spy": round(spy, 2), "sma200": round(sma, 2),
            "distancia_pct": round(100 * (spy / sma - 1), 2)}


def main():
    import yfinance as yf
    mf = json.load(open(os.path.join(DATOS, "multifuente.json")))
    fecha = mf["fecha_datos"]
    # sin ajustar por dividendos: es el precio que se ve en cualquier grafico
    d = yf.download(["SPY"], period="420d", auto_adjust=False, progress=False)["Close"]["SPY"]
    d.index = pd.to_datetime(d.index).tz_localize(None)
    import cierres_respaldo
    d = cierres_respaldo.completar(d.dropna().to_frame("SPY"))[0]["SPY"]
    try:
        regimen = calcular(d, fecha)
    except ValueError as e:
        sys.exit(str(e))
    ruta = os.path.join(DATOS, "results.json")
    r = json.load(open(ruta))
    r.update({"generado": datetime.now(timezone.utc).isoformat(), "fecha_datos": fecha,
              "regimen": regimen})
    with open(ruta, "w") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)
    print(fecha, regimen)


if __name__ == "__main__":
    main()
