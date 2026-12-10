"""Control semanal: lotes sellados, cartera fantasma y Alpaca paper (Borja, 2026-12-09).

Comprueba:
  1. Integridad: la huella SHA-256 de cada lote de registro_senales.json.
  2. Que la cartera fantasma (multifuente.json) y la cuenta paper de Alpaca
     tengan los mismos valores y pesos parecidos. La diferencia de pesos se
     mide como la mitad de la suma de |peso fantasma - peso Alpaca|.
     La matriz Go/No-Go pide menos de un 0,5 % para pasar a dinero real.
  3. Que los valores en cartera esten dentro de la zona de retencion
     (puestos 1 a 2n) del ultimo lote sellado.
Escribe public/data/control_semanal.json (un apunte por semana; la semana en
curso se actualiza cada dia). No toca el modelo ni manda ordenes.
"""
import json
import os
from datetime import datetime, timezone

DIR = os.path.dirname(os.path.abspath(__file__))
DATOS = os.path.join(DIR, "..", "public", "data")
SALIDA = os.path.join(DATOS, "control_semanal.json")
UMBRAL = 0.5


def _huella(lote):
    import senales_multifuente as S
    return S._huella(lote)


def main():
    reg = json.load(open(os.path.join(DATOS, "registro_senales.json")))
    mf = json.load(open(os.path.join(DATOS, "multifuente.json")))
    al = json.load(open(os.path.join(DATOS, "alpaca_paper.json"))) if os.path.exists(os.path.join(DATOS, "alpaca_paper.json")) else {}
    lotes = reg.get("lotes", [])
    rotos = [l["id"] for l in lotes if _huella(l) != l.get("sha256")]
    px = mf.get("precios_posiciones") or {f["ticker"]: f["precios"][-1][1] for f in mf.get("ranking", []) if f.get("precios")}
    for p_ in al.get("posiciones", []):   # respaldo: precio de Alpaca si falta el de Yahoo
        if p_["ticker"] not in px and p_.get("acciones"):
            px[p_["ticker"]] = p_["valor_usd"] / p_["acciones"]
    vf = {t: a * px[t] for t, a in mf.get("posiciones", {}).items() if t in px}
    va = {p["ticker"]: p["valor_usd"] for p in al.get("posiciones", []) if p["ticker"] in set(al.get("gestionados", []))}
    sf, sa = sum(vf.values()) or 1, sum(va.values()) or 1
    todos = sorted(set(vf) | set(va))
    pesos = {t: {"fantasma_%": round(100 * vf.get(t, 0) / sf, 2), "alpaca_%": round(100 * va.get(t, 0) / sa, 2)} for t in todos}
    dif = round(sum(abs(p["fantasma_%"] - p["alpaca_%"]) for p in pesos.values()) / 2, 2)
    solo_f = sorted(set(vf) - set(va))
    solo_a = sorted(set(va) - set(vf))
    fuera = []
    if lotes:
        ultimo = lotes[-1]
        n = int(mf.get("config", {}).get("n", 10)) * int(mf.get("config", {}).get("retener", 2))
        puestos = {s["ticker"]: s["puesto"] for s in ultimo["senales"]}
        fuera = [t for t in vf if puestos.get(t, 999) > n]
    problemas = []
    if rotos:
        problemas.append(f"Lotes con la huella rota: {', '.join(rotos)}")
    if solo_f or solo_a:
        problemas.append(f"Valores distintos: solo en fantasma {solo_f}, solo en Alpaca {solo_a}")
    if dif > UMBRAL:
        problemas.append(f"Diferencia de pesos fantasma/Alpaca {dif} % (límite {UMBRAL} %)")
    avisos = [f"En cartera pero fuera de los {n} primeros del último lote: {fuera} (se venderán en el próximo rebalanceo)"] if fuera else []
    hoy = datetime.now(timezone.utc)
    semana = f"{hoy.isocalendar()[0]}-S{hoy.isocalendar()[1]:02d}"
    previo = json.load(open(SALIDA)) if os.path.exists(SALIDA) else {"historico": []}
    fila = {"semana": semana, "fecha": hoy.date().isoformat(), "lotes": len(lotes), "lotes_rotos": len(rotos),
            "lotes_rotos_ids": rotos, "diferencia_pesos_%": dif, "umbral_%": UMBRAL,
            "ok": not problemas, "problemas": problemas, "avisos": avisos}
    hist = [s for s in previo.get("historico", previo.get("semanas", [])) if s["semana"] != semana] + [fila]
    previo.pop("semanas", None)
    lista = [{"ticker": t, **v} for t, v in pesos.items()]
    previo.update({"actualizado": hoy.isoformat(), "ultimo": {**fila, "pesos": lista},
                   "historico": hist, "umbral_%": UMBRAL})
    with open(SALIDA, "w") as f:
        json.dump(previo, f, indent=1, ensure_ascii=False)
    print(f"Control: {'OK' if fila['ok'] else 'AVISOS'} | lotes {len(lotes)} | diferencia de pesos {dif} %")
    for p in problemas:
        print(f"  - {p}")


def plan_junio():
    """Estado de cada criterio del plan de paso a dinero real (7-jun-2027)."""
    import pandas as pd
    ruta = os.path.join(DATOS, "plan_junio_2027.json")
    plan = json.load(open(ruta))
    mf = json.load(open(os.path.join(DATOS, "multifuente.json")))
    reg = json.load(open(os.path.join(DATOS, "registro_senales.json")))
    ctrl = json.load(open(SALIDA)) if os.path.exists(SALIDA) else {}
    salud = json.load(open(os.path.join(DATOS, "salud_pipeline.json"))) if os.path.exists(os.path.join(DATOS, "salud_pipeline.json")) else {}
    h = pd.DataFrame(mf.get("historico", []))
    est = {}
    meses = sorted({o["fecha"][:7] for o in mf.get("operaciones", []) if o["fecha"] >= "2027-01-01"})
    est["rebalanceos"] = {"valor": len(meses), "objetivo": 6, "ok": len(meses) >= 6,
                          "texto": f"{len(meses)} de 6 rebalanceos en vivo ({', '.join(meses) or 'ninguno todavía'})"}
    cfg = mf.get("config", {})
    intacta = (cfg.get("notas"), cfg.get("n"), cfg.get("reparto"), cfg.get("tope"), cfg.get("retener"), cfg.get("banda")) == \
              ("iguales", 10, "inv_vol", 0.3, 2, 0.02)
    est["congelacion"] = {"ok": intacta, "texto": "Pesos y reglas sin tocar" if intacta else f"La configuración cambió: {cfg}"}
    rotos = (reg.get("resumen_lotes") or {}).get("integridad_rota", 0)
    est["integridad"] = {"ok": rotos == 0 and salud.get("ok", True),
                         "texto": f"Lotes sellados: {len((reg.get('lotes') or []))}, {rotos} con la huella rota; "
                                  f"último cortafuegos: {'OK' if salud.get('ok', True) else 'BLOQUEADO'}"}
    dif = (ctrl.get("ultimo") or {}).get("diferencia_pesos_%")
    est["fidelidad"] = {"valor": dif, "ok": None if dif is None else dif <= 0.5,
                        "texto": "Pendiente del primer control semanal" if dif is None else
                                 f"Diferencia de pesos fantasma/Alpaca: {str(dif).replace('.', ',')} % (límite 0,5 %)"}
    if len(h):
        m = 100 * (h["equity"].iloc[-1] / h["equity"].iloc[0] - 1)
        sp = 100 * (h["spy"].iloc[-1] / h["spy"].iloc[0] - 1)
        dd = 100 * float((h["equity"] / h["equity"].cummax() - 1).min())
        dds = 100 * float((h["spy"] / h["spy"].cummax() - 1).min())
        pocos = len(h) < 20
        c = lambda x: f"{x:+.1f}".replace(".", ",")
        nota = " (provisional: menos de 20 sesiones)" if pocos else ""
        est["rentabilidad"] = {"ok": None if pocos else bool(m > sp), "sesiones": len(h),
                               "texto": f"Modelo {c(m)} % frente a SPY {c(sp)} % desde {h['fecha'].iloc[0]}{nota}"}
        est["caida"] = {"ok": None if pocos else bool(dd > dds),
                        "texto": f"Caída máxima: modelo {c(dd)} %, SPY {c(dds)} %{nota}"}
    rl = reg.get("resumen_lotes") or {}
    a20 = (rl.get("alfa_top10") or {}).get("20")
    sp20 = (rl.get("spread_top_menos_bottom") or {}).get("20")
    est["discriminacion"] = {"ok": None if a20 is None or sp20 is None else bool(a20 > 0 and sp20 > 0),
                             "texto": f"Top 10 frente al SPY a 20 sesiones: {a20 if a20 is not None else 'sin datos todavía'}; "
                                      f"frente a los 10 peores: {sp20 if sp20 is not None else 'sin datos todavía'}"}
    plan["estado"] = est
    plan["estado_actualizado"] = datetime.now(timezone.utc).isoformat()
    texto = json.dumps(plan, indent=1, ensure_ascii=False,
                       default=lambda o: o.item() if hasattr(o, "item") else str(o))
    with open(ruta, "w") as f:
        f.write(texto)


if __name__ == "__main__":
    main()
    try:
        plan_junio()
    except Exception as e:
        print(f"Plan de junio: no se pudo actualizar el estado ({type(e).__name__}: {e})")
