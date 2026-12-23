"""
=============================================================================
 MODELOS ASPIRANTES (en vivo, congelados, aparte de la v4.3)
=============================================================================

 Aprobado por Borja el 2026-12-10. Dos modelos alternativos corren en vivo
 con su propia cartera ficticia de 5.000 EUR, para compararlos con la v4.3
 en el rebalanceo de junio de 2027 y, con mas datos, hacia diciembre de 2027.

 Reglas (fijadas HOY, antes de ver ningun dato en vivo):
   - Configuracion congelada: no se cambia nada hasta el 7-jun-2027. Cada
     aspirante lleva una huella SHA-256 de su configuracion.
   - Cuentan como ensayos en el Deflated Sharpe (363 -> 365).
   - No tocan la v4.3: leen el ranking que la v4.3 ya publico
     (ranking_completo.json) solo si el cortafuegos dio ok ese dia, y escriben
     unicamente public/data/aspirantes.json y public/data/fotos_aspirantes/.
   - Regla de junio: sigue la v4.3 salvo que un aspirante la supere con
     claridad (ver REGLA_JUNIO). No se elige "el que mas gano".

 Ademas mide el IC en vivo del ranking completo (~500 valores) de la v4.3 y
 de cada aspirante con las fotos mensuales, y activa la alarma si el IC a 20
 sesiones queda por debajo de -0,05 tres meses seguidos.
=============================================================================
"""

import hashlib
import json
import os
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

DIR = os.path.dirname(os.path.abspath(__file__))
DATOS = os.path.join(DIR, "..", "public", "data")
RUTA = os.path.join(DATOS, "aspirantes.json")
RUTA_RANKING = os.path.join(DATOS, "ranking_completo.json")
RUTA_SALUD = os.path.join(DATOS, "salud_pipeline.json")
DIR_FOTOS_V43 = os.path.join(DATOS, "fotos_ranking")
DIR_FOTOS = os.path.join(DATOS, "fotos_aspirantes")

# Mismos parametros de ejecucion que la cartera fantasma de la v4.3
CAPITAL = 5000.0
COSTE = 0.0005
ORDEN_EUR = 0.35
MIN_AJUSTE = 100.0
PESO_MAX = 0.15
FUENTES = ("tendencia", "calidad", "resultados", "valoracion")

REGISTRADO = "2026-12-10"
CONGELADOS_HASTA = "2027-06-07"
ASPIRANTES = {
    "v43_sin_calidad": {
        "nombre": "v4.3 sin Calidad",
        "motivo": "La fuente Calidad tiene IC negativo desde 2023. Mismas reglas que la v4.3 con las otras 3 fuentes al 33 %.",
        "pesos": {"tendencia": 1 / 3, "calidad": 0.0, "resultados": 1 / 3, "valoracion": 1 / 3},
        "n": 10, "reparto": "inv_vol", "tope": 0.3, "retener": 2,
    },
    "v42": {
        "nombre": "v4.2 (reparto a partes iguales)",
        "motivo": "Mas rentabilidad historica a 2-10 años pero mas caida. Mismo ranking que la v4.3; cada valor pesa lo mismo en lugar de repartir por volatilidad.",
        "pesos": {f: 0.25 for f in FUENTES},
        "n": 10, "reparto": "igual", "tope": 0.3, "retener": 2,
    },
}
REGLA_JUNIO = ("En junio de 2027 sigue la v4.3 salvo que un aspirante, medido desde el mismo dia, "
               "(1) gane al menos 3 puntos mas de rentabilidad acumulada, (2) no tenga mas caida maxima, "
               "y (3) tenga un IC medio en vivo del ranking (20 sesiones) mayor que el de la v4.3. "
               "Si se cumplen las tres, se propone el cambio a Borja; si no, los aspirantes siguen "
               "corriendo para una comparacion con mas datos hacia diciembre de 2027.")
ALARMA_IC = -0.05
ALARMA_MESES = 3


def huella(cfg):
    texto = json.dumps(cfg, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(texto.encode()).hexdigest()


def limitar_pesos(w, maximo=PESO_MAX):
    w = w / w.sum()
    for _ in range(20):
        exceso = w[w > maximo]
        if not len(exceso):
            break
        sobra = (exceso - maximo).sum()
        w[exceso.index] = maximo
        resto = w[w < maximo]
        w[resto.index] += sobra * resto / resto.sum()
    return w


def elegir(sc, n, tope, sectores, actuales=None, retener=None):
    """Copia de lab_cartera.elegir (para no importar el laboratorio)."""
    if retener and actuales:
        puesto = sc.rank(ascending=False)
        quedan = [t for t in actuales if t in puesto.index and puesto[t] <= n * retener]
        if quedan:
            sc = sc.copy()
            sc[quedan] = sc.max() + 1 + sc[quedan]
    orden = sc.sort_values(ascending=False).index
    if not tope:
        return list(orden[:n])
    maximo = max(1, int(round(n * tope)))
    cuenta, elegidos = {}, []
    for t in orden:
        s = sectores.get(t, "Desconocido")
        if cuenta.get(s, 0) >= maximo and s != "Desconocido":
            continue
        elegidos.append(t)
        cuenta[s] = cuenta.get(s, 0) + 1
        if len(elegidos) == n:
            break
    return elegidos


def nota_combinada(filas, pesos):
    df = pd.DataFrame(filas).set_index("ticker")
    w = pd.Series({k: v for k, v in pesos.items() if v > 0}, dtype=float)
    notas = df[list(w.index)].astype(float).fillna(0.0)
    return (notas * w).sum(axis=1) / w.sum()


def actualizar_cartera(estado, sc, sectores, cierres, cfg, fecha, yf):
    px = cierres.iloc[-1]
    aplicados = estado.setdefault("splits_aplicados", {})
    for t in list(estado["posiciones"]):
        try:
            sp = yf.Ticker(t).splits
        except Exception:
            continue
        if sp is None or not len(sp):
            continue
        sp.index = pd.to_datetime(sp.index).tz_localize(None)
        compras = [o["fecha"] for o in estado["operaciones"] if o["ticker"] == t]
        desde = pd.Timestamp(max([aplicados.get(t, "1900-01-01")] + compras[-1:]))
        nuevos = sp[sp.index > desde]
        if len(nuevos):
            estado["posiciones"][t] *= float(nuevos.prod())
            aplicados[t] = str(nuevos.index[-1].date())
    import huecos   # sesiones perdidas: solo valoracion, sin decisiones
    huecos.rellenar(estado, cierres, fecha)
    valor = sum(a * float(px[t]) for t, a in estado["posiciones"].items() if pd.notna(px.get(t, np.nan)))
    equity = estado["cash"] + valor
    mes = fecha.strftime("%Y-%m")
    if estado["ultimo_rebalanceo"] != mes:
        top = elegir(sc, cfg["n"], cfg["tope"], sectores, list(estado["posiciones"]), cfg["retener"])
        top = [t for t in top if t in cierres.columns and pd.notna(px.get(t, np.nan))]
        if cfg["reparto"] == "inv_vol":
            w = 1 / cierres[top].pct_change().iloc[-63:].std()
        else:
            w = pd.Series(1.0, index=top)
        w = limitar_pesos(w / w.sum())
        invertible = equity - (len(top) + len(estado["posiciones"])) * ORDEN_EUR - COSTE * 2 * equity - 5.0
        objetivo = {t: invertible * float(w[t]) / float(px[t]) for t in top}
        for t in sorted(set(objetivo) | set(estado["posiciones"])):
            antes, despues = estado["posiciones"].get(t, 0.0), objetivo.get(t, 0.0)
            delta = despues - antes
            if abs(delta * float(px[t])) < 1:
                continue
            if antes > 0 and despues > 0 and abs(delta * float(px[t])) < MIN_AJUSTE:
                continue
            importe = delta * float(px[t])
            estado["cash"] -= importe + abs(importe) * COSTE + ORDEN_EUR
            estado["operaciones"].append({"fecha": str(fecha.date()), "ticker": t,
                                          "accion": "compra" if delta > 0 else "venta",
                                          "acciones": round(abs(delta), 4), "precio": round(float(px[t]), 2),
                                          "importe": round(abs(importe), 2)})
            if despues > 0:
                estado["posiciones"][t] = despues
            else:
                estado["posiciones"].pop(t, None)
        estado["ultimo_rebalanceo"] = mes
        estado["pesos_objetivo"] = {t: round(float(w[t]), 4) for t in top}
        valor = sum(a * float(px[t]) for t, a in estado["posiciones"].items())
        equity = estado["cash"] + valor
        print(f"  Rebalanceo {mes}: {sorted(estado['posiciones'])}")
    punto = {"fecha": str(fecha.date()), "equity": round(equity, 2), "spy": round(float(px["SPY"]), 2)}
    if estado["historico"] and estado["historico"][-1]["fecha"] == punto["fecha"]:
        estado["historico"][-1] = punto
    else:
        estado["historico"].append(punto)
    estado["operaciones"] = estado["operaciones"][-300:]
    h0 = estado["historico"][0]
    estado["equity"] = round(equity, 2)
    estado["rentabilidad"] = round(100 * (equity / estado["capital_inicial"] - 1), 2)
    estado["rentabilidad_spy"] = round(100 * (float(px["SPY"]) / h0["spy"] - 1), 2)
    eq = pd.Series([h["equity"] for h in estado["historico"]])
    estado["caida_maxima"] = round(100 * float((eq / eq.cummax() - 1).min()), 2)
    estado["precios_posiciones"] = {t: round(float(px[t]), 4) for t in estado["posiciones"]}


def foto_mensual(clave, sc, cierres, fecha):
    os.makedirs(DIR_FOTOS, exist_ok=True)
    ruta = os.path.join(DIR_FOTOS, f"{clave}_{fecha.strftime('%Y-%m')}.json")
    if os.path.exists(ruta):
        return
    filas = {t: {"nota": round(float(v), 4), "precio": round(float(cierres[t].loc[fecha]), 4)}
             for t, v in sc.dropna().items() if t in cierres.columns and pd.notna(cierres[t].loc[fecha])}
    cuerpo = {"fecha": str(fecha.date()), "spy": round(float(cierres["SPY"].loc[fecha]), 4), "ranking": filas}
    cuerpo["sha256"] = hashlib.sha256(json.dumps(cuerpo, sort_keys=True).encode()).hexdigest()
    with open(ruta, "w") as f:
        json.dump(cuerpo, f)


def ic_fotos(rutas, cierres, h=20):
    """IC de Spearman entre la nota y la rentabilidad a h sesiones, por foto."""
    idx = cierres.index
    serie = {}
    for ruta in sorted(rutas):
        foto = json.load(open(ruta))
        f0 = pd.Timestamp(foto["fecha"])
        if f0 not in idx:
            continue
        pos = idx.get_loc(f0)
        if pos + h >= len(idx):
            continue
        r = pd.DataFrame(foto["ranking"]).T.astype(float)
        p1 = cierres.iloc[pos + h].reindex(r.index)
        ret = p1 / r["precio"] - 1
        ok = ret.notna()
        if ok.sum() < 100:
            continue
        serie[foto["fecha"][:7]] = round(float(r.loc[ok, "nota"].rank().corr(ret[ok].rank())), 4)
    return serie


def resumen_ic(serie):
    vals = list(serie.values())
    racha, peor = 0, 0
    for v in vals:
        racha = racha + 1 if v < ALARMA_IC else 0
        peor = max(peor, racha)
    media = float(np.mean(vals)) if vals else None
    t = float(media / (np.std(vals, ddof=1) / np.sqrt(len(vals)))) if len(vals) > 2 and np.std(vals, ddof=1) > 0 else None
    return {"meses": len(vals), "serie": serie, "media": None if media is None else round(media, 4),
            "t": None if t is None else round(t, 2), "alarma": peor >= ALARMA_MESES,
            "racha_bajo_umbral": racha}


def main():
    import yfinance as yf
    ranking = json.load(open(RUTA_RANKING))
    salud = json.load(open(RUTA_SALUD)) if os.path.exists(RUTA_SALUD) else {}
    if not salud.get("ok") or salud.get("datos_hasta") != ranking["fecha_datos"]:
        print("Cortafuegos de la v4.3 no dio ok para estos datos: no se actualizan los aspirantes.")
        return 0
    filas = ranking["filas"]
    sectores = {f["ticker"]: f.get("sector", "Desconocido") for f in filas}
    tickers = sorted(sectores)
    crudo = yf.download(tickers + ["SPY"], period="420d", auto_adjust=True, progress=False, threads=True)
    import cierres_respaldo
    cierres, _ = cierres_respaldo.completar(crudo["Close"].dropna(how="all"))
    fecha = cierres.index[-1]
    if str(fecha.date()) != ranking["fecha_datos"]:
        print(f"Precios de {fecha.date()} y ranking de {ranking['fecha_datos']}: no cuadran, no se actualiza.")
        return 0

    previo = json.load(open(RUTA)) if os.path.exists(RUTA) else {}
    salida = {"registrado": REGISTRADO, "congelados_hasta": CONGELADOS_HASTA,
              "ensayos_tras_registro": 365, "regla_junio": REGLA_JUNIO,
              "alarma_ic": {"umbral": ALARMA_IC, "meses_seguidos": ALARMA_MESES}, "aspirantes": {}}
    for clave, cfg in ASPIRANTES.items():
        h = huella(cfg)
        anterior = previo.get("aspirantes", {}).get(clave)
        if anterior and anterior.get("sha256") != h:
            sys.exit(f"La configuracion de {clave} cambio despues de registrarse: prohibido hasta {CONGELADOS_HASTA}.")
        estado = anterior or {"capital_inicial": CAPITAL, "cash": CAPITAL, "posiciones": {},
                              "historico": [], "ultimo_rebalanceo": None, "operaciones": [],
                              "inicio": str(fecha.date())}
        estado.update({"config": cfg, "sha256": h})
        sc = nota_combinada(filas, cfg["pesos"])
        print(f"{cfg['nombre']}:")
        actualizar_cartera(estado, sc, sectores, cierres, cfg, fecha, yf)
        foto_mensual(clave, sc, cierres, fecha)
        salida["aspirantes"][clave] = estado

    # comparacion con la v4.3 desde el mismo dia de inicio
    try:
        mf = json.load(open(os.path.join(DATOS, "multifuente.json")))
        hist = pd.Series({h["fecha"]: h["equity"] for h in mf["historico"]})
        inicio = min(e["inicio"] for e in salida["aspirantes"].values())
        tramo = hist[hist.index >= inicio]
        if len(tramo):
            salida["v43_desde_inicio"] = {
                "inicio": inicio, "rentabilidad": round(100 * (tramo.iloc[-1] / tramo.iloc[0] - 1), 2),
                "caida_maxima": round(100 * float((tramo / tramo.cummax() - 1).min()), 2)}
    except Exception as e:
        print("Sin comparacion con la v4.3:", e)

    # IC en vivo del ranking completo (fotos mensuales selladas)
    ic = {"v43": resumen_ic(ic_fotos([os.path.join(DIR_FOTOS_V43, n) for n in os.listdir(DIR_FOTOS_V43)], cierres))
          if os.path.isdir(DIR_FOTOS_V43) else resumen_ic({})}
    for clave in ASPIRANTES:
        rutas = [os.path.join(DIR_FOTOS, n) for n in os.listdir(DIR_FOTOS) if n.startswith(clave + "_")]
        ic[clave] = resumen_ic(ic_fotos(rutas, cierres))
    salida["ic_vivo_20s"] = ic
    salida["actualizado"] = datetime.now(timezone.utc).isoformat()
    salida["fecha_datos"] = str(fecha.date())
    with open(RUTA, "w") as f:
        json.dump(salida, f, indent=1, ensure_ascii=False, default=str)
    if ic["v43"]["alarma"]:
        print(f"ALARMA: IC del ranking v4.3 por debajo de {ALARMA_IC} {ALARMA_MESES} meses seguidos.")
    print("Guardado", RUTA)
    return 0


if __name__ == "__main__":
    sys.exit(main())
