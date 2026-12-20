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
  - veredicto por valor y por IPO ("¿merece la pena entrar?"), con el motivo
    en lenguaje sencillo. Se basa en: la nota del modelo multifuente
    (percentil en el universo, ranking_completo.json), el historial de sorpresas
    de beneficio (Finnhub /stock/earnings, ultimos 4 trimestres), el
    movimiento tipico del precio el dia de resultados (yfinance) y, para
    IPOs, la evidencia academica (rinden menos que el mercado a 1-3 anos).
    No es una recomendacion: el modelo sigue en sombra.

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
IPO_ATRAS, IPO_ADELANTE = 60, 180
REGISTRO_ATRAS = 120   # registradas en la SEC sin fecha: las de los ultimos 4 meses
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
        try:
            r = requests.get(BASE + ruta, params=params, timeout=30)
        except requests.exceptions.RequestException as e:
            # un corte de red puntual no debe tumbar todo el calendario
            print(f"    Finnhub {ruta} fallo ({type(e).__name__}), reintento")
            time.sleep(10)
            continue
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
                "_hora": e.get("hour") or None,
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
    cal = finnhub("/calendar/ipo", **{"from": (hoy - timedelta(days=REGISTRO_ATRAS)).isoformat(),
                                      "to": (hoy + timedelta(days=IPO_ADELANTE)).isoformat()})
    lista = []
    for e in (cal or {}).get("ipoCalendar", []):
        estado = (e.get("status") or "").lower()
        if estado == "withdrawn":
            continue
        valor = e.get("totalSharesValue")
        if estado == "priced" and (e.get("date") or "") < (hoy - timedelta(days=IPO_ATRAS)).isoformat():
            continue
        if estado == "priced":
            certeza = "Ya cotiza" if (e.get("date") or "") <= hoy.isoformat() else "Precio fijado"
        elif estado == "expected":
            certeza = "Con fecha y precio" if (e.get("date") or "") >= hoy.isoformat() else "Pendiente"
        else:
            certeza = "Registrada en la SEC"
        lista.append({"certeza": certeza,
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


def ipos_esperadas():
    try:
        return json.load(open(os.path.join(DIR, "ipos_esperadas.json")))
    except Exception as e:
        print(f"  ipos_esperadas.json no leido ({type(e).__name__})")
        return {"empresas": []}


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


# ----------------------------------------------------------------------------
#  Analisis: ¿merece la pena entrar?
# ----------------------------------------------------------------------------

FRASES = {  # mismas frases que senales_multifuente.py, solo las cuatro fuentes principales
    "tendencia": ("lleva meses subiendo con fuerza", "su precio viene cayendo o está bajo su media de 200 sesiones"),
    "calidad": ("negocio rentable y poco endeudado", "rentabilidad baja o mucha deuda para su tamaño"),
    "resultados": ("superó previsiones y los analistas mejoran su recomendación", "decepcionó en resultados o los analistas la rebajan"),
    "valoracion": ("barata frente a lo que gana y genera en caja", "cara frente a lo que gana y genera en caja"),
}


def vista_modelo():
    """ticker -> {p: percentil 0-100 en la nota del modelo, top: esta entre las
    30 mejores, favor/contra: argumentos}. Usa ranking_completo.json (todo el
    universo, lo genera senales_multifuente.py) y el top 30 de multifuente.json."""
    out = {}
    try:
        rc = json.load(open(os.path.join(DATOS, "ranking_completo.json")))
        filas = rc.get("filas") or []
        n = len(filas)
        for f in filas:
            favor = [FRASES[k][0] for k in FRASES if (f.get(k) is not None and f[k] >= 0.5)]
            contra = [FRASES[k][1] for k in FRASES if (f.get(k) is not None and f[k] <= -0.5)]
            out[f["ticker"]] = {"p": int(round(100 * (1 - (f["puesto"] - 1) / max(n, 1)))),
                                "top": False, "favor": favor[:2], "contra": contra[:2]}
    except Exception as e:
        print(f"  ranking_completo.json no leido ({type(e).__name__})")
    try:
        m = json.load(open(os.path.join(DATOS, "multifuente.json")))
    except Exception:
        return out
    for fila in m.get("ranking") or []:
        t = fila["ticker"]
        base = out.get(t, {"p": 95})
        out[t] = {"p": base["p"], "top": True,
                  "favor": [x for x in fila.get("a_favor", []) if "sombra" not in x][:2] or fila.get("a_favor", [])[:2],
                  "contra": [x for x in fila.get("en_contra", []) if "sombra" not in x][:2] or fila.get("en_contra", [])[:2]}
    return out


def historial_bpa(tickers):
    """Ultimos 4 trimestres: cuantas veces supero la estimacion de beneficio."""
    out = {}
    for t in sorted(tickers):
        datos = finnhub("/stock/earnings", symbol=t.replace("-", "."))
        if not isinstance(datos, list):
            continue
        sorpresas = [d.get("surprisePercent") for d in datos[:4] if d.get("surprisePercent") is not None]
        if sorpresas:
            out[t] = {"superadas": sum(1 for x in sorpresas if x > 0), "de": len(sorpresas),
                      "sorpresa_media": round(float(np.mean(sorpresas)), 1)}
    return out


def reaccion_tipica(tickers):
    """Movimiento medio del precio (en valor absoluto) en las ultimas
    presentaciones de resultados: la sesion de resultados si publica antes de
    la apertura, la siguiente si publica tras el cierre."""
    out = {}
    if not tickers:
        return out
    try:
        import yfinance as yf
        precios = yf.download(sorted(tickers), period="3y", auto_adjust=True, progress=False,
                              threads=True)["Close"]
        if isinstance(precios, pd.Series):
            precios = precios.to_frame(sorted(tickers)[0])
    except Exception as e:
        print(f"  Precios para reaccion no disponibles ({type(e).__name__})")
        return out
    for t in sorted(tickers):
        try:
            fechas = yf.Ticker(t).get_earnings_dates(limit=12)
            s = precios[t].dropna()
            if fechas is None or s.empty:
                continue
            ret = s.pct_change()
            movs = []
            for ts in fechas.index:
                ts = pd.Timestamp(ts)
                if ts.tz is not None:
                    ts = ts.tz_convert("America/New_York")
                d = pd.Timestamp(ts.date())
                if d > s.index[-1]:
                    continue
                pos = s.index.searchsorted(d)
                if ts.hour >= 12:      # tras el cierre: reacciona la sesion siguiente
                    pos += 1
                if 0 < pos < len(s):
                    movs.append(float(ret.iloc[pos]))
                if len(movs) >= 8:
                    break
            if len(movs) >= 3:
                out[t] = {"mov_medio": round(100 * float(np.mean(np.abs(movs))), 1),
                          "n": len(movs), "ultimo": round(100 * movs[0], 1)}
        except Exception:
            continue
    return out


def objetivos_analistas(tickers):
    """Precio actual y precio objetivo de los analistas (Yahoo, gratis):
    media, minimo y maximo de los objetivos publicados."""
    out = {}
    try:
        import yfinance as yf
    except Exception:
        return out
    for t in sorted(tickers):
        try:
            d = yf.Ticker(t).analyst_price_targets or {}
            actual, media = num(d.get("current")), num(d.get("mean"))
            if actual or media:
                out[t] = {"actual": actual, "media": media, "minimo": num(d.get("low")),
                          "maximo": num(d.get("high"))}
        except Exception:
            continue
    return out


def recorte(v, lo, hi):
    return max(0.0, min(1.0, (v - lo) / (hi - lo)))


def fiabilidad(x, m, h, r, o, dias):
    """Nota de 1 a 10 de lo solida que es la idea de compra. Media ponderada
    de cinco piezas (0 a 1); si falta un dato cuenta algo por debajo de neutro (0,4; 0,3 sin nota del modelo)."""
    piezas = []
    p = m["p"] / 100 if m else 0.3
    piezas.append(("Nota del modelo", 0.40, p,
                   f"mejor que el {m['p']}% del universo" if m else "sin nota del modelo"))
    if h:
        piezas.append(("Bate lo esperado", 0.20, h["superadas"] / h["de"],
                       f"{h['superadas']} de {h['de']} trimestres"))
    else:
        piezas.append(("Bate lo esperado", 0.20, 0.4, "sin datos"))
    if o and o.get("actual") and o.get("media"):
        pot = o["media"] / o["actual"] - 1
        piezas.append(("Recorrido hasta el objetivo", 0.15, recorte(pot, -0.10, 0.30),
                       f"{pot * 100:+.0f}% hasta el objetivo medio"))
        if o.get("maximo") and o.get("minimo"):
            disp = (o["maximo"] - o["minimo"]) / o["media"]
            piezas.append(("Analistas de acuerdo", 0.10, 1 - recorte(disp, 0.2, 1.0),
                           f"objetivos entre {o['minimo']} y {o['maximo']} $"))
        else:
            piezas.append(("Analistas de acuerdo", 0.10, 0.4, "sin datos"))
    else:
        piezas.append(("Recorrido hasta el objetivo", 0.15, 0.4, "sin datos"))
        piezas.append(("Analistas de acuerdo", 0.10, 0.4, "sin datos"))
    if r:
        piezas.append(("Sustos en resultados", 0.15, 1 - recorte(r["mov_medio"], 2, 12),
                       f"suele moverse ±{r['mov_medio']}% ese día"))
    else:
        piezas.append(("Sustos en resultados", 0.15, 0.4, "sin datos"))
    total = sum(w * v for _, w, v, _ in piezas)
    nota = 1 + 9 * total
    penal = dias is not None and 0 <= dias <= VENTANA_HABIL
    if penal:
        nota -= 2
    nota = int(max(1, min(10, round(nota))))
    detalle = [{"pieza": n, "peso": int(w * 100), "valor": round(v * 10, 1), "texto": t}
               for n, w, v, t in piezas]
    if penal:
        detalle.append({"pieza": "Resultados inminentes", "peso": 0, "valor": -2,
                        "texto": f"presenta en {dias} días hábiles: se restan 2 puntos"})
    return nota, detalle


DIAS_ES = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
MESES_ES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
HORA_NY = {"bmo": (7, 0), "amc": (16, 5), "dmh": (12, 0)}   # hora tipica en Nueva York


def dia_es(d):
    return f"{DIAS_ES[d.weekday()]} {d.day} {MESES_ES[d.month - 1]}"


def momento(x, hoy):
    """Hora de publicacion en Espana y ventana en la que no conviene comprar.
    Antes de la apertura (~7:00 NY) reacciona la sesion de ese dia; tras el
    cierre (~16:05 NY) reacciona la sesion siguiente."""
    from zoneinfo import ZoneInfo
    f = date.fromisoformat(x["fecha"])
    codigo = x.get("_hora")
    hora_es = None
    if codigo in HORA_NY:
        h, m = HORA_NY[codigo]
        ny = datetime(f.year, f.month, f.day, h, m, tzinfo=ZoneInfo("America/New_York"))
        es = ny.astimezone(ZoneInfo("Europe/Madrid"))
        hora_es = f"~{es.strftime('%H:%M')}"
    reaccion = np.busday_offset(np.datetime64(f), 1 if codigo == "amc" else 0, roll="forward")
    despues = np.busday_offset(reaccion, 1)
    evitar_desde = np.busday_offset(np.datetime64(f), -VENTANA_HABIL, roll="backward")
    a = lambda v: date.fromisoformat(str(v))
    return {"hora_es": hora_es, "dia_es": dia_es(f), "reaccion": str(reaccion),
            "evitar_desde": str(evitar_desde), "compra_desde": str(despues),
            "_evitar_txt": f"del {dia_es(a(evitar_desde))} al {dia_es(a(reaccion))}",
            "_despues_txt": dia_es(a(despues))}


def lineas_compra(x, hoy):
    """Dos lineas para la ficha: cuando comprar y cuando no."""
    m = x["momento"]
    h = hoy.isoformat()
    compra = x["veredicto"].startswith("Comprar")
    if h >= m["compra_desde"]:          # resultados ya digeridos
        return (f"Comprar: sí, desde el {m['_despues_txt']}" if compra else None), None
    if h >= m["evitar_desde"]:          # dentro de la ventana
        return f"Esperar hasta el {m['_despues_txt']}", f"Evitar comprar: {m['_evitar_txt']}"
    return ("Comprar: sí, desde hoy" if compra else None), f"Evitar comprar: {m['_evitar_txt']}"


ETIQUETAS = {  # lenguaje de accion para la web
    "Favorable": "Comprar", "Favorable tras resultados": "Comprar tras resultados",
    "Esperar a los resultados": "Esperar a resultados", "Sin ventaja": "No destaca",
    "Sin opinión": "Sin datos",
}


def frase_historial(h, r):
    trozos = []
    if h:
        trozos.append(f"superó lo esperado en {h['superadas']} de sus últimos {h['de']} trimestres")
    if r:
        trozos.append(f"el día de resultados su precio suele moverse un ±{r['mov_medio']}%")
    return "; ".join(trozos)


def veredicto(x, modelo, hist, reac, hoy):
    t = x["ticker"]
    m = modelo.get(t)
    h, r = hist.get(t), reac.get(t)
    extra = frase_historial(h, r)
    extra = (" " + extra[0].upper() + extra[1:] + ".") if extra else ""
    if m is None:
        return "Sin opinión", "El modelo todavía no tiene una nota para este valor." + extra
    favorita = m["top"] or x["en_cartera"]
    favor = ", ".join(m["favor"]) if m["favor"] else None
    contra = ", ".join(m["contra"]) if m["contra"] else None
    p = m["p"]
    if x["fecha"] < hoy.isoformat():
        sorpresa = None
        if x["bpa_real"] is not None and x["bpa_estimado"]:
            sorpresa = x["bpa_real"] - x["bpa_estimado"]
        if sorpresa is None:
            return "Sin opinión", "Aún no hay dato real publicado." + extra
        if sorpresa > 0 and (favorita or p >= 70):
            return ("Favorable tras resultados",
                    f"Batió lo esperado y el modelo lo ve bien (mejor que el {p}% del universo)"
                    + (f": {favor}" if favor else "") + ". Tras una buena sorpresa, el precio tiende a seguir"
                    " subiendo unas semanas, aunque el efecto es pequeño." + extra)
        if sorpresa < 0 and p < 50:
            return ("Evitar", "No llegó a lo esperado y el modelo lo puntúa bajo"
                    + (f" ({contra})" if contra else "") + "." + extra)
        if sorpresa < 0 and favorita:
            return ("Esperar", "El modelo lo tiene entre sus favoritos, pero estos resultados quedaron por"
                    " debajo de lo esperado: mejor ver cómo los digiere el mercado." + extra)
        return "Sin ventaja", f"Resultados sin una señal clara y nota media del modelo (percentil {p})." + extra
    dias = int(np.busday_count(np.datetime64(hoy.isoformat()), np.datetime64(x["fecha"])))
    if dias <= VENTANA_HABIL:
        if favorita:
            return ("Esperar a los resultados",
                    f"Es de los favoritos del modelo" + (f" ({favor})" if favor else "")
                    + f", pero presenta en {dias} días hábiles. Acertar cómo reaccionará es casi lanzar una"
                    " moneda: mejor decidir con los resultados ya publicados." + extra)
        if p < 30:
            return "Evitar", "Nota baja del modelo" + (f" ({contra})" if contra else "") + " y resultados inminentes." + extra
        return "Esperar", f"Presenta en {dias} días hábiles y el modelo no ve ventaja clara (percentil {p})." + extra
    if favorita:
        return ("Favorable", "Entre los favoritos del modelo" + (f": {favor}" if favor else "")
                + (f". En contra: {contra}" if contra else "") + f". Ojo: presenta el {date.fromisoformat(x['fecha']).strftime('%d/%m/%Y')}." + extra)
    if p >= 70:
        return ("Vigilar", f"Mejor que el {p}% del universo según el modelo, aunque no entre sus favoritos"
                + (f" ({favor})" if favor else "") + "." + extra)
    if p < 30:
        return "Evitar", f"El modelo lo puntúa entre los más flojos (percentil {p})" + (f": {contra}" if contra else "") + "." + extra
    return "Sin ventaja", f"Nota media del modelo (percentil {p}): ni a favor ni en contra." + extra


def veredicto_ipo(x, hoy):
    nombre = x.get("nombre") or ""
    if any(k in nombre.lower() for k in ("acquisition", "spac")):
        return ("Evitar", "Es una SPAC: una sociedad vacía que sale a 10 $ para comprar otra empresa más"
                " adelante. De media, las SPAC han rendido muy por debajo del mercado tras su fusión.")
    if x["estado"] == "priced" and x.get("fecha"):
        salida = date.fromisoformat(x["fecha"])
        bloqueo = salida + timedelta(days=180)
        texto = ("De media, las empresas recién salidas a bolsa rinden menos que el mercado en los 1-3 años"
                 " siguientes (estudios de Jay Ritter, Universidad de Florida). El modelo necesita un año de"
                 " historial para valorarla.")
        if bloqueo > hoy:
            texto += (f" Hacia el {bloqueo.strftime('%d/%m/%Y')} (fecha aproximada, suele ser a los 180 días) termina el"
                      " periodo de bloqueo y empleados e inversores iniciales podrán vender, lo que a menudo"
                      " presiona el precio.")
        cambio = x.get("desde_salida_pct")
        if cambio is not None and cambio > 30:
            texto += f" Ya cotiza un {cambio}% por encima de su precio de salida: buena parte de la euforia está pagada."
        return "Esperar", texto
    if x.get("certeza") == "Registrada en la SEC":
        return ("Esperar", "Solo ha presentado los papeles a la SEC: aún no hay fecha ni precio, y muchas"
                " nunca llegan a salir. Comprar el primer día suele salir caro y después estas empresas"
                " tienden a rendir menos que el mercado.")
    return ("Esperar", "Comprar el primer día suele salir caro: el salto inicial se lo llevan quienes"
            " compraron en la oferta, y después estas empresas tienden a rendir menos que el mercado.")


# ----------------------------------------------------------------------------
#  Registro en vivo de los veredictos (para medir su acierto sin mirar atras)
# ----------------------------------------------------------------------------
RUTA_REGISTRO = os.path.join(DATOS, "registro_veredictos.json")
HORIZONTES = (5, 20, 60)
CODIGOS = ["Comprar", "Comprar tras resultados", "Vigilar", "Esperar", "Esperar a resultados",
           "Evitar", "No destaca", "Sin datos"]


def registrar_veredictos(res, hoy):
    """Una foto por semana: ticker, etiqueta, fiabilidad y precio de ese dia,
    con una huella SHA-256 para demostrar que no se toco despues. Se mide a
    5, 20 y 60 sesiones frente al SPY."""
    import hashlib
    import yfinance as yf
    reg = json.load(open(RUTA_REGISTRO)) if os.path.exists(RUTA_REGISTRO) else {"fotos": [], "resumen": {}}
    fotos = reg["fotos"]
    ultima = fotos[-1]["fecha"] if fotos else None
    nueva = ultima is None or np.busday_count(np.datetime64(ultima), np.datetime64(hoy.isoformat())) >= 5
    if nueva:
        filas = sorted({x["ticker"]: [x["ticker"], CODIGOS.index(x["veredicto"]) if x["veredicto"] in CODIGOS else -1,
                                      x["fiabilidad"], x.get("precio_actual")]
                        for x in res if x.get("precio_actual")}.values())
        try:
            spy = float(yf.download("SPY", period="5d", auto_adjust=True, progress=False)["Close"].dropna().iloc[-1].squeeze())
        except Exception:
            spy = None
        if filas and spy:
            cuerpo = {"fecha": hoy.isoformat(), "spy": round(spy, 4), "filas": filas}
            cuerpo["sha256"] = hashlib.sha256(json.dumps(cuerpo, sort_keys=True).encode()).hexdigest()
            fotos.append(cuerpo)
            print(f"Registro de veredictos: foto {hoy} con {len(filas)} valores")
    # evaluacion
    tickers = sorted({f[0] for foto in fotos for f in foto["filas"]} | {"SPY"})
    if len(fotos) and any(np.busday_count(np.datetime64(f["fecha"]), np.datetime64(hoy.isoformat())) > HORIZONTES[0]
                          for f in fotos):
        try:
            px = yf.download(tickers, start=fotos[0]["fecha"], auto_adjust=True, progress=False, threads=True)["Close"]
        except Exception as e:
            print(f"  Precios del registro no disponibles ({type(e).__name__})")
            px = None
        if px is not None:
            filas = []
            for foto in fotos:
                f0 = pd.Timestamp(foto["fecha"])
                pos = px.index.searchsorted(f0)
                for h in HORIZONTES:
                    if pos + h >= len(px.index):
                        continue
                    spy_r = float(px["SPY"].iloc[pos + h]) / foto["spy"] - 1
                    for t, cod, fiab, p0 in foto["filas"]:
                        if t in px.columns and pd.notna(px[t].iloc[pos + h]) and p0:
                            ex = float(px[t].iloc[pos + h]) / p0 - 1 - spy_r
                            filas.append({"h": h, "etiqueta": CODIGOS[cod] if cod >= 0 else "?", "fiab": fiab, "ex": ex})
            df = pd.DataFrame(filas)
            res_h = {}
            if len(df):
                for h, g in df.groupby("h"):
                    por = {e: {"n": int(len(x)), "bate_spy_pct": round(100 * float((x["ex"] > 0).mean()), 1),
                               "media_vs_spy_pct": round(100 * float(x["ex"].mean()), 2)}
                           for e, x in g.groupby("etiqueta")}
                    g = g.assign(tramo=pd.cut(g["fiab"], [0, 3, 5, 7, 10], labels=["1-3", "4-5", "6-7", "8-10"]))
                    fi = {str(e): {"n": int(len(x)), "bate_spy_pct": round(100 * float((x["ex"] > 0).mean()), 1),
                                   "media_vs_spy_pct": round(100 * float(x["ex"].mean()), 2)}
                          for e, x in g.groupby("tramo", observed=True)}
                    res_h[str(h)] = {"por_etiqueta": por, "por_fiabilidad": fi}
            reg["resumen"] = res_h
    reg["fotos"] = fotos
    with open(RUTA_REGISTRO, "w") as f:
        json.dump(reg, f)
    return reg.get("resumen", {}), len(fotos), (fotos[0]["fecha"] if fotos else None)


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

    hoy = date.today()
    modelo = vista_modelo()
    tickers = {x["ticker"] for x in res}
    hist = historial_bpa(tickers)
    reac = reaccion_tipica(sorted(tickers)[:450])
    print(f"Modelo {len(modelo)} valores · historial BPA {len(hist)} · reaccion {len(reac)}")
    obj = objetivos_analistas(tickers)
    print(f"Objetivos de analistas {len(obj)}")
    for x in res:
        t = x["ticker"]
        x["percentil_modelo"] = modelo.get(t, {}).get("p")
        x["historial"] = hist.get(t)
        x["reaccion"] = reac.get(t)
        o = obj.get(t) or {}
        x["precio_actual"], x["precio_objetivo"] = o.get("actual"), o.get("media")
        x["objetivo_rango"] = [o.get("minimo"), o.get("maximo")] if o.get("minimo") else None
        v, x["motivo"] = veredicto(x, modelo, hist, reac, hoy)
        dias = (int(np.busday_count(np.datetime64(hoy.isoformat()), np.datetime64(x["fecha"])))
                if x["fecha"] >= hoy.isoformat() else None)
        x["fiabilidad"], x["fiabilidad_detalle"] = fiabilidad(x, modelo.get(t), hist.get(t), reac.get(t), o, dias)
        if v in ("Favorable", "Favorable tras resultados") and x["fiabilidad"] < 6:
            v = "Vigilar"
            x["motivo"] += f" La fiabilidad ({x['fiabilidad']}/10) no llega a 6, así que queda en vigilar."
        x["aviso"] = None
        if (v in ("Favorable", "Favorable tras resultados") and x["precio_objetivo"] and x["precio_actual"]
                and x["precio_objetivo"] < x["precio_actual"]):
            caida = (1 - x["precio_objetivo"] / x["precio_actual"]) * 100
            v = "Vigilar"
            x["aviso"] = f"El precio ya supera el objetivo medio de los analistas ({caida:.0f}% por encima)."
            x["motivo"] += (" Aunque el modelo lo ve bien, el precio ya está por encima del objetivo medio de"
                            " los analistas, así que queda en vigilar.")
        x["veredicto"] = ETIQUETAS.get(v, v)
        x["momento"] = momento(x, hoy)
        x["linea_compra"], x["linea_evitar"] = lineas_compra(x, hoy)
        for k in [k for k in x["momento"] if k.startswith("_")]:
            x["momento"].pop(k)
        x.pop("_hora", None)
    for x in ip:
        x["veredicto"], x["motivo"] = veredicto_ipo(x, hoy)
    mc = macro()
    try:
        acierto, n_fotos, desde = registrar_veredictos(res, hoy)
    except Exception as e:
        print(f"  Registro de veredictos fallo ({type(e).__name__}: {e})")
        acierto, n_fotos, desde = {}, 0, None
    salida = {
        "actualizado": datetime.now(timezone.utc).isoformat(),
        "ventana_habil": VENTANA_HABIL,
        "resultados": res,
        "ipos": ip,
        "ipos_esperadas": ipos_esperadas(),
        "acierto_vivo": {"desde": desde, "fotos": n_fotos, "horizontes": acierto},
        "macro": mc,
        "aviso_cartera": avisos(res),
    }
    with open(SALIDA, "w") as f:
        json.dump(salida, f, ensure_ascii=False)
    print(f"Guardado {SALIDA}: {len(res)} resultados, {len(ip)} IPOs, {len(mc)} citas macro")


if __name__ == "__main__":
    main()
