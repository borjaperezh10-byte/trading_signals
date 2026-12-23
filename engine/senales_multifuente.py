"""
=============================================================================
 SENYALES MULTIFUENTE (cartera fantasma en sombra)
=============================================================================

 Aplica cada dia el modelo validado en los laboratorios a los valores
 ACTUALES del S&P 500:
   - notas por fuente (tendencia, calidad, resultados, valoracion,
     directivos, estabilidad, sorpresa SEC)
   - pesos adaptativos calculados por el laboratorio de cartera
     (public/data/lab_cartera.json -> pesos_hoy)
   - cartera: N valores, reparto inverso a la volatilidad, rebalanceo
     mensual (primer dia de mercado de cada mes)

 Mantiene su propia cartera fantasma de 5.000 EUR en
 public/data/multifuente.json. No toca las carteras pullback y momentum.
 Es una prueba en sombra: sirve para medir el modelo con precios que
 todavia no existian cuando se diseno.
=============================================================================
"""

import json
import sys
import os
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import lab_multifuente as L
from lab_cartera import cargar_sectores, elegir
from universo_historico import cargar_composicion, normalizar

DIR = os.path.dirname(os.path.abspath(__file__))
DATOS = os.path.join(DIR, "..", "public", "data")
RUTA = os.path.join(DATOS, "multifuente.json")
RUTA_LAB = os.path.join(DATOS, "lab_cartera.json")
CAPITAL = 5000.0
COSTE = 0.0005          # Interactive Brokers: horquilla en bolsa de EEUU, por lado
ORDEN_EUR = 0.35        # Interactive Brokers: ~0,35 USD minimo por orden
MIN_AJUSTE = 100.0      # no se retoca un valor que sigue si el ajuste es < 100 EUR (2%)
RETENER = 2             # histeresis: se vende solo al salir de los 2n mejores
CONFIG_DEFECTO = {"notas": "adaptativo", "n": 20, "reparto": "inv_vol", "tope": None}
REFRESCO_DIAS = 7
PESO_MAX = 0.15         # regla de riesgo fija: ningun valor pesa mas del 15%

FRASES = {  # (a favor, en contra) por fuente
    "tendencia": ("lleva meses subiendo con fuerza", "su precio viene cayendo o está bajo su media de 200 sesiones"),
    "calidad": ("negocio rentable y poco endeudado", "rentabilidad baja o mucha deuda para su tamaño"),
    "resultados": ("superó previsiones y los analistas mejoran su recomendación", "decepcionó en resultados o los analistas la rebajan"),
    "valoracion": ("barata frente a lo que gana y genera en caja", "cara frente a lo que gana y genera en caja"),
    "directivos": ("sus directivos han comprado acciones recientemente", ""),
    "estabilidad": ("se mueve poco (baja volatilidad)", "muy volátil"),
    "sorpresa_sec": ("su beneficio por acción crece frente al mismo trimestre del año pasado", "su beneficio por acción cae frente al mismo trimestre del año pasado"),
    "reaccion_resultados": ("el mercado premió sus últimos resultados", "el mercado castigó sus últimos resultados"),
    "maximo_52s": ("cotiza cerca de su máximo del último año", "lejos de su máximo del último año"),
    "precio_objetivo": ("los analistas suben su precio objetivo", "los analistas bajan su precio objetivo"),
    "casas_buenas": ("casas de análisis con buen historial la mejoran", "casas de análisis con buen historial la empeoran"),
    "cortos": ("pocas apuestas bajistas contra ella", "muchas apuestas bajistas contra ella"),
    "rentabilidad_bruta": ("margen bruto alto sobre sus activos", "margen bruto bajo sobre sus activos"),
    "pead_volumen": ("subió con volumen muy alto tras sus resultados", "cayó con volumen muy alto tras sus resultados"),
    "inversores_13f": ("entre las mayores posiciones de Buffett, Klarman, Einhorn o Tepper", "fuera de las carteras de los grandes inversores value"),
}


def argumentos(fila):
    a_favor, en_contra = [], []
    for f, v in fila.items():
        if v is None or f not in FRASES:
            continue
        sombra = " (fuente en sombra)" if f in L.SOMBRA else ""
        if v >= 0.5 and FRASES[f][0]:
            a_favor.append(FRASES[f][0] + sombra)
        elif v <= -0.5 and FRASES[f][1]:
            en_contra.append(FRASES[f][1] + sombra)
    return a_favor, en_contra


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
    return w       # fundamentales y eventos se refrescan semanalmente


def refrescar_cache(ruta):
    if os.path.exists(ruta):
        edad = (time.time() - os.path.getmtime(ruta)) / 86400
        if edad > REFRESCO_DIAS:
            os.replace(ruta, ruta + ".previa")


def conservar_previa(datos, ruta):
    """Si la descarga nueva viene vacia para un valor (SEC caida, corte de red),
    se queda con los datos que ya habia."""
    if not os.path.exists(ruta + ".previa"):
        return datos
    previa = pd.read_pickle(ruta + ".previa")
    rescatados = [t for t, v in previa.items() if v is not None and datos.get(t) is None]
    if rescatados:
        datos.update({t: previa[t] for t in rescatados})
        pd.to_pickle(datos, ruta)
        print(f"  {len(rescatados)} valores sin descarga nueva: se conservan los datos anteriores")
    os.remove(ruta + ".previa")
    return datos


# Congelacion (Borja, 2026-12-09): la v4.3 no se toca hasta el rebalanceo de
# junio de 2027. Aunque un laboratorio recomiende otra cosa, se usa esta.
CONGELADA_HASTA = "2027-06-07"
CONFIG_CONGELADA = {"notas": "iguales", "n": 10, "reparto": "inv_vol", "tope": 0.3,
                    "etiqueta": "igual|n10|inv_vol|sect30|sinvol", "retener": 2, "banda": 0.02,
                    "version": "4.3", "supera_criterio": True}


def leer_lab():
    if str(datetime.now(timezone.utc).date()) < CONGELADA_HASTA:
        cfg = dict(CONFIG_CONGELADA, congelada_hasta=CONGELADA_HASTA)
        return {f: 1 / len(L.PESOS) for f in L.PESOS}, cfg
    pesos, cfg = None, dict(CONFIG_DEFECTO)
    if os.path.exists(RUTA_LAB):
        lab = json.load(open(RUTA_LAB))
        pesos = lab.get("pesos_hoy")
        cfg.update(lab.get("recomendada") or {})
    if not pesos:
        p = pd.Series(L.PESOS, dtype=float)
        pesos = (p / p.sum()).to_dict()
    if cfg["notas"] == "iguales":
        pesos = {f: 1 / len(L.PESOS) for f in L.PESOS}
    return pesos, cfg


def main():
    import yfinance as yf
    hoy = datetime.now(timezone.utc).date()
    pesos, cfg = leer_lab()
    print(f"Pesos: {pesos}\nConfig: {cfg}")

    comp = cargar_composicion()
    miembros = sorted({normalizar(t) for t in str(comp.iloc[-1]["tickers"]).split(",") if t})
    print(f"{len(miembros)} miembros actuales del S&P 500")

    crudo = yf.download(miembros + ["SPY"], period="420d", auto_adjust=True,
                        progress=False, threads=True)
    import cierres_respaldo
    cierres, de_alpaca = cierres_respaldo.completar(crudo["Close"].dropna(how="all"))
    if "Volume" in crudo:
        L.VOLUMENES = crudo["Volume"]
    cierres = cierres.loc[:, cierres.notna().sum() > 260]
    fecha = cierres.index[-1]
    tickers = [t for t in miembros if t in cierres.columns]
    mascara = pd.DataFrame(True, index=cierres.index, columns=tickers)

    refrescar_cache(L.CACHE_SEC)
    sec = conservar_previa(L.cargar_sec(tickers), L.CACHE_SEC)
    ins = L.cargar_insiders(pd.Timestamp(hoy) - pd.Timedelta(days=400), pd.Timestamp(hoy))
    yh = L.cargar_yahoo(tickers, max_dias=REFRESCO_DIAS)
    sectores = cargar_sectores(tickers)

    notas, _ = L.notas_en(fecha, cierres[tickers], mascara, sec, ins, yh)
    combinada = L.combinar(notas, pesos)
    # Retencion: un valor en cartera se mantiene mientras siga entre los 2n
    # mejores (en el laboratorio baja la rotacion de ~90% a ~57% al mes).
    try:
        _prev = json.load(open(RUTA))
        actuales = [] if _prev.get("es_demo") else list(_prev.get("posiciones", {}))
    except (OSError, ValueError):
        actuales = []
    top = elegir(combinada, cfg["n"], cfg["tope"], sectores, actuales, cfg.get("retener", RETENER))
    r63 = cierres[top].pct_change().iloc[-63:]
    if cfg["reparto"] == "inv_vol":
        w = 1 / r63.std()
        w = w / w.sum()
    else:
        w = pd.Series(1 / len(top), index=top)
    w = limitar_pesos(w)

    # --- cortafuegos: nada se escribe ni se opera si los precios no cuadran ---
    import watchdog
    try:
        previo_wd = json.load(open(RUTA)) if os.path.exists(RUTA) else {}
    except ValueError:
        previo_wd = {}
    entradas = {}
    for o in previo_wd.get("operaciones", []):
        if o.get("accion") == "compra" and o["ticker"] in previo_wd.get("posiciones", {}):
            entradas[o["ticker"]] = float(o["precio"])
    candidatos = sorted(set(top) | set(combinada.sort_values(ascending=False).index[:20]) | set(actuales))
    cobertura = {f: float(notas[f].notna().mean()) for f in L.PESOS}
    salud = watchdog.validar(cierres, candidatos, entradas, RUTA, cobertura, de_alpaca)
    if not salud["ok"]:
        print("Cortafuegos BLOQUEADO: no se actualiza la cartera, ni el registro, ni Alpaca.")
        sys.exit(3)

    # --- cartera fantasma ---------------------------------------------------
    previo = json.load(open(RUTA)) if os.path.exists(RUTA) else None
    estado = previo if previo and not previo.get("es_demo") else {
        "capital_inicial": CAPITAL, "cash": CAPITAL, "posiciones": {},
        "historico": [], "ultimo_rebalanceo": None, "operaciones": []}
    px = cierres.iloc[-1]
    # Splits: Yahoo ajusta los precios pasados; las acciones guardadas no.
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
            # las operaciones antiguas NO se tocan; se apunta el split para que
            # quien calcule rentabilidades multiplique acciones (y divida precios)
            # de las operaciones anteriores a esa fecha por el factor
            for f_sp, fac in nuevos.items():
                estado.setdefault("ajustes_split", []).append(
                    {"ticker": t, "fecha": str(f_sp.date()), "factor": float(fac)})
            print(f"  Split en {t}: factor {float(nuevos.prod()):g}")
    # sesiones perdidas (proceso bloqueado o sin lanzar): solo valoracion, sin decisiones
    import huecos
    huecos.rellenar(estado, cierres, fecha)
    valor_pos = sum(acc * float(px.get(t, np.nan)) for t, acc in estado["posiciones"].items()
                    if pd.notna(px.get(t, np.nan)))
    equity = estado["cash"] + valor_pos
    mes = fecha.strftime("%Y-%m")
    if estado["ultimo_rebalanceo"] != mes:
        # colchon para comisiones y diferencial: el efectivo no puede quedar negativo
        invertible = equity - (len(top) + len(estado["posiciones"])) * ORDEN_EUR - COSTE * 2 * equity - 5.0
        objetivo = {t: invertible * float(w[t]) / float(px[t]) for t in top}
        todos = set(objetivo) | set(estado["posiciones"])
        for t in sorted(todos):
            antes = estado["posiciones"].get(t, 0.0)
            despues = objetivo.get(t, 0.0)
            delta = despues - antes
            if abs(delta * float(px[t])) < 1:
                continue
            if antes > 0 and despues > 0 and abs(delta * float(px[t])) < MIN_AJUSTE:
                continue
            importe = delta * float(px[t])
            estado["cash"] -= importe + abs(importe) * COSTE + ORDEN_EUR
            estado["operaciones"].append({"fecha": str(fecha.date()), "ticker": t,
                                          "accion": "compra" if delta > 0 else "venta",
                                          "acciones": round(abs(delta), 4),
                                          "precio": round(float(px[t]), 2),
                                          "importe": round(abs(importe), 2)})
            if despues > 0:
                estado["posiciones"][t] = despues
            else:
                estado["posiciones"].pop(t, None)
        estado["ultimo_rebalanceo"] = mes
        valor_pos = sum(acc * float(px[t]) for t, acc in estado["posiciones"].items())
        equity = estado["cash"] + valor_pos
        print(f"Rebalanceo de {mes}: {len(estado['posiciones'])} posiciones")
    spy = float(px["SPY"])
    punto = {"fecha": str(fecha.date()), "equity": round(equity, 2), "spy": round(spy, 2)}
    if estado["historico"] and estado["historico"][-1]["fecha"] == punto["fecha"]:
        estado["historico"][-1] = punto
    else:
        estado["historico"].append(punto)
    estado["operaciones"] = estado["operaciones"][-300:]

    detalle = []
    top30 = list(combinada.sort_values(ascending=False).index[:30])
    proximos = {}
    for t in top30:
        try:
            cal = yf.Ticker(t).calendar
            fechas = cal.get("Earnings Date") if isinstance(cal, dict) else None
            if fechas:
                proximos[t] = str(pd.Timestamp(fechas[0]).date())
        except Exception:
            pass
    for t in top30:
        fila = {"ticker": t, "sector": sectores.get(t, "Desconocido"),
                "nota": round(float(combinada[t]), 3),
                "en_cartera": t in estado["posiciones"],
                "peso_objetivo": round(float(w.get(t, 0)), 3),
                "fuentes": {f: (None if pd.isna(notas.at[t, f]) else round(float(notas.at[t, f]), 2))
                            for f in L.TODAS}}
        fila["a_favor"], fila["en_contra"] = argumentos(fila["fuentes"])
        fila["proximos_resultados"] = proximos.get(t)
        serie = cierres[t].dropna().iloc[-250:]
        fila["precios"] = [[str(i.date()), round(float(v), 2)] for i, v in serie.items()]
        detalle.append(fila)
    h0 = estado["historico"][0]
    estado.update({
        "actualizado": datetime.now(timezone.utc).isoformat(),
        "fecha_datos": str(fecha.date()),
        "pesos_fuentes": {k: round(v, 3) for k, v in pesos.items()},
        "config": cfg,
        "equity": round(equity, 2),
        "rentabilidad": round(100 * (equity / estado["capital_inicial"] - 1), 2),
        "rentabilidad_spy": round(100 * (spy / h0["spy"] - 1), 2),
        "ranking": detalle,
        "precios_posiciones": {t: round(float(px[t]), 4) for t in estado["posiciones"] if pd.notna(px.get(t, np.nan))},
    })
    # allow_nan=False: un NaN no es JSON valido y rompe la web; mejor fallar sin escribir
    texto = json.dumps(estado, indent=1, ensure_ascii=False, default=str, allow_nan=False)
    with open(RUTA, "w") as f:
        f.write(texto)
    print(f"Equity {equity:.2f} EUR | guardado {RUTA}")
    guardar_ranking_completo(combinada, notas, sectores, estado, w, cfg, proximos, fecha)
    registrar_senales(top30[:10], combinada, cierres, fecha)
    registrar_lote(combinada, notas, sectores, estado, w, cierres, fecha, cfg)
    foto_mensual(combinada, cierres, fecha)
    foto_fuentes(notas, cierres, fecha)


DIR_FOTOS = os.path.join(DATOS, "fotos_ranking")


def _proximos_calendario(hoy):
    """Proximas fechas de resultados de los calendarios ya descargados
    (Finnhub y calendario.json), para no pedir 500 tickers a Yahoo."""
    fechas = {}
    for nombre, clave in (("finnhub_sombra.json", "proximos_resultados"), ("calendario.json", "resultados")):
        ruta = os.path.join(DATOS, nombre)
        if not os.path.exists(ruta):
            continue
        try:
            for e in json.load(open(ruta)).get(clave, []):
                t, f = e.get("ticker"), e.get("fecha")
                if t and f and f >= str(hoy.date()) and (t not in fechas or f < fechas[t]):
                    fechas[t] = f
        except Exception:
            pass
    return fechas


def guardar_ranking_completo(combinada, notas, sectores, estado, w, cfg, proximos, fecha):
    """Ranking entero (~500 valores) sin precios, para la pestana Ranking."""
    cal = _proximos_calendario(fecha)
    orden = combinada.dropna().sort_values(ascending=False)
    filas = []
    for puesto, (t, v) in enumerate(orden.items(), 1):
        filas.append({
            "ticker": t, "sector": sectores.get(t, "Desconocido"), "nota": round(float(v), 3),
            "puesto": puesto,
            **{f: (None if f not in notas.columns or pd.isna(notas.at[t, f]) else round(float(notas.at[t, f]), 2))
               for f in ("tendencia", "calidad", "resultados", "valoracion")},
            "en_cartera": t in estado["posiciones"],
            "peso_objetivo": round(float(w.get(t, 0)), 3),
            "proximos_resultados": proximos.get(t) or cal.get(t),
        })
    with open(os.path.join(DATOS, "ranking_completo.json"), "w") as f:
        json.dump({"fecha_datos": str(fecha.date()), "n_cartera": int(cfg["n"]),
                   "retener": int(cfg.get("retener", RETENER)), "filas": filas}, f, ensure_ascii=False)
    print(f"Ranking completo guardado: {len(filas)} valores")


def foto_mensual(combinada, cierres, fecha):
    """Una vez al mes guarda el ranking COMPLETO (~500 valores) con su precio,
    y una huella SHA-256 del contenido para poder demostrar que no se toco
    despues. Luego mide por deciles (D10 = mejores notas) la rentabilidad a
    20 y 60 sesiones frente al SPY."""
    import hashlib
    os.makedirs(DIR_FOTOS, exist_ok=True)
    mes = fecha.strftime("%Y-%m")
    ruta = os.path.join(DIR_FOTOS, f"{mes}.json")
    if not os.path.exists(ruta):
        filas = {t: {"nota": round(float(v), 4), "precio": round(float(cierres[t].loc[fecha]), 4)}
                 for t, v in combinada.dropna().items() if t in cierres.columns and pd.notna(cierres[t].loc[fecha])}
        cuerpo = {"fecha": str(fecha.date()), "spy": round(float(cierres["SPY"].loc[fecha]), 4), "ranking": filas}
        texto = json.dumps(cuerpo, sort_keys=True)
        cuerpo["sha256"] = hashlib.sha256(texto.encode()).hexdigest()
        with open(ruta, "w") as f:
            json.dump(cuerpo, f)
        print(f"Foto mensual del ranking guardada: {mes} ({len(filas)} valores, sha256 {cuerpo['sha256'][:12]})")
    # evaluacion por deciles de todas las fotos
    resumen = {}
    idx = cierres.index
    for nombre in sorted(os.listdir(DIR_FOTOS)):
        foto = json.load(open(os.path.join(DIR_FOTOS, nombre)))
        f0 = pd.Timestamp(foto["fecha"])
        if f0 not in idx:
            continue
        pos = idx.get_loc(f0)
        r = pd.DataFrame(foto["ranking"]).T
        r["decil"] = pd.qcut(r["nota"].rank(method="first"), 10, labels=range(1, 11)).astype(int)
        fila = {}
        for h in (20, 60):
            if pos + h >= len(idx):
                continue
            p1 = cierres.iloc[pos + h].reindex(r.index)
            s1 = float(cierres["SPY"].iloc[pos + h]) / foto["spy"] - 1
            extra = (p1 / r["precio"].astype(float) - 1 - s1) * 100
            fila[str(h)] = {str(k): round(float(v), 2) for k, v in extra.groupby(r["decil"]).mean().items()}
        if fila:
            resumen[nombre[:-5]] = fila
    reg = json.load(open(RUTA_REGISTRO)) if os.path.exists(RUTA_REGISTRO) else {"senales": []}
    reg["deciles"] = resumen
    with open(RUTA_REGISTRO, "w") as f:
        json.dump(reg, f, indent=1)


RUTA_REGISTRO = os.path.join(DATOS, "registro_senales.json")
HORIZONTES = (5, 20, 60)


def registrar_senales(top, combinada, cierres, fecha):
    """Registro inmutable: cada dia se apuntan las 10 mejores notas con su
    precio de cierre y el del SPY. Nunca se reescriben; solo se les anade el
    resultado a 5, 20 y 60 sesiones frente al SPY cuando ya ha pasado."""
    reg = json.load(open(RUTA_REGISTRO)) if os.path.exists(RUTA_REGISTRO) else {"senales": []}
    dia = str(fecha.date())
    if not any(x["fecha"] == dia for x in reg["senales"]):
        spy0 = float(cierres["SPY"].loc[fecha])
        for i, t in enumerate(top):
            reg["senales"].append({"fecha": dia, "puesto": i + 1, "ticker": t,
                                   "nota": round(float(combinada[t]), 3),
                                   "precio": round(float(cierres[t].loc[fecha]), 4),
                                   "spy": round(spy0, 4), "resultado": {}})
    idx = cierres.index
    for x in reg["senales"]:
        f = pd.Timestamp(x["fecha"])
        if f not in idx or x["ticker"] not in cierres.columns:
            continue
        pos = idx.get_loc(f)
        for h in HORIZONTES:
            k = str(h)
            if k in x["resultado"] or pos + h >= len(idx):
                continue
            p1 = cierres[x["ticker"]].iloc[pos + h]
            s1 = cierres["SPY"].iloc[pos + h]
            if pd.notna(p1) and pd.notna(s1):
                r, rs = p1 / x["precio"] - 1, s1 / x["spy"] - 1
                x["resultado"][k] = {"accion": round(100 * r, 2), "spy": round(100 * rs, 2),
                                     "extra": round(100 * (r - rs), 2)}
    resumen = {}
    for h in HORIZONTES:
        ex = [x["resultado"][str(h)]["extra"] for x in reg["senales"] if str(h) in x["resultado"]]
        resumen[str(h)] = ({"n": len(ex), "extra_medio": round(float(np.mean(ex)), 2),
                            "baten_spy_pct": round(100 * float(np.mean([e > 0 for e in ex])), 1)}
                           if ex else {"n": 0})
    reg["resumen"] = resumen
    reg["actualizado"] = datetime.now(timezone.utc).isoformat()
    with open(RUTA_REGISTRO, "w") as f:
        json.dump(reg, f, indent=1)
    print(f"Registro de senales: {len(reg['senales'])} apuntes; resumen {resumen}")


DIR_FUENTES = os.path.join(DATOS, "fotos_fuentes")


def foto_fuentes(notas, cierres, fecha):
    """Una vez por semana (primera sesion de la semana) guarda la nota de CADA
    fuente, activa o en sombra, para todos los valores, con su precio. Es la
    base del informe trimestral de fuentes (IC a 20 y 60 sesiones en vivo)."""
    idx = cierres.index
    pos = idx.get_loc(fecha)
    if pos > 0 and idx[pos - 1].isocalendar()[1] == fecha.isocalendar()[1]:
        return
    os.makedirs(DIR_FUENTES, exist_ok=True)
    ruta = os.path.join(DIR_FUENTES, f"{fecha.date()}.json")
    if os.path.exists(ruta):
        return
    cols = [c for c in notas.columns if not c.startswith("_")]
    cuerpo = {"fecha": str(fecha.date()),
              "precios": {t: round(float(cierres[t].loc[fecha]), 4) for t in notas.index
                          if pd.notna(cierres[t].loc[fecha])},
              "notas": {c: {t: round(float(v), 3) for t, v in notas[c].dropna().items()} for c in cols}}
    with open(ruta, "w") as f:
        json.dump(cuerpo, f, separators=(",", ":"))
    print(f"Foto semanal de fuentes: {len(cols)} fuentes, {len(cuerpo['precios'])} valores")


def _huella(lote):
    import hashlib
    items = [{"t": x["ticker"], "r": x["puesto"], "c": x["cubo"], "n": round(float(x["nota"]), 6),
              "p": round(float(x["precio_base"]), 4)} for x in sorted(lote["senales"], key=lambda x: (x["puesto"], x["ticker"]))]
    texto = json.dumps({"id": lote["id"], "fecha": lote["fecha_senal"], "spy": round(float(lote["spy_base"]), 4),
                        "items": items}, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(texto.encode()).hexdigest()


def registrar_lote(combinada, notas, sectores, estado, w, cierres, fecha, cfg):
    """Lote sellado cada semana (primera sesion de la semana) y cada dia de
    rebalanceo: 10 mejores, puestos 11-20 y 10 peores, con huella SHA-256.
    Las ventanas a 5, 20 y 60 sesiones se rellenan una sola vez, con la serie
    ajustada (precio de la fecha de evaluacion / precio de la fecha de senal),
    asi un split posterior no deforma el resultado."""
    reg = json.load(open(RUTA_REGISTRO)) if os.path.exists(RUTA_REGISTRO) else {}
    lotes = reg.setdefault("lotes", [])
    idx = cierres.index
    pos = idx.get_loc(fecha)
    nueva_semana = pos == 0 or idx[pos - 1].isocalendar()[1] != fecha.isocalendar()[1]
    rebalanceo = any(o["fecha"] == str(fecha.date()) for o in estado.get("operaciones", []))
    version = str(cfg.get("version") or "4.3")
    lid = f"{fecha.date()}_v{version}"
    if (nueva_semana or rebalanceo or not lotes) and not any(l["id"] == lid for l in lotes):
        orden = combinada.dropna().sort_values(ascending=False)
        cubos = [("top10", orden.index[:10]), ("retencion_11_20", orden.index[10:20]), ("bottom10", orden.index[-10:])]
        senales = []
        for cubo, ts in cubos:
            for t in ts:
                if pd.isna(cierres[t].loc[fecha]):
                    continue
                senales.append({"ticker": t, "sector": sectores.get(t, "Desconocido"), "cubo": cubo,
                                "puesto": int(orden.index.get_loc(t)) + 1, "en_cartera": t in estado["posiciones"],
                                "peso_objetivo": round(float(w.get(t, 0)), 4), "nota": round(float(orden[t]), 4),
                                "fuentes": {f: (None if pd.isna(notas.at[t, f]) else round(float(notas.at[t, f]), 4))
                                            for f in ("tendencia", "calidad", "resultados", "valoracion")},
                                "precio_base": round(float(cierres[t].loc[fecha]), 4),
                                "evaluacion": {}})
        lote = {"id": lid, "fecha_senal": str(fecha.date()), "modelo_version": version,
                "spy_base": round(float(cierres["SPY"].loc[fecha]), 4), "senales": senales}
        lote["sha256"] = _huella(lote)
        lotes.append(lote)
        print(f"Lote sellado {lid}: {len(senales)} senales, sha256 {lote['sha256'][:12]}")
    alfas = {h: {"top10": [], "bottom10": []} for h in HORIZONTES}
    maduros = {h: 0 for h in HORIZONTES}
    rotos = 0
    for lote in lotes:
        if _huella(lote) != lote["sha256"]:
            rotos += 1
            lote["integridad_ok"] = False
            continue
        f0 = pd.Timestamp(lote["fecha_senal"])
        if f0 not in idx:
            continue
        p0 = idx.get_loc(f0)
        for h in HORIZONTES:
            if p0 + h >= len(idx):
                continue
            maduros[h] += 1
            f1 = idx[p0 + h]
            spy = 100 * (float(cierres["SPY"].iloc[p0 + h]) / float(cierres["SPY"].iloc[p0]) - 1)
            for x in lote["senales"]:
                ev = x["evaluacion"]
                if str(h) not in ev and x["ticker"] in cierres.columns:
                    a0, a1 = cierres[x["ticker"]].iloc[p0], cierres[x["ticker"]].iloc[p0 + h]
                    if pd.notna(a0) and pd.notna(a1) and a0 > 0:
                        r = 100 * (float(a1) / float(a0) - 1)
                        ev[str(h)] = {"fecha": str(f1.date()), "ret": round(r, 2), "spy": round(spy, 2),
                                      "alfa": round(r - spy, 2)}
                if str(h) in ev and x["cubo"] in ("top10", "bottom10"):
                    alfas[h][x["cubo"]].append(ev[str(h)]["alfa"])
    media = lambda v: round(float(np.mean(v)), 2) if v else None
    reg["resumen_lotes"] = {
        "lotes": len(lotes), "maduros": {str(h): maduros[h] for h in HORIZONTES}, "integridad_rota": rotos,
        "alfa_top10": {str(h): media(alfas[h]["top10"]) for h in HORIZONTES},
        "acierto_top10_%": {str(h): (round(100 * float(np.mean([a > 0 for a in alfas[h]["top10"]])), 1)
                                     if alfas[h]["top10"] else None) for h in HORIZONTES},
        "spread_top_menos_bottom": {str(h): (round(media(alfas[h]["top10"]) - media(alfas[h]["bottom10"]), 2)
                                             if alfas[h]["top10"] and alfas[h]["bottom10"] else None)
                                    for h in HORIZONTES}}
    with open(RUTA_REGISTRO, "w") as f:
        json.dump(reg, f, indent=1)
    print(f"Lotes: {reg['resumen_lotes']}")


if __name__ == "__main__":
    main()
