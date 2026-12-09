"""PEAD condicionado a volumen (RVOL) como sustituto de 'resultados'
(especificacion de Borja, 2026-12-09), 100 % con SEC EDGAR + precio/volumen.

Para cada anuncio de resultados:
  - Ancla: fecha y hora del 8-K con Item 2.02 (EDGAR submissions). Si la
    empresa no tiene CIK actual (deslistadas), se usa la fecha del 10-Q y
    se busca la reaccion entre 5 sesiones antes y 1 despues.
  - t_react: sesion de mayor volumen relativo en la ventana. RVOL = volumen /
    mediana de 20 sesiones que terminan 3 sesiones antes (guarda).
  - EAR_2d: rentabilidad de [t_react, t_react+1] menos la del SPY. Se conoce
    al cierre de t_react+1.
  - SUE: BPA del trimestre menos el del mismo trimestre del ano anterior,
    dividido por la desviacion de los ultimos 8 cambios. Se conoce cuando se
    presenta el 10-Q (fecha 'filed' de XBRL). Si a fin de mes aun no esta,
    la nota usa solo EAR (nunca informacion futura). Los cuartos trimestres
    no tienen BPA trimestral en XBRL: ahi la nota es solo EAR.

Tres variantes: sin filtro de volumen (control), estricta (solo RVOL > 3,
escalada conservando el 0 neutro) y con puerta suave y decaimiento. Se
elige UNA en 2016-2022 por Calmar y solo esa se destapa en 2023-2026 frente
a la v4.3 con la regla de adopcion (Calmar >= 98 % y caida no peor en mas
de 1 punto: un empate se adopta por reproducibilidad).
"""
import json
import os
import time

import numpy as np
import pandas as pd

import lab_cartera as C
import lab_multifuente as L
from universo_historico import normalizar

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "..", "public", "data", "lab_pead_rvol.json")
CACHE_8K = os.path.join(DIR, "cache_8k_202.pkl")
CARCASA = dict(n=10, reparto="inv_vol", tope=0.3, retener=2, banda=0.02)


def cargar_8k(tickers):
    """{ticker: DataFrame(fecha, hora_aceptacion)} de los 8-K con Item 2.02."""
    cache = pd.read_pickle(CACHE_8K) if os.path.exists(CACHE_8K) else {}
    faltan = [t for t in tickers if t not in cache]
    if faltan:
        r = L.get("https://www.sec.gov/files/company_tickers.json")
        cik = {normalizar(v["ticker"]): int(v["cik_str"]) for v in r.json().values()} if r is not None else {}
        print(f"  8-K: {len(faltan)} empresas por descargar ({sum(t in cik for t in faltan)} con CIK)")
        for i, t in enumerate(faltan):
            cache[t] = None
            if t not in cik:
                continue
            filas = []
            rr = L.get(f"https://data.sec.gov/submissions/CIK{cik[t]:010d}.json")
            if rr is None:
                continue
            try:
                j = rr.json()
                bloques = [j["filings"]["recent"]]
                for f in j["filings"].get("files", []):
                    if f.get("filingTo", "9999") >= "2013-01-01":
                        r2 = L.get(f"https://data.sec.gov/submissions/{f['name']}")
                        if r2 is not None:
                            bloques.append(r2.json())
                        time.sleep(0.12)
                for b in bloques:
                    for form, fd, acc, items in zip(b["form"], b["filingDate"], b["acceptanceDateTime"],
                                                    b.get("items", [""] * len(b["form"]))):
                        if form in ("8-K", "8-K/A") and "2.02" in str(items) and fd >= "2013-01-01":
                            filas.append((fd, acc, form))
            except Exception as e:
                print(f"  8-K {t}: {type(e).__name__}")
            if filas:
                df = pd.DataFrame(filas, columns=["fecha", "aceptado", "form"])
                df["fecha"] = pd.to_datetime(df["fecha"])
                # el original manda; un 8-K/A o un segundo 8-K a menos de 12 dias es el mismo anuncio
                df = df.sort_values(["fecha", "form"]).reset_index(drop=True)
                quedan, ultimo = [], None
                for i, f in enumerate(df["fecha"]):
                    if ultimo is None or (f - ultimo).days > 12:
                        quedan.append(i)
                        ultimo = f
                cache[t] = df.loc[quedan].reset_index(drop=True)
            time.sleep(0.12)
            if (i + 1) % 100 == 0:
                print(f"  8-K: {i + 1}/{len(faltan)}")
                pd.to_pickle(cache, CACHE_8K)
        pd.to_pickle(cache, CACHE_8K)
    return cache


def sue_por_trimestre(eps):
    """DataFrame(end, filed, sue) con el primer dato presentado de cada trimestre."""
    v = eps.sort_values("filed").drop_duplicates("end", keep="first").sort_values("end")
    ends, vals, fil = list(v["end"]), list(v["val"]), list(v["filed"])
    difs, out = {}, []
    for i, e in enumerate(ends):
        prev = [j for j in range(i) if abs((ends[j] - (e - pd.Timedelta(days=365))).days) <= 20]
        if prev:
            difs[i] = vals[i] - vals[prev[-1]]
    claves = sorted(difs)
    for k, i in enumerate(claves):
        hist = [difs[j] for j in claves[max(0, k - 8):k]]
        if len(hist) >= 4:
            sd = np.std(hist, ddof=1)
            if sd > 0:
                out.append((ends[i], fil[i], float(np.clip(difs[i] / sd, -5, 5))))
    return pd.DataFrame(out, columns=["end", "filed", "sue"])


def hora_ny(acc, en_utc):
    h = pd.Timestamp(acc)
    if h.tzinfo is None:
        return h
    return h.tz_convert("America/New_York").tz_localize(None) if en_utc else h.tz_localize(None)


def zona_edgar(ochok):
    """EDGAR marca acceptanceDateTime con 'Z' pero historicamente lo da en hora
    de Nueva York. Se decide mirando los datos: los anuncios se concentran
    en 16:00-16:30 y 6:00-8:00 en Nueva York (20-21 y 10-12 si fuera UTC)."""
    horas = pd.Series([pd.Timestamp(a).hour for d in ochok.values() if d is not None
                       for a in d["aceptado"] if a]).value_counts()
    ny = horas.reindex([6, 7, 8, 16]).fillna(0).sum()
    utc = horas.reindex([10, 11, 12, 20, 21]).fillna(0).sum()
    return bool(utc > ny), horas.sort_index().to_dict()


def eventos(tickers, cierres, vol, sec, ochok):
    en_utc, horas = zona_edgar(ochok)
    print(f"  Hora EDGAR tratada como {'UTC' if en_utc else 'Nueva York'}; reparto por hora: {horas}")
    franjas = {"antes_apertura": 0, "en_sesion": 0, "tras_cierre": 0}
    dias = cierres.index
    ret = cierres.pct_change()
    base = vol.shift(3).rolling(20, min_periods=15).median()
    rvol = vol / base.replace(0, np.nan)
    filas = []
    sin8k = 0
    for t in tickers:
        if t not in cierres.columns or t not in vol.columns:
            continue
        d = sec.get(t) or {}
        eps = d.get("eps")
        sues = sue_por_trimestre(eps) if eps is not None and len(eps) else pd.DataFrame(columns=["end", "filed", "sue"])
        ok = ochok.get(t)
        if ok is not None and len(ok):
            anclas = []
            for f, acc in zip(ok["fecha"], ok["aceptado"]):
                hora = hora_ny(acc, en_utc) if acc else f
                minutos = hora.hour * 60 + hora.minute
                franja = "antes_apertura" if minutos < 570 else ("en_sesion" if minutos < 960 else "tras_cierre")
                franjas[franja] += 1
                pos = dias.searchsorted(hora.normalize())
                # tras el cierre (o en fin de semana) la primera sesion que puede reaccionar es la siguiente
                if franja == "tras_cierre" and pos < len(dias) and dias[pos] == hora.normalize():
                    pos += 1
                anclas.append((f, pos, pos, pos + 1))
        else:
            sin8k += 1
            anclas = [(f, dias.searchsorted(f), dias.searchsorted(f) - 5, dias.searchsorted(f) + 1)
                      for f in sues["filed"]]
        for f, pos, a, b in anclas:
            a, b = max(a, 25), min(b, len(dias) - 2)
            if a > b:
                continue
            w = rvol[t].iloc[a:b + 1].dropna()
            if w.empty:
                continue
            tr = w.idxmax()
            k = dias.get_loc(tr)
            r2 = (1 + ret[t].iloc[k]) * (1 + ret[t].iloc[k + 1]) - 1
            s2 = (1 + ret["SPY"].iloc[k]) * (1 + ret["SPY"].iloc[k + 1]) - 1 if "SPY" in ret else 0.0
            if pd.isna(r2):
                continue
            # SUE del trimestre que se anuncia: el ultimo cerrado antes del anuncio
            cand = sues[(sues["end"] < f) & (sues["end"] > f - pd.Timedelta(days=120))]
            sue, f_sue = (float(cand["sue"].iloc[-1]), cand["filed"].iloc[-1]) if len(cand) else (np.nan, pd.NaT)
            filas.append({"ticker": t, "t_react": tr, "disp_ear": dias[k + 1], "ear": float(r2 - s2),
                          "rvol": float(w.max()), "sue": sue, "disp_sue": f_sue})
    ev = pd.DataFrame(filas)
    tot = max(sum(franjas.values()), 1)
    eventos.franjas = {k: round(100 * v / tot, 1) for k, v in franjas.items()}
    eventos.cobertura = round(100 * (1 - sin8k / max(len(tickers), 1)), 1)
    print(f"  Cobertura 8-K: {eventos.cobertura}% de empresas | franjas: {eventos.franjas}")
    print(f"  Eventos: {len(ev)} ({sin8k} empresas sin 8-K, ancladas al 10-Q); RVOL>3 en "
          f"{100 * float((ev['rvol'] > 3).mean()):.0f}% de los anuncios")
    return ev


def panel(ev, notas, variante, max_dias=95, vida_media=45.0):
    out = {}
    for d, n in notas.items():
        uni = n.index
        sub = ev[(ev["disp_ear"] <= d) & (ev["disp_ear"] >= d - pd.Timedelta(days=max_dias)) & ev["ticker"].isin(uni)]
        s = pd.Series(0.0, index=uni)
        if len(sub):
            u = sub.sort_values("disp_ear").drop_duplicates("ticker", keep="last").set_index("ticker")
            sue = u["sue"].where(u["disp_sue"] <= d)     # solo si el 10-Q ya estaba presentado
            r_ear = u["ear"].rank(pct=True) * 2 - 1
            r_sue = sue.rank(pct=True) * 2 - 1
            nucleo = pd.concat([r_sue, r_ear], axis=1).mean(axis=1)
            edad = (d - u["disp_ear"]).dt.days.clip(lower=0)
            caida = np.power(0.5, edad / vida_media)
            if variante == "sin_rvol":
                bruto = nucleo
            elif variante == "estricta_rvol3":
                bruto = (nucleo * caida).where(u["rvol"] > 3.0, 0.0)
            else:
                bruto = nucleo * np.clip((u["rvol"] - 1.0) / 2.0, 0.25, 1.5) * caida
            s.update(bruto)
        if variante == "estricta_rvol3":
            m = s.abs().max()
            out[d] = (s / m).clip(-1, 1) if m > 1e-8 else s
        else:
            out[d] = s.rank(pct=True) * 2 - 1
    return out


def ic(fechas, sc, cierres_ff, h, solo_activas=False):
    v = []
    for i, d in enumerate(fechas):
        if d not in sc or i + h >= len(fechas):
            continue
        s = sc[d]
        if solo_activas:
            s = s[s.abs() > 1e-6]
        if len(s) < 10:
            continue
        r = cierres_ff.loc[fechas[i + h], s.index] / cierres_ff.loc[d, s.index] - 1
        v.append(L.spearman(s, r))
    v = [x for x in v if pd.notna(x)]
    return round(float(np.mean(v)), 4) if v else None


def main():
    ctx = C.preparar()
    notas, todas, cierres_ff = ctx["notas"], ctx["todas"], ctx["cierres_ff"]
    tramos = {k: [d for d in todas if pd.Timestamp(a) <= d <= pd.Timestamp(b)] for k, (a, b) in L.TRAMOS.items()}
    tickers = sorted({t for n in notas.values() for t in n.index})
    sec = pd.read_pickle(L.CACHE_SEC)
    ochok = cargar_8k(tickers)
    cierres = ctx["cierres"].copy()
    cierres["SPY"] = ctx["bench"].reindex(cierres.index)
    vol = L.VOLUMENES.reindex(cierres.index)
    ev = eventos(tickers, cierres, vol, sec, ochok)

    def combo(fuente3):
        return {d: pd.concat([n[["tendencia", "calidad", "valoracion"]], fuente3[d].rename("r")], axis=1)
                .reindex(n.index).fillna(0.0).mean(axis=1) for d, n in notas.items() if d in fuente3}

    def correr(sc, tr):
        r = C.simular(tramos[tr], cierres_ff, ctx["rets"], sc, CARCASA["n"], CARCASA["reparto"], CARCASA["tope"],
                      None, ctx["sectores"], retener=CARCASA["retener"], banda=CARCASA["banda"])
        m = L.metricas(r[0])
        m["calmar"] = round(m["cagr"] / abs(m["dd"]), 3) if m["dd"] else None
        m["rotacion"] = round(100 * r[1], 1)
        return m

    actual = {d: n["resultados"] for d, n in notas.items()}
    fuentes = {"v43_actual": actual}
    for v in ("sin_rvol", "estricta_rvol3", "puerta_decaimiento"):
        fuentes[v] = panel(ev, notas, v)
    combos = {k: (ctx["scores"]["iguales"] if k == "v43_actual" else combo(f)) for k, f in fuentes.items()}

    print("\n=== FASE 1: SOLO DISENO 2016-2022 ===")
    dis = {}
    fd = tramos["disenyo"]
    for k, f in fuentes.items():
        activas = [int((f[d].abs() > 1e-6).sum()) for d in fd if d in f]
        m = correr(combos[k], "disenyo")
        m.update({"activas_mes": round(float(np.mean(activas)), 1),
                  "ic_1m": ic(fd, f, cierres_ff, 1, k == "estricta_rvol3"),
                  "ic_3m": ic(fd, f, cierres_ff, 3, k == "estricta_rvol3")})
        dis[k] = m
        print(f"  {k:<20} {m['cagr']}%/{m['dd']}% Calmar {m['calmar']} Sharpe {m['sharpe']} rot {m['rotacion']}% | "
              f"IC 1m {m['ic_1m']} 3m {m['ic_3m']} | activas/mes {m['activas_mes']}")
    ganadora = max((k for k in dis if k != "v43_actual"), key=lambda k: dis[k]["calmar"] or -9)
    print(f"  Ganadora en diseno: {ganadora}")

    print("\n=== FASE 2: SE DESTAPA 2023-2026 (una sola vez) ===")
    val = {k: correr(combos[k], "validacion") for k in ("v43_actual", ganadora)}
    for k, m in val.items():
        print(f"  {k:<20} {m['cagr']}%/{m['dd']}% Calmar {m['calmar']} Sharpe {m['sharpe']}")
    a, g = val["v43_actual"], val[ganadora]
    adoptar = (g["calmar"] >= a["calmar"] * 0.98) and (g["dd"] >= a["dd"] - 1.0)
    info = {k: {tr: correr(combos[k], tr) for tr in ("24m", "largo")} for k in ("v43_actual", ganadora)}
    veredicto = (f"ADOPTAR {ganadora}: rinde igual o mejor y solo depende de SEC + precio/volumen."
                 if adoptar else f"RECHAZAR {ganadora}: se mantiene la v4.3.")
    print(f"  {veredicto}")
    salida = {"generado": pd.Timestamp.now(tz="UTC").isoformat(), "ensayos_anadidos": 4,
              "eventos": int(len(ev)), "pct_rvol3": round(100 * float((ev["rvol"] > 3).mean()), 1),
              "pct_con_sue": round(100 * float(ev["sue"].notna().mean()), 1),
              "cobertura_8k_%": eventos.cobertura, "franjas_%": eventos.franjas,
              "diseno": dis, "ganadora": ganadora, "validacion": val, "informativo_24m_largo": info,
              "adoptar": bool(adoptar), "veredicto": veredicto}
    with open(SALIDA, "w") as f:
        json.dump(salida, f, indent=1, default=str)
    print(f"Guardado {SALIDA}")


if __name__ == "__main__":
    main()
