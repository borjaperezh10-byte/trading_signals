"""
Calendario para la web (pestana "Calendario"). Solo informativo: no toca
ninguna cartera.

Escribe public/data/calendario.json con:
  - resultados: presentaciones de resultados de los ultimos 7 dias y los
    proximos 60, filtradas al universo S&P 500 + Nasdaq 100 (con estimacion
    de BPA e ingresos y, si ya se publicaron, el dato real).
  - ipos: salidas a bolsa de los ultimos 60 dias y anunciadas para los
    proximos 90 (Finnhub), con la rentabilidad desde el precio de salida
    para las que ya cotizan.
  - macro: proximas citas clave (decisiones de la Fed, IPC, empleo, PIB, PCE).
  - aviso_cartera: valores de las carteras fantasma o del ranking que
    presentan resultados en los proximos 5 dias habiles (el sistema evita
    entrar en esa ventana).

Fuentes gratuitas: Finnhub (FINNHUB_API_KEY) para resultados e IPOs; FRED
(FRED_API_KEY, opcional) para fechas de IPC/empleo/PIB/PCE; fechas de la Fed
copiadas del calendario oficial (federalreserve.gov/monetarypolicy/fomccalendars.htm).
"""
import json
import os
import time
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import requests

DIR = os.path.dirname(os.path.abspath(__file__))
DATOS = os.path.join(DIR, "..", "public", "data")
SALIDA = os.path.join(DATOS, "calendario.json")
BASE = "https://finnhub.io/api/v1"
DIAS_ATRAS, DIAS_ADELANTE = 7, 60
IPO_ATRAS, IPO_ADELANTE = 60, 90
VENTANA_HABIL = 5

# Dia en que la Fed anuncia su decision de tipos (segundo dia de cada reunion).
# Fuente: federalreserve.gov, consultado el 2026-12-09. La reunion de octubre
# de 2027 es de estrategia, sin decision de tipos, y no se incluye.
FOMC = ["2026-12-09", "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09",
        "2027-07-28", "2027-09-15", "2027-11-17"]

# Publicaciones de FRED (release_id) que mueven al mercado.
FRED_RELEASES = {
    10: "IPC (inflación de EE. UU.)",
    50: "Informe de empleo (nóminas no agrícolas)",
    53: "PIB de EE. UU.",
    54: "Inflación PCE (la que más mira la Fed)",
}


def finnhub(ruta, **params):
    params["token"] = os.environ["FINNHUB_API_KEY"]
    for _ in range(3):
        r = requests.get(BASE + ruta, params=params, timeout=30)
        if r.status_code == 429:
            time.sleep(30)
            continue
        time.sleep(1.05)   # plan gratuito: 60 llamadas/minuto
        return r.json() if r.status_code == 200 else None
    return None


def universo_y_nombres():
    """Tickers S&P 500 + Nasdaq 100 y, cuando se puede, el nombre de la empresa."""
    from backtest_v1 import obtener_universo
    universo = set(obtener_universo())
    nombres = {}
    try:
        df = pd.read_csv("https://raw.githubusercontent.com/datasets/"
                         "s-and-p-500-companies/main/data/constituents.csv")
        nombres = {str(s).replace(".", "-"): n for s, n in zip(df["Symbol"], df["Security"])}
    except Exception as e:
        print(f"  Nombres no disponibles ({type(e).__name__})")
    return universo, nombres


def seguidos():
    """Valores en cartera (multifuente y momentum) y en el ranking multifuente."""
    cartera, ranking = set(), set()
    try:
        m = json.load(open(os.path.join(DATOS, "multifuente.json")))
        pos = m.get("posiciones") or {}
        cartera |= set(pos if isinstance(pos, (list, dict)) else [])
        for fila in m.get("ranking") or []:
            if isinstance(fila, dict) and fila.get("ticker"):
                ranking.add(fila["ticker"])
    except Exception as e:
        print(f"  multifuente.json no leido ({type(e).__name__})")
    try:
        r = json.load(open(os.path.join(DATOS, "results.json")))
        cm = r.get("cartera_momentum") or {}
        cartera |= {p["ticker"] for p in cm.get("posiciones", [])}
    except Exception as e:
        print(f"  results.json no leido ({type(e).__name__})")
    cartera = {t if isinstance(t, str) else t.get("ticker") for t in cartera}
    return {t for t in cartera if t}, ranking - cartera


def num(x, nd=2):
    try:
        return None if x is None else round(float(x), nd)
    except (TypeError, ValueError):
        return None


def resultados(universo, nombres, en_cartera, en_ranking):
    hoy = date.today()
    filas, ini = {}, hoy - timedelta(days=DIAS_ATRAS)
    while ini <= hoy + timedelta(days=DIAS_ADELANTE):
        fin = ini + timedelta(days=6)
        cal = finnhub("/calendar/earnings", **{"from": ini.isoformat(), "to": fin.isoformat()})
        for e in (cal or {}).get("earningsCalendar", []):
            t = str(e.get("symbol", "")).replace(".", "-")
            if t not in universo or not e.get("date"):
                continue
            filas[(t, e["date"])] = {
                "ticker": t, "nombre": nombres.get(t), "fecha": e["date"],
                "hora": {"bmo": "antes de la apertura", "amc": "tras el cierre",
                         "dmh": "durante la sesión"}.get(e.get("hour") or "", None),
                "trimestre": f"T{e['quarter']} {e['year']}" if e.get("quarter") else None,
                "bpa_estimado": num(e.get("epsEstimate")),
                "bpa_real": num(e.get("epsActual")),
                "ingresos_estimados_m": num((e.get("revenueEstimate") or 0) / 1e6, 0) or None,
                "ingresos_reales_m": num((e.get("revenueActual") or 0) / 1e6, 0) or None,
                "en_cartera": t in en_cartera,
                "en_ranking": t in en_ranking,
            }
        ini = fin + timedelta(days=1)
    return sorted(filas.values(), key=lambda x: (x["fecha"], x["ticker"]))


def precio_salida(texto):
    """'83' -> 83.0 ; '14.00-16.00' -> 15.0 (punto medio del rango)."""
    try:
        partes = [float(p) for p in str(texto).replace("$", "").split("-") if p.strip()]
        return round(sum(partes) / len(partes), 2) if partes else None
    except ValueError:
        return None


def ipos():
    hoy = date.today()
    cal = finnhub("/calendar/ipo", **{"from": (hoy - timedelta(days=IPO_ATRAS)).isoformat(),
                                      "to": (hoy + timedelta(days=IPO_ADELANTE)).isoformat()})
    lista = []
    for e in (cal or {}).get("ipoCalendar", []):
        estado = (e.get("status") or "").lower()
        if estado == "withdrawn":
            continue
        valor = e.get("totalSharesValue")
        lista.append({
            "fecha": e.get("date"), "ticker": e.get("symbol") or None, "nombre": e.get("name"),
            "bolsa": e.get("exchange"), "estado": estado,
            "precio_rango": e.get("price"), "precio_salida": precio_salida(e.get("price")),
            "importe_m": num((valor or 0) / 1e6, 0) or None,
        })
    # rentabilidad desde la salida para las que ya cotizan
    cotizan = [x for x in lista if x["estado"] == "priced" and x["ticker"] and x["precio_salida"]]
    if cotizan:
        try:
            import yfinance as yf
            datos = yf.download([x["ticker"] for x in cotizan], period="5d", auto_adjust=False,
                                progress=False, threads=True)["Close"]
            if isinstance(datos, pd.Series):
                datos = datos.to_frame(cotizan[0]["ticker"])
            for x in cotizan:
                if x["ticker"] in datos.columns:
                    s = datos[x["ticker"]].dropna()
                    if len(s):
                        x["precio_actual"] = round(float(s.iloc[-1]), 2)
                        x["desde_salida_pct"] = round((x["precio_actual"] / x["precio_salida"] - 1) * 100, 1)
        except Exception as e:
            print(f"  Precios de IPOs no disponibles ({type(e).__name__})")
    # las grandes primero dentro de cada fecha
    return sorted(lista, key=lambda x: (x["fecha"] or "", -(x["importe_m"] or 0)))


def macro():
    hoy = date.today().isoformat()
    citas = [{"fecha": f, "evento": "Decisión de tipos de la Fed", "hora": "14:00 en Nueva York (20:00 en España)"}
             for f in FOMC if f >= hoy]
    clave = os.environ.get("FRED_API_KEY")
    if clave:
        for rid, nombre in FRED_RELEASES.items():
            try:
                r = requests.get("https://api.stlouisfed.org/fred/release/dates",
                                 params={"release_id": rid, "api_key": clave, "file_type": "json",
                                         "realtime_start": hoy, "realtime_end": "9999-12-31",
                                         "include_release_dates_with_no_data": "true",
                                         "sort_order": "asc"}, timeout=30)
                r.raise_for_status()
                for d in r.json().get("release_dates", []):
                    if d["date"] >= hoy:
                        citas.append({"fecha": d["date"], "evento": nombre, "hora": "8:30 en Nueva York (14:30 en España)"})
            except Exception as e:
                print(f"  FRED release {rid} fallo ({type(e).__name__})")
    limite = (date.today() + timedelta(days=IPO_ADELANTE)).isoformat()
    return sorted([c for c in citas if c["fecha"] <= limite], key=lambda c: c["fecha"])


def avisos(lista_resultados):
    hoy = np.datetime64(date.today().isoformat())
    out = []
    for x in lista_resultados:
        if not (x["en_cartera"] or x["en_ranking"]):
            continue
        dias = int(np.busday_count(hoy, np.datetime64(x["fecha"])))
        if 0 <= dias <= VENTANA_HABIL:
            out.append({"ticker": x["ticker"], "fecha": x["fecha"], "dias_habiles": dias,
                        "en_cartera": x["en_cartera"]})
    return out


def main():
    if not os.environ.get("FINNHUB_API_KEY"):
        print("Sin FINNHUB_API_KEY")
        return
    universo, nombres = universo_y_nombres()
    en_cartera, en_ranking = seguidos()
    print(f"Universo {len(universo)} · en cartera {sorted(en_cartera)} · ranking {len(en_ranking)}")
    res = resultados(universo, nombres, en_cartera, en_ranking)
    ip = ipos()
    mc = macro()
    salida = {
        "actualizado": datetime.now(timezone.utc).isoformat(),
        "ventana_habil": VENTANA_HABIL,
        "resultados": res,
        "ipos": ip,
        "macro": mc,
        "aviso_cartera": avisos(res),
    }
    with open(SALIDA, "w") as f:
        json.dump(salida, f, ensure_ascii=False)
    print(f"Guardado {SALIDA}: {len(res)} resultados, {len(ip)} IPOs, {len(mc)} citas macro")


if __name__ == "__main__":
    main()
