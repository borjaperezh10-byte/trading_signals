"""Lo que queda en el bolsillo de un residente fiscal en Espana (especificacion
de Borja, 2026-12-09).

Modelo (v4.3) en Interactive Brokers:
  - 5.000 EUR se convierten UNA vez a USD al empezar.
  - Cada compra crea un lote con su coste en EUR al cambio de ese dia
    (DEXUSEU de FRED). Cada venta descarga lotes FIFO y la ganancia o perdida
    se mide en EUR (precio de venta al cambio del dia de venta).
  - Regla de los dos meses: una perdida no se computa si se compraron
    acciones del mismo valor en los 2 meses anteriores (y siguen en cartera)
    o se recompran en los 2 meses siguientes; se suma al coste de esas
    acciones y aflora cuando se venden.
  - IRPF del ahorro por tramos (19/21/23/27/30 %), pagado en junio del ano
    siguiente vendiendo una parte proporcional de la cartera (esa venta
    tambien tributa). Perdidas netas compensables durante 4 anos.
  - Dividendos: los precios son AJUSTADOS (ya incluyen el dividendo), asi
    que no se suman otra vez. Solo se resta su fiscalidad: 15 % retenido en
    EE. UU. + 4 % mas en Espana (hasta el 19 %), sobre una rentabilidad por
    dividendo supuesta (RPD_MODELO).
  - Al final se vende todo y se paga lo pendiente.

Fondo indexado S&P 500 UCITS de acumulacion (traspasable):
  - Sigue al SPY con dividendos, menos TER 0,10 % y ~0,21 % de fuga por la
    retencion del 15 % que sufre el fondo en origen.
  - No paga IRPF hasta el reembolso, al final, por la ganancia en EUR.
"""
from collections import deque
import os

import numpy as np
import pandas as pd

TRAMOS = [(6_000.0, 0.19), (50_000.0, 0.21), (200_000.0, 0.23), (300_000.0, 0.27), (float("inf"), 0.30)]
RPD_MODELO = 0.015          # rentabilidad por dividendo supuesta de la cartera
TER_FONDO = 0.0010
FUGA_DIV_FONDO = 0.0021
ORDEN_USD = 0.35
SPREAD = 0.0005


def cuota(base):
    if base <= 0:
        return 0.0
    t, previo = 0.0, 0.0
    for lim, tipo in TRAMOS:
        if base <= previo:
            break
        t += (min(base, lim) - previo) * tipo
        previo = lim
    return t


def cambio_eurusd(desde="2014-01-01"):
    """USD por 1 EUR, diario. FRED (DEXUSEU) y si no, Yahoo."""
    clave = os.environ.get("FRED_API_KEY")
    if clave:
        try:
            import requests
            r = requests.get("https://api.stlouisfed.org/fred/series/observations", timeout=60,
                             params={"series_id": "DEXUSEU", "api_key": clave, "file_type": "json",
                                     "observation_start": desde})
            obs = r.json()["observations"]
            s = pd.Series({pd.Timestamp(o["date"]): float(o["value"]) for o in obs if o["value"] != "."})
            if len(s) > 100:
                return s.sort_index(), "FRED DEXUSEU"
        except Exception as e:
            print(f"  FRED DEXUSEU no disponible: {type(e).__name__}")
    import yfinance as yf
    fx = yf.download("EURUSD=X", start=desde, auto_adjust=True, progress=False)["Close"]
    fx = (fx.iloc[:, 0] if hasattr(fx, "columns") else fx).dropna()
    fx.index = pd.to_datetime(fx.index).tz_localize(None)
    return fx, "Yahoo EURUSD=X"


class Hacienda:
    def __init__(self):
        self.lotes = {}            # ticker -> deque([acciones, coste_eur_por_accion, fecha])
        self.ganancias = {}        # ano -> ganancia neta en EUR
        self.perdidas = []         # [ano, pendiente]
        self.diferidas = {}        # ticker -> [(fecha, perdida_eur)] por la regla de 2 meses
        self.compras = {}          # ticker -> [fechas]
        self.pagado = {}

    def compra(self, f, t, acc, px, fx):
        if acc <= 1e-12:
            return
        coste = (acc * px + ORDEN_USD) / fx / acc
        # recompra dentro de 2 meses de una venta con perdida: la perdida pasa al coste
        pend = [p for p in self.diferidas.get(t, []) if (f - p[0]).days <= 61]
        if pend:
            extra = sum(p[2] for p in pend)
            for p in pend:
                self.ganancias[p[1]] = self.ganancias.get(p[1], 0.0) + p[2]   # se anula la perdida
            coste += extra / acc
            self.diferidas[t] = [p for p in self.diferidas[t] if p not in pend]
        self.lotes.setdefault(t, deque()).append([acc, coste, f])
        self.compras.setdefault(t, []).append(f)

    def venta(self, f, t, acc, px, fx):
        q = self.lotes.get(t)
        if acc <= 1e-12 or not q:
            return
        neto = max(acc * px - ORDEN_USD, 0.0) / fx / acc
        resto, g = acc, 0.0
        while resto > 1e-12 and q:
            lote = q[0]
            m = min(resto, lote[0])
            g += m * (neto - lote[1])
            lote[0] -= m
            resto -= m
            if lote[0] <= 1e-12:
                q.popleft()
        if g < 0:
            reciente = any(0 < (f - b).days <= 61 for b in self.compras.get(t, []))
            if reciente and q:
                # quedan acciones compradas hace menos de 2 meses: la perdida va a su coste
                total = sum(l[0] for l in q)
                for l in q:
                    l[1] += (-g) / total
                return
            # puede anularse si se recompra en los 2 meses siguientes
            self.diferidas.setdefault(t, []).append((f, f.year, -g))
        self.ganancias[f.year] = self.ganancias.get(f.year, 0.0) + g

    def liquidar(self, ano, valor_cartera_eur_medio=0.0):
        """Cuota del ejercicio 'ano' (se paga en junio de ano+1)."""
        self.perdidas = [p for p in self.perdidas if ano - p[0] <= 4 and p[1] > 1e-6]
        g = self.ganancias.get(ano, 0.0)
        div = RPD_MODELO * valor_cartera_eur_medio
        extra_div = 0.04 * div      # 15 % ya retenido en EE. UU.; Espana cobra hasta el 19 %
        if g < 0:
            self.perdidas.append([ano, -g])
            base = 0.0
        else:
            base = g
            for p in sorted(self.perdidas):
                u = min(p[1], base)
                p[1] -= u
                base -= u
        c = cuota(base) + extra_div
        self.pagado[ano] = round(c, 2)
        return c


def simular_neto(fechas, cierres_ff, rets, sc_por_fecha, sectores, fx, elegir, n=10, tope=0.3,
                 retener=2, banda=0.02, capital_eur=5000.0):
    """Misma seleccion que la v4.3 (elegir, inv_vol, banda 2 %), pero con
    acciones, lotes fiscales en EUR, pago de IRPF en junio y venta final."""
    fxd = fx.reindex(cierres_ff.index).ffill().bfill()
    d0 = fechas[0]
    caja = capital_eur * float(fxd.loc[d0])          # una sola conversion a USD
    acc = {}
    h = Hacienda()
    curva = []
    pagos_pendientes = set()
    valores_ano = {}
    for i, d in enumerate(fechas[:-1]):
        px = cierres_ff.loc[d]
        f_x = float(fxd.loc[d])
        valor = caja + sum(a * float(px[t]) for t, a in acc.items())
        valores_ano.setdefault(d.year, []).append(valor / f_x)
        # junio: se paga el IRPF del ano anterior vendiendo una parte de todo
        if d.month >= 6 and (d.year - 1) not in h.pagado and (d.year - 1) >= fechas[0].year:
            cuota_eur = h.liquidar(d.year - 1, float(np.mean(valores_ano.get(d.year - 1, [0]))))
            pagar = cuota_eur * f_x
            if pagar > 0:
                frac = min(pagar / valor, 1.0)
                for t in list(acc):
                    v = acc[t] * frac
                    h.venta(d, t, v, float(px[t]), f_x)
                    caja += v * float(px[t]) * (1 - SPREAD) - ORDEN_USD
                    acc[t] -= v
                caja -= pagar
                valor = caja + sum(a * float(px[t]) for t, a in acc.items())
        sc = sc_por_fecha.get(d)
        if sc is None or not len(sc):
            curva.append((d, valor / f_x))
            continue
        actuales = [t for t, a in acc.items() if a > 1e-9] or None
        top = elegir(sc, n, tope, sectores, actuales, retener)
        v = rets.loc[:d, top].iloc[-63:].std().replace(0, np.nan)
        w = (1 / v).fillna(0)
        w = w / w.sum() if w.sum() > 0 else pd.Series(1 / len(top), index=top)
        actual_w = {t: acc.get(t, 0) * float(px[t]) / valor for t in set(acc) | set(w.index)}
        objetivo = {}
        for t in set(actual_w) | set(w.index):
            wt = float(w.get(t, 0.0))
            wa = actual_w.get(t, 0.0)
            if wa > 0 and wt > 0 and abs(wt - wa) < banda:
                wt = wa
            objetivo[t] = wt
        s = sum(objetivo.values())
        objetivo = {t: x / s for t, x in objetivo.items()} if s > 1 else objetivo
        for t, wt in sorted(objetivo.items(), key=lambda kv: kv[1] - actual_w.get(kv[0], 0)):  # ventas primero
            p = float(px[t])
            dif = wt * valor / p - acc.get(t, 0.0)
            if abs(dif * p) < 1:
                continue
            if dif < 0:
                h.venta(d, t, -dif, p, f_x)
                caja += -dif * p * (1 - SPREAD) - ORDEN_USD
            else:
                compra = min(dif, max(caja - ORDEN_USD, 0) / (p * (1 + SPREAD)))
                if compra <= 0:
                    continue
                h.compra(d, t, compra, p, f_x)
                caja -= compra * p * (1 + SPREAD) + ORDEN_USD
                dif = compra
            acc[t] = acc.get(t, 0.0) + dif
            if acc[t] <= 1e-9:
                acc.pop(t)
        curva.append((d, (caja + sum(a * float(px[t]) for t, a in acc.items())) / f_x))
    # venta final y pago de todo lo pendiente
    fin = fechas[-1]
    px, f_x = cierres_ff.loc[fin], float(fxd.loc[fin])
    bruto = (caja + sum(a * float(px[t]) for t, a in acc.items())) / f_x
    for t, a in list(acc.items()):
        h.venta(fin, t, a, float(px[t]), f_x)
        caja += a * float(px[t]) * (1 - SPREAD) - ORDEN_USD
    for ano in range(fechas[0].year, fin.year + 1):
        if ano not in h.pagado:
            caja -= h.liquidar(ano, float(np.mean(valores_ano.get(ano, [0])))) * f_x
    neto = caja / f_x
    return {"neto_eur": neto, "bruto_eur_antes_de_vender": bruto, "impuestos_por_ano": h.pagado,
            "curva_bruta": pd.Series(dict(curva))}


def fondo_neto(fechas, spy, fx, capital_eur=5000.0):
    fxd = fx.reindex(spy.index).ffill().bfill()
    d0, d1 = fechas[0], fechas[-1]
    anos = (d1 - d0).days / 365.25
    usd = capital_eur * float(fxd.loc[d0]) * float(spy.loc[d1] / spy.loc[d0]) * (1 - TER_FONDO - FUGA_DIV_FONDO) ** anos
    eur = usd / float(fxd.loc[d1])
    return eur - cuota(eur - capital_eur), eur


def comparar(todas, cierres_ff, rets, sc, sectores, bench, elegir, capital=5000.0):
    fx, fuente = cambio_eurusd()
    fin = todas[-1]
    ventanas = {"2a": fin - pd.DateOffset(years=2), "2023-26": pd.Timestamp("2022-12-30"),
                "5a": fin - pd.DateOffset(years=5), "10a": fin - pd.DateOffset(years=10)}
    out = {"fuente_cambio": fuente, "supuestos": {
        "tramos": TRAMOS[:-1] + [("resto", 0.30)], "rpd_modelo": RPD_MODELO, "ter_fondo": TER_FONDO,
        "fuga_dividendos_fondo": FUGA_DIV_FONDO, "orden_usd": ORDEN_USD, "spread": SPREAD}}
    spy = bench.reindex(cierres_ff.index).ffill()
    for k, ini in ventanas.items():
        fechas = [d for d in todas if d >= ini]
        if len(fechas) < 13:
            continue
        anos = (fechas[-1] - fechas[0]).days / 365.25
        m = simular_neto(fechas, cierres_ff, rets, sc, sectores, fx, elegir, capital_eur=capital)
        f_neto, f_bruto = fondo_neto(fechas, spy, fx, capital)
        cagr = lambda x: round(100 * ((x / capital) ** (1 / anos) - 1), 2)
        out[k] = {"desde": str(fechas[0].date()), "anos": round(anos, 1),
                  "modelo_neto_eur": round(m["neto_eur"], 0), "fondo_neto_eur": round(f_neto, 0),
                  "modelo_bruto_eur": round(m["bruto_eur_antes_de_vender"], 0), "fondo_bruto_eur": round(f_bruto, 0),
                  "modelo_cagr_neto": cagr(m["neto_eur"]), "fondo_cagr_neto": cagr(f_neto),
                  "ventaja_anual_pp": round(cagr(m["neto_eur"]) - cagr(f_neto), 2),
                  "ventaja_eur": round(m["neto_eur"] - f_neto, 0),
                  "impuestos_modelo_por_ano": m["impuestos_por_ano"]}
        print(f"  {k:<8} desde {fechas[0].date()}: modelo {out[k]['modelo_neto_eur']:.0f} EUR netos "
              f"({out[k]['modelo_cagr_neto']}%/ano) | fondo indexado {out[k]['fondo_neto_eur']:.0f} EUR "
              f"({out[k]['fondo_cagr_neto']}%/ano) | ventaja {out[k]['ventaja_anual_pp']} pp/ano")
    return out
