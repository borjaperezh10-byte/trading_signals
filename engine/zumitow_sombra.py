"""
Correo diario de Zumitow en SOMBRA (peso 0, no toca la cartera ni el modelo v4.3).

Entrada:  public/data/zumitow_llamadas.json  (lo mantiene la tarea diaria de Claude
          que lee Gmail; cada llamada = ticker + direccion +1/0/-1 + hora del correo).
Salida:   public/data/zumitow_sombra.json   (rentabilidad de cada llamada y resumen).

Punto en el tiempo, sin mirar el futuro:
  - entrada = APERTURA de la primera sesion de EE. UU. que empieza despues de la
    hora del correo (en hora de Nueva York; antes de las 9:30 -> ese mismo dia);
  - salida  = CIERRE de la sesion N (N = 5, 20, 60, contando la de entrada);
  - exceso  = rentabilidad del valor - rentabilidad de SPY en la misma ventana.
Acierto: para un valor, direccion * exceso > 0; para SPY (llamada de mercado),
direccion * rentabilidad > 0. Neutral (0) no cuenta.

Regla de veredicto (fijada antes de ver resultados, 2026-12-18):
  - hacen falta >= 30 llamadas direccionales cerradas a 20 sesiones;
  - "candidata a activa" si acierto >= 55 %, p binomial < 0,10 y exceso firmado medio > 0;
  - "descartar" si con >= 30 llamadas el acierto es <= 50 % o el exceso firmado medio <= 0;
  - si no, sigue en sombra.
"""
import json
import math
import os
from datetime import datetime, timezone

import pandas as pd

DIR = os.path.dirname(os.path.abspath(__file__))
ENTRADA = os.path.join(DIR, "..", "public", "data", "zumitow_llamadas.json")
SALIDA = os.path.join(DIR, "..", "public", "data", "zumitow_sombra.json")
HORIZONTES = (5, 20, 60)
MIN_LLAMADAS = 30


def sesion_entrada(ts_utc, sesiones):
    """Primera sesion cuya apertura (9:30 NY) es posterior a la hora del correo."""
    ny = pd.Timestamp(ts_utc).tz_convert("America/New_York")
    for d in sesiones:
        apertura = pd.Timestamp(d.date()).tz_localize("America/New_York") + pd.Timedelta(hours=9, minutes=30)
        if apertura > ny:
            return d
    return None


def p_binomial(aciertos, n):
    """P(X >= aciertos) con X ~ Bin(n, 0,5): una cola."""
    if n == 0:
        return None
    return sum(math.comb(n, k) for k in range(aciertos, n + 1)) / 2 ** n


def resumen(filas, h):
    dirs = [f for f in filas if f["direccion"] != 0 and f.get(f"r{h}") is not None]
    if not dirs:
        return {"n": 0}
    ac = sum(1 for f in dirs if f[f"acierto{h}"])
    firm = [f["direccion"] * (f[f"x{h}"] if f["ticker"] != "SPY" else f[f"r{h}"]) for f in dirs]
    media = sum(firm) / len(firm)
    sd = (sum((x - media) ** 2 for x in firm) / (len(firm) - 1)) ** 0.5 if len(firm) > 1 else None
    return {
        "n": len(dirs),
        "aciertos": ac,
        "acierto_pct": round(100 * ac / len(dirs), 1),
        "p_binomial": round(p_binomial(ac, len(dirs)), 4),
        "exceso_firmado_medio_pct": round(100 * media, 2),
        "t": round(media / (sd / len(firm) ** 0.5), 2) if sd else None,
        "alcistas": sum(1 for f in dirs if f["direccion"] > 0),
        "bajistas": sum(1 for f in dirs if f["direccion"] < 0),
    }


def veredicto(r20):
    n = r20.get("n", 0)
    if n < MIN_LLAMADAS:
        return f"sombra: {n} de {MIN_LLAMADAS} llamadas cerradas a 20 sesiones"
    if r20["acierto_pct"] >= 55 and r20["p_binomial"] < 0.10 and r20["exceso_firmado_medio_pct"] > 0:
        return "candidata a activa (revisar en el informe trimestral; v4.3 sigue congelada)"
    if r20["acierto_pct"] <= 50 or r20["exceso_firmado_medio_pct"] <= 0:
        return "descartar: sin acierto frente a SPY"
    return "sombra: resultado dudoso, seguir midiendo"


def main():
    import yfinance as yf
    doc = json.load(open(ENTRADA))
    llamadas = doc["llamadas"]
    tickers = sorted({c["ticker"] for c in llamadas} | {"SPY"})
    inicio = min(pd.Timestamp(c["correo"]) for c in llamadas) - pd.Timedelta(days=5)
    px = yf.download(tickers, start=str(inicio.date()), auto_adjust=True, progress=False, threads=True)
    aperturas, cierres = px["Open"], px["Close"]
    sesiones = list(cierres.index)
    filas = []
    for c in llamadas:
        f = dict(c)
        d = sesion_entrada(c["correo"], sesiones)
        f["entrada"] = str(d.date()) if d is not None else None
        tk = c["ticker"]
        if d is None or tk not in cierres.columns or pd.isna(aperturas.loc[d, tk]):
            filas.append(f)
            continue
        pos = sesiones.index(d)
        for h in HORIZONTES:
            if pos + h - 1 >= len(sesiones):
                f[f"r{h}"] = None
                continue
            fin = sesiones[pos + h - 1]
            r = cierres.loc[fin, tk] / aperturas.loc[d, tk] - 1
            rs = cierres.loc[fin, "SPY"] / aperturas.loc[d, "SPY"] - 1
            if pd.isna(r) or pd.isna(rs):
                f[f"r{h}"] = None
                continue
            f[f"r{h}"] = round(float(r), 4)
            f[f"x{h}"] = round(float(r - rs), 4)
            base = r if tk == "SPY" else r - rs
            f[f"acierto{h}"] = bool(c["direccion"] * base > 0) if c["direccion"] else None
        filas.append(f)

    res = {str(h): resumen(filas, h) for h in HORIZONTES}
    salida = {
        "actualizado": datetime.now(timezone.utc).isoformat(),
        "datos_hasta": str(sesiones[-1].date()),
        "fuente": "Correo diario de Zumitow",
        "peso": 0,
        "llamadas_registradas": len(llamadas),
        "resumen": res,
        "veredicto": veredicto(res["20"]),
        "por_seccion": {},
        "llamadas": filas,
    }
    for sec in sorted({f["seccion"] for f in filas}):
        sub = [f for f in filas if f["seccion"] == sec]
        salida["por_seccion"][sec] = {str(h): resumen(sub, h) for h in HORIZONTES}
    with open(SALIDA, "w") as fh:
        json.dump(salida, fh, ensure_ascii=False, indent=1)
    print(json.dumps({"datos_hasta": salida["datos_hasta"], "resumen": res,
                      "veredicto": salida["veredicto"]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
