"""Completa con Alpaca los cierres que Yahoo aun no ha publicado.

Yahoo puede tardar muchas horas en dar la barra diaria de una sesion: el
23-dic-2026 a las 10:49 UTC solo un valor del S&P 500 tenia el cierre del dia
22, y el modelo se publico con un ranking de un solo valor. Aqui se rellena
UNICAMENTE la ultima sesion cerrada, con el cierre oficial consolidado (SIP) de
Alpaca, y solo si el cierre de la sesion anterior coincide en las dos fuentes
(si no coincide puede haber un split o un ticker reutilizado: se deja vacio y
decide el cortafuegos).
"""
import pandas as pd
import requests

import watchdog

TOLERANCIA = 0.035


def _cierres(tickers, cab, sesion):
    """Por lotes: si Alpaca rechaza uno, los demas siguen sirviendo."""
    out = {}
    for i in range(0, len(tickers), 50):
        try:
            out.update(watchdog._cierres_alpaca(tickers[i:i + 50], cab, sesion, "sip"))
        except requests.HTTPError as e:
            print(f"  Alpaca rechaza un lote del {sesion}: {e.response.status_code} {e.response.text[:200]}")
    return out


def completar(cierres):
    """Devuelve (cierres, numero de cierres tomados de Alpaca)."""
    cab = watchdog._cab()
    if not cab or cierres.empty:
        return cierres, 0
    try:
        sesion, abierta = watchdog.ultima_sesion_cerrada(cab)
        dia = pd.Timestamp(sesion)
        previas = cierres.index[cierres.index < dia]
        if abierta or cierres.index[-1] > dia or not len(previas):
            return cierres, 0
        anterior = previas[-1]
        hoy = cierres.loc[dia] if dia in cierres.index else pd.Series(index=cierres.columns, dtype=float)
        faltan = [t for t in cierres.columns if pd.isna(hoy.get(t)) and pd.notna(cierres.at[anterior, t])]
        if not faltan:
            return cierres, 0
        nuevos = _cierres(faltan, cab, sesion)
        antes = _cierres(sorted(nuevos), cab, str(anterior.date())) if nuevos else {}
    except Exception as e:
        print(f"  Respaldo de cierres no disponible: {type(e).__name__}")
        return cierres, 0
    validos = {t: p for t, p in nuevos.items()
               if t in antes and abs(float(cierres.at[anterior, t]) / antes[t] - 1) <= TOLERANCIA}
    if not validos:
        return cierres, 0
    cierres = cierres.copy()
    for t, p in validos.items():
        cierres.loc[dia, t] = p
    print(f"  Yahoo no tenia el cierre del {sesion} de {len(faltan)} valores: {len(validos)} tomados de Alpaca")
    return cierres, len(validos)
