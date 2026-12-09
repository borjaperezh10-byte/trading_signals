import { NextResponse } from "next/server";

/* Precios reales para la pestaña Cartera.
   GET /api/precios?tickers=AAPL,SPY&desde=2026-12-01
   -> { AAPL: { ultimo, fecha, serie: [["2026-12-01", 230.1], ...] }, ... }
   Fuente: gráfico diario de Yahoo Finance (sin clave), pedido desde el
   servidor de Vercel porque el navegador no puede llamarlo directamente. */

export const dynamic = "force-dynamic";

type Serie = { ultimo: number; fecha: string; serie: [string, number][] };

const limpiar = (t: string) => t.trim().toUpperCase().replace(/\./g, "-");
const valido = (t: string) => /^[A-Z][A-Z0-9-]{0,9}$/.test(t);

async function yahoo(ticker: string, desde: number): Promise<Serie | null> {
  const p1 = Math.floor(desde / 1000) - 7 * 86400;
  const p2 = Math.floor(Date.now() / 1000) + 86400;
  const url = `https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(ticker)}` +
    `?period1=${p1}&period2=${p2}&interval=1d&includePrePost=false`;
  const r = await fetch(url, {
    headers: { "User-Agent": "Mozilla/5.0 (compatible; cartera-ficticia/1.0)" },
    cache: "no-store",
  });
  if (!r.ok) return null;
  const j = await r.json();
  const res = j?.chart?.result?.[0];
  if (!res) return null;
  const ts: number[] = res.timestamp ?? [];
  const cierres: (number | null)[] = res.indicators?.quote?.[0]?.close ?? [];
  const serie: [string, number][] = [];
  ts.forEach((t, i) => {
    const c = cierres[i];
    if (c != null && isFinite(c)) serie.push([new Date(t * 1000).toISOString().slice(0, 10), +c.toFixed(4)]);
  });
  const ultimo = res.meta?.regularMarketPrice ?? serie[serie.length - 1]?.[1];
  if (!ultimo) return null;
  const fecha = res.meta?.regularMarketTime
    ? new Date(res.meta.regularMarketTime * 1000).toISOString().slice(0, 10)
    : serie[serie.length - 1]?.[0];
  return { ultimo: +(+ultimo).toFixed(4), fecha, serie };
}

export async function GET(req: Request) {
  const q = new URL(req.url).searchParams;
  const tickers = Array.from(new Set((q.get("tickers") ?? "").split(",").map(limpiar).filter(valido))).slice(0, 60);
  const desdeTxt = q.get("desde");
  const desde = desdeTxt && /^\d{4}-\d{2}-\d{2}$/.test(desdeTxt) ? Date.parse(desdeTxt) : Date.now() - 10 * 86400000;
  const salida: Record<string, Serie | null> = {};
  await Promise.all(tickers.map(async (t) => {
    try { salida[t] = await yahoo(t, desde); } catch { salida[t] = null; }
  }));
  return NextResponse.json(salida, { headers: { "Cache-Control": "s-maxage=300, stale-while-revalidate=600" } });
}
