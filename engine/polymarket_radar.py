"""
Radar macro con Polymarket (en SOMBRA, peso 0, solo contexto).

Lee los EVENTOS abiertos con mas volumen en 24 h (Gamma API, publica, sin
clave), se queda con los de Fed/tipos, inflacion/PIB y aranceles, y de cada
evento guarda el escenario favorito y la opcion que mas se ha movido en 24 h.
Un "shock" es un movimiento de 5 puntos o mas con al menos 25.000 USD
negociados en 24 h (sin volumen, un salto es ruido).

Salidas:
  - public/data/polymarket.json (la web lo lee; incluye "hoy" y "saltos").
  - bloque "polymarket_macro" dentro de public/data/calendario.json (--calendario).
  - data/polymarket_historial.jsonl: una linea por dia, solo se anade. Dentro
    de un ano habra un historico propio para medir si sirve de algo.
Si la API falla, se conserva lo anterior marcado como "desfasado".
No toca el modelo v4.3.
"""
import json
import os
import re
import sys
from datetime import datetime, timezone

import requests

DIR = os.path.dirname(os.path.abspath(__file__))
DATOS = os.path.join(DIR, "..", "public", "data")
RUTA = os.path.join(DATOS, "polymarket.json")
RUTA_CAL = os.path.join(DATOS, "calendario.json")
RUTA_HIST = os.path.join(DIR, "..", "data", "polymarket_historial.jsonl")
URL = "https://gamma-api.polymarket.com/events"

CATEGORIAS = {
    "fed_tipos": re.compile(r"\b(fed|fomc|interest rates?|rate cuts?|rate hikes?|bps|powell|federal reserve|ecb)\b", re.I),
    "inflacion_pib": re.compile(r"\b(cpi|inflation|pce|gdp|recession|unemployment|nonfarm|payrolls|stagflation)\b", re.I),
    "aranceles_comercio": re.compile(r"\b(tariffs?|trade war|import dut(y|ies)|sanctions|export ban)\b", re.I),
}
EXCLUIR = re.compile(r"\b(fedex|bitcoin|btc|ethereum|eth|solana|doge|nfl|nba|mlb|ufc|oscars|grammy|gta)\b", re.I)
# sectores sensibles, con los nombres de sector que usa Yahoo en nuestro ranking
SENSIBLES = {
    "fed_tipos": ["Financial Services", "Real Estate", "Utilities", "Technology"],
    "inflacion_pib": ["Consumer Defensive", "Consumer Cyclical", "Energy", "Industrials"],
    "aranceles_comercio": ["Industrials", "Technology", "Basic Materials", "Consumer Cyclical"],
}
LIQ_MIN, VOL24_MIN = 15_000.0, 2_500.0
SHOCK_PP, SHOCK_VOL = 5.0, 25_000.0


def _lista(x):
    if isinstance(x, list):
        return x
    try:
        v = json.loads(x or "[]")
        return v if isinstance(v, list) else []
    except (ValueError, TypeError):
        return []


def clasificar(titulo, desc=""):
    if EXCLUIR.search(titulo):
        return None
    for k, p in CATEGORIAS.items():
        if p.search(titulo):
            return k
    if re.search(r"\b(us|u\.s\.|economy|economic|china|europe|eu)\b", titulo, re.I) and not EXCLUIR.search(desc[:240]):
        for k, p in CATEGORIAS.items():
            if p.search(desc[:240]):
                return k
    return None


def eventos():
    out = []
    s = requests.Session()
    s.headers.update({"User-Agent": "trading-signals-radar/1.0", "Accept": "application/json"})
    for pagina in range(4):
        r = s.get(URL, timeout=30, params={"active": "true", "closed": "false", "order": "volume24hr",
                                           "ascending": "false", "limit": 100, "offset": pagina * 100})
        r.raise_for_status()
        lote = r.json()
        if not isinstance(lote, list) or not lote:
            break
        out += lote
        if len(lote) < 100:
            break
    return out


def resumir(ev):
    patas = []
    for m in ev.get("markets") or []:
        if m.get("closed") is True or m.get("active") is False:
            continue
        precios, res = _lista(m.get("outcomePrices")), _lista(m.get("outcomes"))
        try:
            si = float(precios[res.index("Yes")]) if "Yes" in res else float(precios[0])
        except (ValueError, TypeError, IndexError):
            continue
        try:
            delta = round(float(m.get("oneDayPriceChange") or 0) * 100, 1)
        except (ValueError, TypeError):
            delta = 0.0
        patas.append({"opcion": (m.get("groupItemTitle") or m.get("question") or "").strip(),
                      "prob": round(100 * si, 1), "delta_24h_pp": delta,
                      "volumen_24h": round(float(m.get("volume24hr") or 0)),
                      "slug": m.get("slug")})
    if not patas:
        return None
    patas.sort(key=lambda p: -p["prob"])
    mov = max(patas, key=lambda p: abs(p["delta_24h_pp"]))
    return {"favorito": patas[0], "mas_movida": mov, "opciones": patas[:6]}


def sectores_cartera():
    try:
        rk = json.load(open(os.path.join(DATOS, "ranking_completo.json")))
        return {f["ticker"]: f["sector"] for f in rk["filas"] if f.get("en_cartera")}
    except (OSError, ValueError, KeyError):
        return {}


def main():
    hoy = datetime.now(timezone.utc).date().isoformat()
    previo = json.load(open(RUTA)) if os.path.exists(RUTA) else {}
    try:
        evs = eventos()
    except Exception as e:
        print(f"Polymarket no disponible ({type(e).__name__}): se conserva lo anterior como desfasado")
        previo["desfasado"] = True
        json.dump(previo, open(RUTA, "w"), indent=1, ensure_ascii=False)
        return
    cartera = sectores_cartera()
    macro = []
    for ev in evs:
        cat = clasificar(ev.get("title") or "", ev.get("description") or "")
        if not cat:
            continue
        liq = float(ev.get("liquidity") or 0)
        vol24 = float(ev.get("volume24hr") or 0)
        if liq < LIQ_MIN or vol24 < VOL24_MIN:
            continue
        r = resumir(ev)
        if not r:
            continue
        shock = abs(r["mas_movida"]["delta_24h_pp"]) >= SHOCK_PP and vol24 >= SHOCK_VOL
        afectados = sorted(t for t, s in cartera.items() if s in SENSIBLES[cat])
        macro.append({"categoria": cat, "evento": ev.get("title"), "slug": ev.get("slug"),
                      "cierre": ev.get("endDate"), "volumen_24h": round(vol24), "liquidez": round(liq),
                      "multiple": len(ev.get("markets") or []) > 1, **r, "shock": shock,
                      "sectores_sensibles": SENSIBLES[cat], "valores_cartera_afectados": afectados})
    macro.sort(key=lambda x: (-x["shock"], -x["volumen_24h"]))
    bloque = {"actualizado": datetime.now(timezone.utc).isoformat(), "fecha": hoy, "desfasado": False,
              "eventos": macro[:30], "shocks": [m for m in macro if m["shock"]],
              "nota": "Solo contexto (fuente en sombra, peso 0). Shock = 5 puntos o mas en 24 h con 25.000 USD o mas negociados."}
    # compatibilidad con la web actual: "hoy" (pregunta/prob/cambio/slug) y "saltos"
    hoy_l = [{"id": m["slug"], "pregunta": m["evento"] + (f" — {m['favorito']['opcion']}" if m["multiple"] else ""),
              "prob": round(m["favorito"]["prob"] / 100, 3), "cambio": round(m["mas_movida"]["delta_24h_pp"] / 100, 3),
              "volumen_24h": m["volumen_24h"], "cierre": m["cierre"], "slug": m["favorito"].get("slug") or m["slug"],
              "categoria": m["categoria"]} for m in macro[:30]]
    salida = dict(bloque, hoy=hoy_l, saltos=[h for h, m in zip(hoy_l, macro[:30]) if m["shock"]])
    json.dump(salida, open(RUTA, "w"), indent=1, ensure_ascii=False)
    os.makedirs(os.path.dirname(RUTA_HIST), exist_ok=True)
    ya = os.path.exists(RUTA_HIST) and any(json.loads(l).get("fecha") == hoy for l in open(RUTA_HIST) if l.strip())
    if not ya:
        with open(RUTA_HIST, "a") as f:
            f.write(json.dumps({"fecha": hoy, "eventos": [{"evento": m["evento"], "categoria": m["categoria"],
                                                         "opciones": m["opciones"], "volumen_24h": m["volumen_24h"]}
                                                        for m in macro]}, ensure_ascii=False) + "\n")
    if "--calendario" in sys.argv and os.path.exists(RUTA_CAL):
        cal = json.load(open(RUTA_CAL))
        cal["polymarket_macro"] = bloque
        json.dump(cal, open(RUTA_CAL, "w"), ensure_ascii=False)
    print(f"Polymarket: {len(macro)} eventos macro, {len(bloque['shocks'])} shocks")
    for m in macro[:10]:
        print(f"  [{m['categoria']}] {m['evento'][:70]} | favorito {m['favorito']['opcion'][:30]} "
              f"{m['favorito']['prob']}% | mas movida {m['mas_movida']['delta_24h_pp']:+} pp")


if __name__ == "__main__":
    main()
