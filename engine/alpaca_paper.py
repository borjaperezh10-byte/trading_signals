"""
Replica la cartera fantasma multifuente en una cuenta PAPER de Alpaca.

Solo paper: la URL esta fijada a paper-api.alpaca.markets y no se puede
cambiar por variable de entorno. Nunca toca dinero real.

Que hace cada dia (tras el cierre):
  1. Lee las posiciones objetivo de public/data/multifuente.json.
  2. Lee las posiciones reales de la cuenta paper.
  3. Envia ordenes de mercado (fraccionadas, "day") para igualarlas.
     Fuera de horario, Alpaca las deja en cola para la apertura.
  4. Solo vende valores que este script haya comprado antes (lista en
     public/data/alpaca_paper.json), para no tocar otras posiciones.
  5. Guarda el estado de la cuenta para la web.

Uso: python alpaca_paper.py            -> sincroniza
     python alpaca_paper.py --comprobar -> solo prueba la conexion
"""
import json
import os
import sys
from datetime import datetime, timezone

import requests

BASE = "https://paper-api.alpaca.markets"   # fijo: solo paper
DIR = os.path.dirname(os.path.abspath(__file__))
OBJETIVO = os.path.join(DIR, "..", "public", "data", "multifuente.json")
SALIDA = os.path.join(DIR, "..", "public", "data", "alpaca_paper.json")
MIN_USD = 5.0   # ignora diferencias menores (evita ordenes minusculas)


def alpaca(t):
    return t.replace("-", ".")


def yahoo(t):
    return t.replace(".", "-")


def cabeceras():
    k, s = os.environ.get("ALPACA_API_KEY"), os.environ.get("ALPACA_SECRET_KEY")
    if not k or not s:
        sys.exit("Faltan ALPACA_API_KEY / ALPACA_SECRET_KEY")
    return {"APCA-API-KEY-ID": k, "APCA-API-SECRET-KEY": s}


def api(metodo, ruta, **kw):
    r = requests.request(metodo, BASE + ruta, headers=cabeceras(), timeout=30, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"{metodo} {ruta} -> {r.status_code}: {r.text[:200]}")
    return r.json() if r.text else {}


def main():
    cuenta = api("GET", "/v2/account")
    print(f"Conectado a Alpaca PAPER. Estado: {cuenta['status']}, "
          f"equity {float(cuenta['equity']):,.0f} USD")
    if "--comprobar" in sys.argv:
        return

    previo = json.load(open(SALIDA)) if os.path.exists(SALIDA) else {}
    gestionados = set(previo.get("gestionados", []))
    objetivo = json.load(open(OBJETIVO))
    ruta_salud = os.path.join(os.path.dirname(OBJETIVO), "salud_pipeline.json")
    salud = json.load(open(ruta_salud)) if os.path.exists(ruta_salud) else {}
    if not salud.get("ok") or salud.get("datos_hasta") != objetivo.get("fecha_datos"):
        print(f"Cortafuegos no superado o desfasado ({salud.get('datos_hasta')} vs "
              f"{objetivo.get('fecha_datos')}): no se envia ninguna orden")
        return
    if objetivo.get("es_demo"):
        print("Cartera fantasma vacia: nada que replicar")
        return
    # Yahoo escribe BRK-B y Alpaca BRK.B: aqui se trabaja con el nombre de Yahoo
    meta = {t: float(q) for t, q in objetivo.get("posiciones", {}).items()}

    posiciones = {yahoo(p["symbol"]): p for p in api("GET", "/v2/positions")}
    pendientes = {yahoo(o["symbol"]) for o in api("GET", "/v2/orders", params={"status": "open"})}
    activos_ok = {}
    enviadas = []
    for t in sorted(set(meta) | (gestionados & set(posiciones))):
        if t in pendientes:
            print(f"  {t}: orden pendiente, se espera")
            continue
        actual = float(posiciones[t]["qty"]) if t in posiciones else 0.0
        precio = (float(posiciones[t]["current_price"]) if t in posiciones else None)
        diferencia = meta.get(t, 0.0) - actual
        if t not in activos_ok:
            try:
                a = api("GET", f"/v2/assets/{alpaca(t)}")
                activos_ok[t] = a.get("tradable") and a.get("fractionable")
            except RuntimeError:
                activos_ok[t] = False
        if not activos_ok[t]:
            print(f"  {t}: no negociable/fraccionable en Alpaca, se omite")
            continue
        if precio is not None and abs(diferencia) * precio < MIN_USD:
            continue
        if abs(diferencia) < 1e-4:
            continue
        lado = "buy" if diferencia > 0 else "sell"
        cantidad = round(abs(diferencia), 6)
        if lado == "sell":
            cantidad = min(cantidad, actual)
        orden = api("POST", "/v2/orders", json={
            "symbol": alpaca(t), "qty": str(cantidad), "side": lado,
            "type": "market", "time_in_force": "day"})
        enviadas.append({"ticker": t, "lado": lado, "acciones": cantidad,
                         "id": orden.get("id"), "estado": orden.get("status")})
        print(f"  {lado:<4} {cantidad:>10.4f} {t}")
        if lado == "buy":
            gestionados.add(t)
    gestionados = {t for t in gestionados if t in meta or t in posiciones}

    posiciones = api("GET", "/v2/positions")
    cuenta = api("GET", "/v2/account")
    salida = {
        "actualizado": datetime.now(timezone.utc).isoformat(),
        "solo_paper": True,
        "equity_usd": float(cuenta["equity"]),
        "cash_usd": float(cuenta["cash"]),
        "gestionados": sorted(gestionados),
        "posiciones": [{"ticker": yahoo(p["symbol"]), "acciones": float(p["qty"]),
                        "valor_usd": float(p["market_value"]),
                        "pyg_usd": float(p["unrealized_pl"])}
                       for p in posiciones if yahoo(p["symbol"]) in gestionados],
        "ordenes_hoy": enviadas,
        # fecha = sesion de los datos (el proceso corre por la manana siguiente)
        "historico": ([h for h in previo.get("historico", []) if h.get("fecha") != objetivo.get("fecha_datos")] + [{
            "fecha": objetivo.get("fecha_datos") or datetime.now(timezone.utc).date().isoformat(),
            "valor_gestionado_usd": round(sum(float(p["market_value"]) for p in posiciones
                                              if yahoo(p["symbol"]) in gestionados), 2)}])[-500:],
    }
    with open(SALIDA, "w") as f:
        json.dump(salida, f, indent=1)
    print(f"{len(enviadas)} ordenes enviadas. Guardado {SALIDA}")


if __name__ == "__main__":
    main()
