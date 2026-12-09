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
    previo = json.load(open(SALIDA)) if os.path.exists(SALIDA) else {"semanas": []}
    fila = {"semana": semana, "fecha": hoy.date().isoformat(), "lotes": len(lotes), "lotes_rotos": rotos,
            "diferencia_pesos_%": dif, "ok": not problemas, "problemas": problemas, "avisos": avisos}
    previo["semanas"] = [s for s in previo["semanas"] if s["semana"] != semana] + [fila]
    previo.update({"actualizado": hoy.isoformat(), "ultimo": fila, "pesos": pesos, "umbral_%": UMBRAL})
    with open(SALIDA, "w") as f:
        json.dump(previo, f, indent=1, ensure_ascii=False)
    print(f"Control: {'OK' if fila['ok'] else 'AVISOS'} | lotes {len(lotes)} | diferencia de pesos {dif} %")
    for p in problemas:
        print(f"  - {p}")


if __name__ == "__main__":
    main()
