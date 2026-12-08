"""
Finnhub en SOMBRA (necesita el secreto FINNHUB_API_KEY, plan gratuito).

Cada dia, para los miembros actuales del S&P 500, guarda tres senales:
  - rec_nivel:   consenso de analistas (strongBuy*2 + buy - sell - strongSell*2) / total
  - rec_cambio:  variacion de ese consenso frente al mes anterior
  - noticias_7d: numero de noticias de la empresa en los ultimos 7 dias (atencion)
y el calendario de resultados de las proximas 2 semanas (contexto para la web).

Las senales NO entran en la cartera: dentro de 20 sesiones se mide su IC
(correlacion de rango con la rentabilidad posterior). Solo con datos hacia
delante, porque Finnhub gratis no da historico punto-en-el-tiempo fiable.
"""
import json
import os
import time
from datetime import date, timedelta, datetime, timezone

import pandas as pd
import requests

from universo_historico import cargar_composicion, normalizar

DIR = os.path.dirname(os.path.abspath(__file__))
RUTA = os.path.join(DIR, "..", "public", "data", "finnhub_sombra.json")
HORIZONTE = 20
SENALES = ("rec_nivel", "rec_cambio", "noticias_7d")
BASE = "https://finnhub.io/api/v1"


def llamar(ruta, **params):
    params["token"] = os.environ["FINNHUB_API_KEY"]
    for intento in range(3):
        r = requests.get(BASE + ruta, params=params, timeout=30)
        if r.status_code == 429:
            time.sleep(30)
            continue
        time.sleep(1.05)   # plan gratuito: 60 llamadas/minuto
        return r.json() if r.status_code == 200 else None
    return None


def consenso(fila):
    tot = sum(fila.get(k, 0) for k in ("strongBuy", "buy", "hold", "sell", "strongSell"))
    if not tot:
        return None
    return (2 * fila.get("strongBuy", 0) + fila.get("buy", 0) - fila.get("sell", 0)
            - 2 * fila.get("strongSell", 0)) / tot


def evaluar(estado, cierres):
    for f, sen in estado["senales"].items():
        if f in estado["evaluacion"]:
            continue
        fecha = pd.Timestamp(f)
        if fecha not in cierres.index:
            continue
        pos = cierres.index.get_loc(fecha)
        if pos + HORIZONTE >= len(cierres.index):
            continue
        fin = cierres.index[pos + HORIZONTE]
        ev = {}
        for nombre in SENALES:
            p = pd.Series(sen.get(nombre, {}), dtype=float).dropna()
            p = p[p.index.isin(cierres.columns)]
            real = (cierres.loc[fin, p.index] / cierres.loc[fecha, p.index] - 1).dropna()
            p = p.reindex(real.index)
            if len(real) > 50:
                ev[nombre] = round(float(p.rank().corr(real.rank())), 4)
        estado["evaluacion"][f] = ev
        print(f"  {f}: IC {ev}")


def main():
    if not os.environ.get("FINNHUB_API_KEY"):
        print("Sin FINNHUB_API_KEY")
        return
    import yfinance as yf
    comp = cargar_composicion()
    miembros = sorted({normalizar(t) for t in str(comp.iloc[-1]["tickers"]).split(",") if t})
    estado = json.load(open(RUTA)) if os.path.exists(RUTA) else {
        "senales": {}, "evaluacion": {}}

    cierres = yf.download(miembros, period="6mo", auto_adjust=True, progress=False,
                          threads=True)["Close"]
    evaluar(estado, cierres)
    hoy = str(cierres.index[-1].date())

    if hoy not in estado["senales"]:
        desde = (date.today() - timedelta(days=7)).isoformat()
        sen = {k: {} for k in SENALES}
        for i, t in enumerate(miembros):
            sym = t.replace("-", ".")
            rec = llamar("/stock/recommendation", symbol=sym) or []
            if rec:
                a = consenso(rec[0])
                if a is not None:
                    sen["rec_nivel"][t] = round(a, 4)
                    if len(rec) > 1 and consenso(rec[1]) is not None:
                        sen["rec_cambio"][t] = round(a - consenso(rec[1]), 4)
            nw = llamar("/company-news", symbol=sym, **{"from": desde, "to": date.today().isoformat()})
            if isinstance(nw, list):
                sen["noticias_7d"][t] = len(nw)
            if i % 50 == 0:
                print(f"  {i}/{len(miembros)}")
        estado["senales"][hoy] = sen
        print("Senales de hoy: " + ", ".join(f"{k} {len(v)}" for k, v in sen.items()))

    cal = llamar("/calendar/earnings", **{"from": date.today().isoformat(),
                                          "to": (date.today() + timedelta(days=14)).isoformat()})
    socios = set(miembros)
    estado["proximos_resultados"] = sorted(
        [{"ticker": e["symbol"].replace(".", "-"), "fecha": e["date"], "hora": e.get("hour")}
         for e in (cal or {}).get("earningsCalendar", []) if e["symbol"].replace(".", "-") in socios],
        key=lambda x: x["fecha"])
    # resumen de IC medio por senal (solo con evaluaciones ya cumplidas)
    ev = pd.DataFrame(estado["evaluacion"]).T
    estado["resumen"] = {c: {"ic_medio": round(float(ev[c].mean()), 4), "n_fechas": int(ev[c].count())}
                         for c in ev.columns} if len(ev) else {}
    # solo se guardan las ultimas 260 fechas de senales para no inflar el fichero
    for f in sorted(estado["senales"])[:-260]:
        estado["senales"].pop(f)
    estado["actualizado"] = datetime.now(timezone.utc).isoformat()
    with open(RUTA, "w") as f:
        json.dump(estado, f)
    print(f"Guardado {RUTA}. Resumen: {estado['resumen']}")


if __name__ == "__main__":
    main()
