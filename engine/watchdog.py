"""Cortafuegos antes de operar (caso SNDK, 2026-12-09).

Se llama desde senales_multifuente.py con los precios de Yahoo ya
descargados y ANTES de tocar la cartera fantasma, el registro o Alpaca.
Si algo critico falla, no se escribe nada salvo
public/data/salud_pipeline.json (la web pinta un aviso) y el proceso
termina con error, de modo que el trabajo de Alpaca no llega a correr.

Barreras:
  1. Mercado: si la bolsa sigue abierta, el ultimo "cierre" es intradia.
     Si los datos de Yahoo no llegan a la ultima sesion cerrada, estan viejos.
  2. Doble fuente: cierre de Yahoo frente al cierre diario de Alpaca de esa
     misma sesion (barra diaria SIP; si el plan no la da, IEX). Mas de un
     3,5 % de diferencia bloquea. Antes se usaba el ultimo trade de IEX, que
     de madrugada o por la manana puede ser un trade fuera de horario (caso
     APA, 16-dic-2026: 4 % de diferencia con un cierre correcto).
  3. Salto diario de mas del 35 %: si encaja con un ratio tipico de split o
     Alpaca no lo confirma, bloquea; si Alpaca lo confirma, solo avisa.
  4. Caida desde la compra de mas del 65 % que encaje con un split: bloquea.
  5. Cobertura: si una fuente activa tiene nota en menos del 60 % de los
     valores (p. ej. la SEC no respondio), el ranking no vale: bloquea.
  6. Ultima sesion completa: SPY, la cartera y los candidatos deben tener
     cierre ese mismo dia, y al menos el 95 % de los valores (caso del
     22-dic-2026: Yahoo solo tenia el cierre de un valor).
"""
import json
import math
import os
from datetime import datetime, timezone

import pandas as pd
import requests

DIR = os.path.dirname(os.path.abspath(__file__))
RUTA_SALUD = os.path.join(DIR, "..", "public", "data", "salud_pipeline.json")
TRADING = "https://paper-api.alpaca.markets"   # solo lectura: reloj, calendario y posiciones
DATOS = "https://data.alpaca.markets"
RATIOS_SPLIT = [2, 3, 4, 5, 8, 10, 15, 20, 25, 30, 50, 0.5, 1 / 3, 0.25, 0.2, 0.1, 0.05]
DIVERGENCIA_MAX = 0.035
SALTO_MAX = 0.35
COBERTURA_MIN = 0.60
CIERRES_MIN = 0.95
# Yahoo tarda horas en publicar el cierre definitivo (a la 01:00-02:20 UTC aun
# falta): el proceso diario no se lanza hasta que la sesion lleva 8 h cerrada.
ESPERA_CIERRE_H = 8


def parece_split(p_antes, p_ahora, tol=0.06):
    if p_antes <= 0 or p_ahora <= 0:
        return True, None
    r = p_antes / p_ahora
    for x in RATIOS_SPLIT:
        if abs(r - x) / x <= tol:
            return True, round(x, 3)
    return False, None


def _cab():
    k, s = os.environ.get("ALPACA_API_KEY"), os.environ.get("ALPACA_SECRET_KEY")
    return {"APCA-API-KEY-ID": k, "APCA-API-SECRET-KEY": s} if k and s else None


def _sim(t):
    return t.replace("-", ".")   # Yahoo BRK-B -> Alpaca BRK.B


def ultima_sesion_cerrada(cab, margen_h=0):
    """(fecha 'YYYY-MM-DD' de la ultima sesion cerrada hace al menos margen_h
    horas, bolsa_abierta_ahora)."""
    reloj = requests.get(f"{TRADING}/v2/clock", headers=cab, timeout=15).json()
    hoy = pd.Timestamp(reloj["timestamp"]).tz_convert("America/New_York")
    cal = requests.get(f"{TRADING}/v2/calendar", headers=cab, timeout=15,
                       params={"start": str((hoy - pd.Timedelta(days=10)).date()),
                               "end": str(hoy.date())}).json()
    cerradas = []
    for d in cal:
        cierre = pd.Timestamp(f"{d['date']} {d['close']}").tz_localize("America/New_York")
        if cierre + pd.Timedelta(hours=margen_h) <= hoy:
            cerradas.append(d["date"])
    return (cerradas[-1] if cerradas else None), bool(reloj.get("is_open"))


def precios_alpaca(tickers, cab, sesion=None):
    """Cierre diario de Alpaca de la sesion `sesion` (YYYY-MM-DD). Sin sesion,
    ultimo trade IEX (comportamiento antiguo)."""
    if sesion:
        for feed in ("sip", "iex"):
            try:
                out = _cierres_alpaca(tickers, cab, sesion, feed)
            except requests.HTTPError:
                continue
            if out:
                return out
        return {}
    out = {}
    for i in range(0, len(tickers), 50):
        lote = [_sim(t) for t in tickers[i:i + 50]]
        r = requests.get(f"{DATOS}/v2/stocks/trades/latest", headers=cab, timeout=20,
                         params={"symbols": ",".join(lote), "feed": "iex"})
        r.raise_for_status()
        for s, p in (r.json().get("trades") or {}).items():
            if p.get("p"):
                out[s.replace(".", "-")] = float(p["p"])
    return out


def _cierres_alpaca(tickers, cab, sesion, feed):
    out = {}
    # El plan gratuito rechaza (403) el SIP si el rango toca los ultimos 15
    # minutos, y un "end" sin hora vale por el dia entero: se da la hora exacta.
    fin = min(pd.Timestamp(sesion, tz="UTC") + pd.Timedelta(days=1),
              pd.Timestamp.now(tz="UTC") - pd.Timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for i in range(0, len(tickers), 50):
        lote = [_sim(t) for t in tickers[i:i + 50]]
        token = None
        while True:
            params = {"symbols": ",".join(lote), "timeframe": "1Day", "start": sesion,
                      "end": fin,
                      "feed": feed, "adjustment": "raw", "limit": 1000}
            if token:
                params["page_token"] = token
            r = requests.get(f"{DATOS}/v2/stocks/bars", headers=cab, timeout=20, params=params)
            r.raise_for_status()
            j = r.json()
            for s, barras in (j.get("bars") or {}).items():
                for b in barras or []:
                    if str(b.get("t", ""))[:10] == sesion and b.get("c"):
                        out[s.replace(".", "-")] = float(b["c"])
            token = j.get("next_page_token")
            if not token:
                break
    return out


def estado_ejecucion(ruta_estado, ruta_salud=RUTA_SALUD):
    """Decide si merece la pena lanzar el proceso diario (se usa en el
    workflow antes de nada). Devuelve (correr: bool, motivo: str).
    - bolsa abierta -> no (precios intradia);
    - la ultima sesion cerro hace menos de 8 h -> no (cierre sin asentar);
    - la ultima sesion cerrada ya esta procesada y el cortafuegos dio ok -> no;
    - en otro caso -> si."""
    cab = _cab()
    if not cab:
        return True, "sin claves de Alpaca: se corre y decide el cortafuegos"
    try:
        sesion, abierta = ultima_sesion_cerrada(cab)
        asentada, _ = ultima_sesion_cerrada(cab, ESPERA_CIERRE_H)
    except Exception as e:
        return True, f"calendario de Alpaca no disponible ({type(e).__name__}): decide el cortafuegos"
    if abierta:
        return False, "la bolsa esta abierta: se espera a la proxima ejecucion programada"
    if asentada != sesion:
        return False, f"la sesion {sesion} acaba de cerrar: se espera {ESPERA_CIERRE_H} h a que el cierre sea definitivo"
    try:
        hecha = json.load(open(ruta_estado)).get("fecha_datos")
    except (OSError, ValueError):
        hecha = None
    try:
        salud = json.load(open(ruta_salud))
    except (OSError, ValueError):
        salud = {}
    if sesion and hecha and hecha >= sesion and salud.get("ok") and salud.get("datos_hasta") == hecha:
        return False, f"la sesion {sesion} ya esta procesada"
    return True, f"ultima sesion cerrada {sesion}, procesada hasta {hecha}"


def entradas_alpaca(cab):
    try:
        r = requests.get(f"{TRADING}/v2/positions", headers=cab, timeout=15)
        return {p["symbol"].replace(".", "-"): float(p["avg_entry_price"]) for p in r.json()}
    except Exception:
        return {}


def integridad(ruta_estado, cierres, fecha):
    """JSON de la cartera fantasma legible, con sus campos, y cuentas que
    cuadran: efectivo + posiciones al cierre del ultimo apunte anterior debe
    dar el valor apuntado ese dia (tolerancia 2 %). Efectivo negativo: aviso."""
    criticos, avisos = [], []
    if not os.path.exists(ruta_estado):
        return criticos, avisos
    try:
        e = json.load(open(ruta_estado))
    except ValueError as x:
        return [f"multifuente.json no se puede leer: {x}"], avisos
    if e.get("es_demo"):
        return criticos, avisos
    faltan = [k for k in ("capital_inicial", "cash", "posiciones", "historico", "operaciones") if k not in e]
    if faltan:
        return [f"multifuente.json sin campos: {faltan}"], avisos
    if e["cash"] < 0:
        avisos.append(f"Efectivo negativo en la cartera fantasma ({e['cash']:.2f} EUR): las comisiones se pagaron "
                      "sin colchon; el proximo rebalanceo deja margen.")
    previos = [h for h in e["historico"] if pd.Timestamp(h["fecha"]) < fecha and pd.Timestamp(h["fecha"]) in cierres.index]
    if previos and e["posiciones"]:
        h = previos[-1]
        f = pd.Timestamp(h["fecha"])
        if not any(pd.Timestamp(o["fecha"]) >= f for o in e["operaciones"]):
            px = cierres.loc[f]
            sin = [t for t in e["posiciones"] if t not in px.index or pd.isna(px[t])]
            if not sin:
                v = e["cash"] + sum(a * float(px[t]) for t, a in e["posiciones"].items())
                if h["equity"] and abs(v / h["equity"] - 1) > 0.02:
                    criticos.append(f"Las cuentas no cuadran: efectivo + posiciones el {h['fecha']} = {v:.2f} EUR, "
                                    f"apuntado {h['equity']:.2f} EUR.")
    return criticos, avisos


def validar(cierres, candidatos, entradas, ruta_estado=None, cobertura=None, de_alpaca=0):
    """cierres: DataFrame diario de Yahoo (columnas = tickers).
    candidatos: valores que se van a comprar, mantener o vender.
    entradas: {ticker: precio de compra guardado}.
    cobertura: {fuente activa: fraccion de valores con nota}.
    de_alpaca: cierres de la ultima sesion que Yahoo no tenia (cierres_respaldo)."""
    criticos, avisos = [], []
    ultima = cierres.iloc[-1]
    con_cierre = float(ultima.notna().mean())
    if con_cierre < CIERRES_MIN:
        criticos.append(f"Solo el {100 * con_cierre:.0f}% de los valores tiene cierre de la ultima sesion "
                        f"(minimo {100 * CIERRES_MIN:.0f}%).")
    sin_cierre = [t for t in sorted(set(candidatos) | {"SPY"}) if pd.isna(ultima.get(t))]
    if sin_cierre:
        criticos.append(f"Sin cierre de la ultima sesion: {', '.join(sin_cierre)}.")
    if de_alpaca:
        avisos.append(f"{de_alpaca} cierres de la ultima sesion son de Alpaca porque Yahoo aun no los tenia.")
    for f, c in (cobertura or {}).items():
        if c < COBERTURA_MIN:
            criticos.append(f"Fuente {f}: solo el {100 * c:.0f}% de los valores tiene nota "
                            f"(minimo {100 * COBERTURA_MIN:.0f}%).")
    cab = _cab()
    ultima_yahoo = str(pd.Timestamp(cierres.index[-1]).date())
    sesion, abierta = None, None
    alp = {}
    if cab:
        try:
            sesion, abierta = ultima_sesion_cerrada(cab)
            if abierta:
                criticos.append("La bolsa sigue abierta: el ultimo precio es intradia, no un cierre.")
            if sesion and ultima_yahoo < sesion:
                criticos.append(f"Datos viejos: Yahoo llega a {ultima_yahoo} y la ultima sesion cerrada es {sesion}.")
        except Exception as e:
            avisos.append(f"No se pudo leer el calendario de Alpaca: {type(e).__name__}")
        for t, p in entradas_alpaca(cab).items():
            entradas.setdefault(t, p)
    else:
        avisos.append("Sin claves de Alpaca: no hay contraste de precios ni de calendario.")
        if (pd.Timestamp.now(tz="UTC").tz_localize(None) - pd.Timestamp(ultima_yahoo)).days > 4:
            criticos.append(f"Datos viejos: Yahoo llega a {ultima_yahoo}.")
    if ruta_estado:
        c_, a_ = integridad(ruta_estado, cierres, pd.Timestamp(cierres.index[-1]))
        criticos += c_
        avisos += a_
    revisar = sorted(set(candidatos) | set(entradas) | {"SPY"})
    if cab and not criticos:
        try:
            alp = precios_alpaca(revisar, cab, sesion)
        except Exception as e:
            avisos.append(f"No se pudo pedir precios a Alpaca: {type(e).__name__}")
    for t in revisar:
        if t not in cierres.columns:
            if t in candidatos:
                criticos.append(f"{t}: sin precio en Yahoo.")
            continue
        s = cierres[t].dropna()
        if len(s) < 2:
            criticos.append(f"{t}: menos de dos sesiones con precio.")
            continue
        p0, p1 = float(s.iloc[-2]), float(s.iloc[-1])
        if not p1 > 0 or math.isnan(p1):
            criticos.append(f"{t}: precio invalido ({p1}).")
            continue
        pa = alp.get(t)
        if pa:
            dif = abs(p1 / pa - 1)
            if dif > DIVERGENCIA_MAX:
                criticos.append(f"{t}: Yahoo {p1:.2f} frente a Alpaca {pa:.2f} ({100 * dif:.1f}% de diferencia; "
                                "posible split sin ajustar o ticker equivocado).")
                continue
        salto = p1 / p0 - 1
        if abs(salto) >= SALTO_MAX:
            es, r = parece_split(p0, p1)
            confirma = pa is not None and abs(p1 / pa - 1) <= 0.02
            if es or not confirma:
                criticos.append(f"{t}: salto de {100 * salto:+.1f}% en un dia ({p0:.2f} -> {p1:.2f}, "
                                f"ratio de split {r}). Bloqueo preventivo.")
            else:
                avisos.append(f"{t}: movimiento extremo real confirmado por Alpaca ({100 * salto:+.1f}%).")
        e = entradas.get(t)
        if e and e > 0 and p1 / e - 1 <= -0.65:
            es, r = parece_split(e, p1)
            if es:
                criticos.append(f"{t}: cae {100 * (p1 / e - 1):.1f}% desde la compra ({e:.2f} -> {p1:.2f}); "
                                f"encaja con un split {r}x sin ajustar.")
    informe = {"actualizado": datetime.now(timezone.utc).isoformat(), "datos_hasta": ultima_yahoo,
               "ultima_sesion_cerrada": sesion, "bolsa_abierta": abierta,
               "ok": not criticos, "revisados": len(revisar), "contrastados_alpaca": len(alp),
               "criticos": criticos, "avisos": avisos}
    with open(RUTA_SALUD, "w") as f:
        json.dump(informe, f, indent=1, ensure_ascii=False)
    print(f"Cortafuegos: {'OK' if informe['ok'] else 'BLOQUEADO'} | {len(revisar)} revisados, "
          f"{len(alp)} contrastados con Alpaca")
    for x in criticos:
        print(f"  CRITICO {x}")
    for x in avisos:
        print(f"  aviso {x}")
    return informe


if __name__ == "__main__":
    import sys
    if "--hay-que-correr" in sys.argv:
        correr, motivo = estado_ejecucion(os.path.join(DIR, "..", "public", "data", "multifuente.json"))
        print(f"{'Se ejecuta' if correr else 'No se ejecuta'}: {motivo}")
        salida = os.environ.get("GITHUB_OUTPUT")
        if salida:
            with open(salida, "a") as f:
                f.write(f"correr={'si' if correr else 'no'}\n")
