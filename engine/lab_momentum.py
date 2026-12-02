"""
=============================================================================
 LABORATORIO MOMENTUM  --  misma validacion honesta, otra estrategia
=============================================================================

 Mismo protocolo que el laboratorio anterior:
   DISENYO    2015-2021  ->  se prueban todas las combinaciones
   VALIDACION 2022-2026  ->  solo las finalistas, una sola vez

 AnyADIDO IMPORTANTE: aqui comparamos SIEMPRE contra comprar y mantener
 el SPY en el mismo periodo. En el laboratorio anterior descubrimos que
 la mejor configuracion (8.8% anual) ni siquiera llegaba al indice (~13%).
 Batir al indice ajustando por riesgo es el listón real, no ganar dinero.

 UNIVERSO (--universo):
   historico  (por defecto) En cada fecha solo se pueden comprar los
              valores que ESTABAN en el S&P 500 ese dia, segun el
              repositorio publico fja05680/sp500. Corrige el sesgo de
              supervivencia. Anyade la FASE 4, que mide cuanto inflaba
              los resultados usar la lista de hoy.
   actual     El comportamiento anterior: lista de hoy (S&P 500 +
              Nasdaq 100) aplicada a toda la historia. Solo para comparar.
=============================================================================
"""

import argparse
import itertools
import json
import os
import sys

import pandas as pd

from momentum import BASE_MOM, MotorMomentum, construir_paneles
from lab import cargar_datos

FIN_DISENYO = "2021-12-31"
INI_VALIDACION = "2022-01-01"

# Mascara de pertenencia activa (None = sin restriccion de universo).
# Se fija en main() segun --universo.
MASCARA_ACTIVA = None


def rejilla():
    """Cada eje ataca una decision distinta del disenyo."""
    combos = []
    for lookback, n, colchon, pond, regimen in itertools.product(
        [126, 252],            # ventana de fuerza: 6 o 12 meses
        [5, 10, 15],           # cuantos valores en cartera
        [1.0, 1.5],            # colchon de rotacion
        ["igual", "inv_vol"],  # ponderacion
        [True, False],         # filtro de regimen de mercado
    ):
        cfg = dict(BASE_MOM)
        cfg.update({"lookback": lookback, "n_cartera": n, "colchon": colchon,
                    "ponderacion": pond, "usar_regimen": regimen})
        etq = (f"{lookback//21}m|n{n}|c{colchon}|{pond[:4]}"
               f"|{'reg' if regimen else 'sinreg'}")
        combos.append((etq, cfg))
    return combos


def evaluar(cfg, cierres, volumenes, bench, ini, fin, miembros=None):
    margen = pd.Timestamp(ini) - pd.Timedelta(days=500)
    c = cierres.loc[(cierres.index >= margen) & (cierres.index <= pd.Timestamp(fin))]
    v = volumenes.loc[c.index]
    b = bench.loc[(bench.index >= margen) & (bench.index <= pd.Timestamp(fin))]
    cal = c.index[c.index >= pd.Timestamp(ini)]
    cal = cal.intersection(b.index)
    if len(cal) < 100:
        return None
    mascara = miembros if miembros is not None else MASCARA_ACTIVA
    m, curva, _ = MotorMomentum(c, v, b, cfg, miembros=mascara).ejecutar(cal)

    # Diagnostico: un salto diario de mas del 40% en la curva de equity casi
    # siempre delata un dato de precio erroneo (o el rastro de un bug de
    # valoracion), no un movimiento real de mercado. Si aparece, avisa.
    if len(curva) > 5:
        var_diaria = curva.pct_change().dropna()
        peor = var_diaria.abs().max()
        m["peor_dia"] = float(peor) if pd.notna(peor) else 0.0
        if peor > 0.40:
            fecha_peor = var_diaria.abs().idxmax()
            print(f"    !! salto sospechoso: {var_diaria[fecha_peor]*100:+.0f}% "
                  f"el {fecha_peor.date()} -- posible dato erroneo, no ventaja real")
    else:
        m["peor_dia"] = 0.0
    return m


def rentabilidad_indice(bench, ini, fin):
    b = bench["Close"]
    b = b.loc[(b.index >= pd.Timestamp(ini)) & (b.index <= pd.Timestamp(fin))]
    if len(b) < 30:
        return 0.0, 0.0
    anyos = (b.index[-1] - b.index[0]).days / 365.25
    cagr = (b.iloc[-1] / b.iloc[0]) ** (1 / anyos) - 1
    dd = float((b / b.cummax() - 1).min())
    return float(cagr), dd


def puntuar(m):
    if m is None or m["ops"] < 20:
        return -99.0
    if m["dd"] < -0.35:
        return -99.0
    # Un salto diario >40% casi siempre es un dato erroneo, no ventaja real.
    # Se descarta la configuracion en vez de dejar que un CAGR inflado por
    # un artefacto de datos gane el ranking.
    if m.get("peor_dia", 0) > 0.40:
        return -99.0
    # Rentabilidad penalizada por caida: premia la robustez, no el pico
    return m["cagr"] * 100 + m["dd"] * 60


def main():
    global MASCARA_ACTIVA
    ap = argparse.ArgumentParser()
    ap.add_argument("--universo", choices=["historico", "actual"], default="historico")
    universo = ap.parse_args().universo

    info_universo = {"modo": universo}
    if universo == "historico":
        from universo_historico import (cargar_datos_historicos, mascara_pertenencia,
                                        mascara_actual, cobertura)
        datos, bench, comp, sp500_hoy = cargar_datos_historicos()
        cierres, volumenes = construir_paneles(datos)
        MASCARA_ACTIVA = mascara_pertenencia(comp, cierres.index, cierres.columns)
        mascara_sesgada = mascara_actual(cierres.index, cierres.columns, sp500_hoy)

        print("\n" + "=" * 76)
        print(" COBERTURA DEL UNIVERSO HISTORICO")
        print("=" * 76)
        print(" Que parte de los miembros reales del indice tiene precio en Yahoo.")
        print(" Lo que falta son empresas deslistadas: siguen siendo sesgo residual.\n")
        info_universo["composicion_hasta"] = str(comp["date"].max().date())
        for etq, ini, fin in (("disenyo", "2015-01-01", FIN_DISENYO),
                              ("validacion", INI_VALIDACION, "2026-12-31")):
            cob = cobertura(MASCARA_ACTIVA, cierres, ini, fin)
            info_universo[f"cobertura_{etq}"] = {
                "media": round(cob["media"], 4), "minima": round(cob["minima"], 4),
                "invisibles": len(cob["invisibles"])}
            print(f" {etq:<11} media {cob['media']*100:5.1f}%   minima "
                  f"{cob['minima']*100:5.1f}%   {len(cob['invisibles'])} miembros sin precio")
            if cob["invisibles"]:
                print(f"   ej.: {', '.join(cob['invisibles'][:12])}")
        print(f"\n Composicion conocida hasta {info_universo['composicion_hasta']}; "
              f"despues se asume sin cambios.")
    else:
        datos, bench = cargar_datos()
        cierres, volumenes = construir_paneles(datos)
        mascara_sesgada = None

    print(f"\nUniverso: {universo}")
    print(f"Panel construido: {cierres.shape[1]} valores, {cierres.shape[0]} sesiones")

    combos = rejilla()
    print(f"Combinaciones: {len(combos)}\n")

    spy_dis = rentabilidad_indice(bench, "2015-01-01", FIN_DISENYO)
    spy_val = rentabilidad_indice(bench, INI_VALIDACION, "2026-12-31")
    print(f"Referencia SPY  disenyo: {spy_dis[0]*100:5.1f}% anual  "
          f"(caida {spy_dis[1]*100:.1f}%)")
    print(f"Referencia SPY  validac: {spy_val[0]*100:5.1f}% anual  "
          f"(caida {spy_val[1]*100:.1f}%)\n")

    print("=" * 76)
    print(" FASE 1 - DISENYO (2015-2021)")
    print("=" * 76)
    print(f"{'configuracion':<30}{'ops':>6}{'op/anyo':>9}{'CAGR':>9}{'DD':>8}{'Sharpe':>8}{'peorDia':>9}")
    print("-" * 76)

    resultados = []
    for i, (nombre, cfg) in enumerate(combos, 1):
        m = evaluar(cfg, cierres, volumenes, bench, "2015-01-01", FIN_DISENYO)
        if m:
            resultados.append((puntuar(m), nombre, cfg, m))
            alerta = " !!" if m.get("peor_dia", 0) > 0.40 else ""
            print(f"{nombre:<30}{m['ops']:>6}{m['rot']:>9.0f}"
                  f"{m['cagr']*100:>8.1f}%{m['dd']*100:>7.1f}%{m['sharpe']:>8.2f}"
                  f"{m.get('peor_dia',0)*100:>8.0f}%{alerta}")
        sys.stdout.flush()

    resultados.sort(key=lambda x: x[0], reverse=True)
    finalistas = [r for r in resultados if r[0] > -99][:5]
    if not finalistas:
        print("\nNinguna configuracion alcanza los minimos.")
        return

    print("\n" + "=" * 76)
    print(" FASE 2 - VALIDACION (2022-2026, datos nunca vistos)")
    print("=" * 76)
    print(f"{'configuracion':<30}{'ops':>6}{'op/anyo':>9}{'CAGR':>9}{'DD':>8}{'Sharpe':>8}{'peorDia':>9}")
    print("-" * 76)

    veredictos = []
    for _, nombre, cfg, m_dis in finalistas:
        m_val = evaluar(cfg, cierres, volumenes, bench, INI_VALIDACION, "2026-12-31")
        if m_val:
            alerta = " !!" if m_val.get("peor_dia", 0) > 0.40 else ""
            print(f"{nombre:<30}{m_val['ops']:>6}{m_val['rot']:>9.0f}"
                  f"{m_val['cagr']*100:>8.1f}%{m_val['dd']*100:>7.1f}%{m_val['sharpe']:>8.2f}"
                  f"{m_val.get('peor_dia',0)*100:>8.0f}%{alerta}")
            veredictos.append({"nombre": nombre,
                               "disenyo": {k: round(float(v), 4) for k, v in m_dis.items()},
                               "validacion": {k: round(float(v), 4) for k, v in m_val.items()},
                               "config": cfg})

    print("\n" + "=" * 76)
    print(" VEREDICTO")
    print("=" * 76)
    print(f" El listón es el SPY: {spy_val[0]*100:.1f}% anual con caida "
          f"{spy_val[1]*100:.1f}% en validacion.\n")

    baten = [v for v in veredictos
             if v["validacion"]["cagr"] > spy_val[0]
             and v["validacion"]["dd"] > spy_val[1]]

    consistentes = [v for v in veredictos
                    if v["validacion"]["cagr"] > 0
                    and abs(v["validacion"]["cagr"] - v["disenyo"]["cagr"]) < 0.10]

    if baten:
        mejor = max(baten, key=lambda v: v["validacion"]["sharpe"])
        print(f" {len(baten)} configuracion(es) baten al indice con menos caida.")
        print(f" Mejor: {mejor['nombre']}")
        print(f"   Disenyo    -> CAGR {mejor['disenyo']['cagr']*100:5.1f}%  "
              f"DD {mejor['disenyo']['dd']*100:6.1f}%  "
              f"Sharpe {mejor['disenyo']['sharpe']:.2f}  "
              f"{mejor['disenyo']['rot']:.0f} op/anyo")
        print(f"   Validacion -> CAGR {mejor['validacion']['cagr']*100:5.1f}%  "
              f"DD {mejor['validacion']['dd']*100:6.1f}%  "
              f"Sharpe {mejor['validacion']['sharpe']:.2f}  "
              f"{mejor['validacion']['rot']:.0f} op/anyo")
    elif consistentes:
        print(" Ninguna bate al indice, pero hay configuraciones consistentes")
        print(" entre ambos tramos. La estrategia funciona; simplemente no")
        print(" aporta sobre comprar el indice y esperar.")
    else:
        print(" Ninguna configuracion bate al indice ni se comporta de forma")
        print(" consistente entre ambos tramos.")
        print("\n Conclusion honesta: con este universo, este capital y estos")
        print(" costes, la opcion racional es un indice con aportaciones")
        print(" periodicas. Vale la pena haberlo comprobado con datos propios.")

    # ---------------- FASE 3: efecto del take profit ----------------
    # Se aplica sobre la configuracion ya ganadora, en lugar de multiplicar
    # la rejilla. Probar menos combinaciones reduce el riesgo de que el
    # resultado sea casualidad.
    print("\n" + "=" * 76)
    print(" FASE 3 - EFECTO DEL TAKE PROFIT Y DEL STOP CATASTROFICO")
    print("=" * 76)

    _, nombre_base, cfg_base, _ = finalistas[0]
    print(f" Configuracion de partida: {nombre_base}\n")
    print(f"{'variante':<26}{'ops':>6}{'op/anyo':>9}{'CAGR':>9}{'DD':>8}{'Sharpe':>8}{'dias':>7}{'peorDia':>9}")
    print("-" * 76)

    variantes = [
        ("sin take profit",   {"take_profit": None,  "stop_catastrofe": None}),
        ("TP +15%",           {"take_profit": 0.15,  "stop_catastrofe": None}),
        ("TP +25%",           {"take_profit": 0.25,  "stop_catastrofe": None}),
        ("TP +40%",           {"take_profit": 0.40,  "stop_catastrofe": None}),
        ("stop -25%",         {"take_profit": None,  "stop_catastrofe": -0.25}),
        ("stop -35%",         {"take_profit": None,  "stop_catastrofe": -0.35}),
        ("TP +40% y stop -25%", {"take_profit": 0.40, "stop_catastrofe": -0.25}),
    ]

    tabla_tp = []
    for etq, cambios in variantes:
        cfg = dict(cfg_base)
        cfg.update(cambios)
        # Se mide en AMBOS tramos: si el take profit ayudase solo en uno,
        # seria otra senyal de sobreajuste.
        m_d = evaluar(cfg, cierres, volumenes, bench, "2015-01-01", FIN_DISENYO)
        m_v = evaluar(cfg, cierres, volumenes, bench, INI_VALIDACION, "2026-12-31")
        if m_d and m_v:
            alerta = " !!" if m_v.get("peor_dia", 0) > 0.40 else ""
            print(f"{etq:<26}{m_v['ops']:>6}{m_v['rot']:>9.0f}"
                  f"{m_v['cagr']*100:>8.1f}%{m_v['dd']*100:>7.1f}%"
                  f"{m_v['sharpe']:>8.2f}{m_v['dias']:>7.0f}"
                  f"{m_v.get('peor_dia',0)*100:>8.0f}%{alerta}")
            tabla_tp.append({"variante": etq,
                             "disenyo": {k: round(float(v), 4) for k, v in m_d.items()},
                             "validacion": {k: round(float(v), 4) for k, v in m_v.items()}})
        sys.stdout.flush()

    if tabla_tp:
        base = next((t for t in tabla_tp if t["variante"] == "sin take profit"), None)
        mejor_tp = max(tabla_tp, key=lambda t: t["validacion"]["sharpe"])
        print()
        if base and mejor_tp["variante"] == "sin take profit":
            print(" El take profit NO mejora nada: la mejor variante es no usarlo.")
            print(" Coincide con la teoria: cortar ganadoras destruye el momentum.")
        elif base:
            dif = mejor_tp["validacion"]["sharpe"] - base["validacion"]["sharpe"]
            print(f" La mejor variante es '{mejor_tp['variante']}' "
                  f"(Sharpe {dif:+.2f} frente a no usarlo).")
            print(" Comprueba que tambien gane en el tramo de disenyo antes de fiarte.")

    # ---------------- FASE 4: tamanyo del sesgo de supervivencia ----------------
    # Mismas finalistas, misma configuracion, pero con la lista de HOY aplicada
    # a toda la historia (lo que haciamos antes). La diferencia es cuanto
    # mentia el backtest antiguo.
    sesgo = []
    if mascara_sesgada is not None:
        print("\n" + "=" * 76)
        print(" FASE 4 - CUANTO INFLABA EL SESGO DE SUPERVIVENCIA")
        print("=" * 76)
        print(" CAGR con la lista de hoy (sesgada) frente a la composicion real.\n")
        print(f"{'configuracion':<30}{'tramo':>11}{'sesgado':>10}{'real':>9}{'infla':>9}")
        print("-" * 76)
        for _, nombre, cfg, _ in finalistas:
            for etq, ini, fin in (("disenyo", "2015-01-01", FIN_DISENYO),
                                  ("validacion", INI_VALIDACION, "2026-12-31")):
                m_real = evaluar(cfg, cierres, volumenes, bench, ini, fin)
                m_ses = evaluar(cfg, cierres, volumenes, bench, ini, fin,
                                miembros=mascara_sesgada)
                if m_real and m_ses:
                    dif = m_ses["cagr"] - m_real["cagr"]
                    print(f"{nombre:<30}{etq:>11}{m_ses['cagr']*100:>9.1f}%"
                          f"{m_real['cagr']*100:>8.1f}%{dif*100:>+8.1f}pt")
                    sesgo.append({"nombre": nombre, "tramo": etq,
                                  "cagr_sesgado": round(m_ses["cagr"], 4),
                                  "cagr_real": round(m_real["cagr"], 4),
                                  "dd_sesgado": round(m_ses["dd"], 4),
                                  "dd_real": round(m_real["dd"], 4)})
            sys.stdout.flush()
        if sesgo:
            media = sum(x["cagr_sesgado"] - x["cagr_real"] for x in sesgo) / len(sesgo)
            print(f"\n Diferencia media: {media*100:+.1f} puntos de CAGR al anyo.")
            if media > 0.005:
                print(" Los laboratorios anteriores sobreestimaban la estrategia en")
                print(" esa cantidad. Las cifras buenas son las de este laboratorio.")
            elif media < -0.005:
                print(" Aqui la lista de hoy no favorecia a la estrategia: el sesgo")
                print(" no explica sus resultados. Sigue mirando la cobertura.")
            else:
                print(" El sesgo apenas cambia el resultado de esta estrategia.")

    nombre_json = "lab_momentum_historico.json" if universo == "historico" else "lab_momentum.json"
    ruta = os.path.join(os.path.dirname(__file__), "..", "public", "data", nombre_json)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump({"universo": info_universo,
                   "spy_disenyo": spy_dis, "spy_validacion": spy_val,
                   "resultados": veredictos, "take_profit": tabla_tp,
                   "sesgo": sesgo},
                  f, indent=2, ensure_ascii=False)
    print(f"\n Detalle en public/data/{nombre_json}")


if __name__ == "__main__":
    main()
