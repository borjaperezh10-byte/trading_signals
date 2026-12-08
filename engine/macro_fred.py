"""
Datos macro de FRED (necesita el secreto FRED_API_KEY).

- serie(): descarga una serie diaria de FRED.
- riesgo_credito(): fechas de "estres de credito" segun una regla fija,
  decidida ANTES de mirar resultados: el diferencial Baa - bono a 10 anos
  (BAA10Y) sube mas de 0,5 puntos en 63 sesiones.
- main(): escribe public/data/macro.json con el contexto del dia para la web
  (solo contexto, no cambia la cartera).
"""
import json
import os
from datetime import datetime, timezone

import pandas as pd
import requests

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "..", "public", "data", "macro.json")
SERIES = {
    "BAA10Y": "Diferencial de crédito Baa - bono 10 años (pp)",
    "T10Y2Y": "Pendiente de la curva 10 años - 2 años (pp)",
    "DFF": "Tipo de interés de la Fed (%)",
    "VIXCLS": "VIX (volatilidad esperada del S&P 500)",
}
SUBIDA_ESTRES = 0.5
VENTANA = 63


def serie(codigo, inicio="2010-01-01"):
    clave = os.environ.get("FRED_API_KEY")
    if not clave:
        return None
    r = requests.get("https://api.stlouisfed.org/fred/series/observations",
                     params={"series_id": codigo, "api_key": clave, "file_type": "json",
                             "observation_start": inicio}, timeout=60)
    r.raise_for_status()
    obs = r.json()["observations"]
    s = pd.Series({pd.Timestamp(o["date"]): o["value"] for o in obs})
    return pd.to_numeric(s, errors="coerce").dropna()


def riesgo_credito(inicio="2010-01-01"):
    s = serie("BAA10Y", inicio)
    if s is None or s.empty:
        return None
    return (s - s.shift(VENTANA)) > SUBIDA_ESTRES


def main():
    datos = {}
    for cod, nombre in SERIES.items():
        s = serie(cod, "2024-01-01")
        if s is None:
            print("Sin FRED_API_KEY")
            return
        datos[cod] = {"nombre": nombre, "valor": round(float(s.iloc[-1]), 2),
                      "fecha": str(s.index[-1].date()),
                      "hace_3m": round(float(s.iloc[-VENTANA]), 2) if len(s) > VENTANA else None}
    baa = datos["BAA10Y"]
    estres = baa["hace_3m"] is not None and baa["valor"] - baa["hace_3m"] > SUBIDA_ESTRES
    salida = {"actualizado": datetime.now(timezone.utc).isoformat(), "series": datos,
              "estres_credito": bool(estres),
              "nota": "Solo contexto. La regla de estrés de crédito se prueba en el laboratorio "
                      "antes de que pueda afectar a la cartera."}
    with open(SALIDA, "w") as f:
        json.dump(salida, f, indent=1, ensure_ascii=False)
    print(json.dumps(salida, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
