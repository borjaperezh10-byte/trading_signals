"use client";

import { Termino as T } from "./glosario";
import { useState } from "react";
import alp from "../public/data/alpaca_paper.json";
import {
  datosMF as mf, DetalleSenal, MiniCalendario, Activo, PastillaSenal, sector, eur, cls,
  filasCompletas, type Fila,
} from "./senales";
import { superaCriterio, TEXTO_CRITERIO_OK, TEXTO_CRITERIO_NO } from "./multifuente";
import MovimientosModelo from "./movimientos";
import { IconoInfo, IconoTendencia, IconoRayo, IconoCalendario } from "./iconos";

/* Pestaña "Hoy": todo lo que importa del modelo en una pantalla.
   Une el antiguo Panel principal con la parte de cartera de Multifuente. */

type Regimen = { alcista: boolean; spy: number; sma200: number; distancia_pct: number };

const A = alp as unknown as {
  historico?: { fecha: string; valor_gestionado_usd?: number }[];
  posiciones?: unknown[];
};

const p2 = (n: number) => n.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const signo = (n: number) => (n >= 0 ? "+" : "");

/* Días hábiles (lunes a viernes) entre hoy y una fecha */
function habilesHasta(f: Date) {
  const d = new Date(); d.setHours(12, 0, 0, 0);
  let n = 0;
  while (d < f) {
    d.setDate(d.getDate() + 1);
    const w = d.getDay();
    if (w !== 0 && w !== 6 && d <= f) n++;
  }
  return n;
}

/* El modelo rebalancea en la primera ejecución de cada mes */
function proximoRebalanceo() {
  const h = new Date();
  const f = new Date(h.getFullYear(), h.getMonth() + 1, 1, 12);
  while (f.getDay() === 0 || f.getDay() === 6) f.setDate(f.getDate() + 1);
  return f;
}

function Chispa({ valores, color }: { valores: number[]; color: string }) {
  if (valores.length < 2) return null;
  const W = 110, H = 44, P = 3;
  const min = Math.min(...valores), max = Math.max(...valores), rango = max - min || 1;
  const x = (i: number) => P + (i / (valores.length - 1)) * (W - 2 * P);
  const y = (v: number) => H - P - ((v - min) / rango) * (H - 2 * P);
  const d = valores.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  return (
    <svg className="kpi-chispa" viewBox={`0 0 ${W} ${H}`} aria-hidden="true">
      <path d={d} fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx={x(valores.length - 1)} cy={y(valores[valores.length - 1])} r="3" fill={color} />
    </svg>
  );
}

/* Curva en % desde el inicio: modelo, SPY y espejo en Alpaca */
type Serie = { nombre: string; color: string; puntos: { f: string; v: number }[] };

function CurvaComparada({ series }: { series: Serie[] }) {
  const validas = series.filter((s) => s.puntos.length >= 2);
  if (!validas.length) {
    return <p className="nota">La curva se dibujará cuando haya al menos dos días de historial.</p>;
  }
  const fechas = Array.from(new Set(validas.flatMap((s) => s.puntos.map((p) => p.f)))).sort();
  const todos = validas.flatMap((s) => s.puntos.map((p) => p.v));
  const min = Math.min(0, ...todos), max = Math.max(0, ...todos), rango = max - min || 1;
  const W = 800, H = 220, P = 10;
  const x = (f: string) => P + (fechas.length > 1 ? fechas.indexOf(f) / (fechas.length - 1) : 0) * (W - 2 * P);
  const y = (v: number) => H - P - ((v - min) / rango) * (H - 2 * P);
  return (
    <div className="detalle-grafico">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Rentabilidad acumulada del modelo frente al SPY">
        <line x1="0" x2={W} y1={y(0)} y2={y(0)} stroke="#22324d" strokeDasharray="4 4" />
        {validas.map((s) => (
          <path key={s.nombre} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round"
                d={s.puntos.map((p, i) => `${i ? "L" : "M"}${x(p.f).toFixed(1)},${y(p.v).toFixed(1)}`).join(" ")} />
        ))}
      </svg>
      <div className="orden-fila" style={{ marginTop: 8 }}>
        <span className="filtros" style={{ gap: 14 }}>
          {validas.map((s) => (
            <span key={s.nombre} className="nota" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
              <span style={{ width: 12, height: 3, borderRadius: 2, background: s.color }} />
              {s.nombre} {signo(s.puntos[s.puntos.length - 1].v)}{p2(s.puntos[s.puntos.length - 1].v)}%
            </span>
          ))}
        </span>
        <span className="nota">{fechas[0]} → {fechas[fechas.length - 1]}</span>
      </div>
    </div>
  );
}

export default function VistaHoy({ regimen, onIr }: { regimen: Regimen; onIr: (v: string) => void }) {
  const completas = filasCompletas();
  const porTicker = new Map<string, Fila>([...completas, ...mf.ranking].map((x) => [x.ticker, x]));
  const posiciones = Object.keys(mf.posiciones).sort();
  const [elegida, setElegida] = useState<string | null>(posiciones[0] ?? null);

  const diferenciaSpy = mf.rentabilidad - mf.rentabilidad_spy;
  const marcaMedidor = Math.max(2, Math.min(98, 50 + regimen.distancia_pct * 5));
  const rebal = proximoRebalanceo();
  const diasRebal = habilesHasta(rebal);

  /* Resultados en los próximos 5 días hábiles de algún valor en cartera */
  const alertas = posiciones
    .map((t) => porTicker.get(t))
    .filter((x): x is Fila => !!x?.proximos_resultados)
    .map((x) => ({ x, d: habilesHasta(new Date(x.proximos_resultados + "T12:00:00")) }))
    .filter(({ x, d }) => d <= 5 && x.proximos_resultados! >= new Date().toISOString().slice(0, 10));

  const h0 = mf.historico[0];
  const series: Serie[] = [
    { nombre: "Modelo", color: "#22d3ee",
      puntos: mf.historico.map((h) => ({ f: h.fecha, v: 100 * (h.equity / mf.capital_inicial - 1) })) },
    { nombre: "SPY", color: "#a9b7cc",
      puntos: h0 ? mf.historico.map((h) => ({ f: h.fecha, v: 100 * (h.spy / h0.spy - 1) })) : [] },
  ];
  const alpHist = (A.historico ?? []).filter((h) => (h.valor_gestionado_usd ?? 0) > 0);
  if (alpHist.length >= 2) {
    const a0 = alpHist[0].valor_gestionado_usd!;
    series.push({ nombre: "Alpaca (espejo)", color: "#22c55e",
      puntos: alpHist.map((h) => ({ f: h.fecha, v: 100 * (h.valor_gestionado_usd! / a0 - 1) })) });
  }

  const elegidaFila = elegida ? porTicker.get(elegida) : undefined;

  return (
    <>
      <div className="kpis">
        <div className="kpi">
          <span className="kpi-titulo"><T id="cartera_fantasma">Cartera del modelo</T> <IconoInfo /></span>
          {mf.es_demo ? (
            <span className="kpi-sub" style={{ marginTop: 10 }}>Empieza con la primera ejecución.</span>
          ) : (
            <div className="kpi-fila">
              <div>
                <div className={`kpi-cifra ${cls(mf.rentabilidad)}`}>{signo(mf.rentabilidad)}{p2(mf.rentabilidad)}%</div>
                <div className="kpi-sub">{eur(mf.equity)} € de {eur(mf.capital_inicial)} €</div>
              </div>
              <Chispa valores={mf.historico.map((h) => h.equity)} color={mf.rentabilidad >= 0 ? "#22c55e" : "#f05252"} />
            </div>
          )}
        </div>

        <div className="kpi">
          <span className="kpi-titulo"><span>Frente al <T id="spy">SPY</T></span> <IconoTendencia /></span>
          <div className={`kpi-cifra ${cls(diferenciaSpy)}`}>{signo(diferenciaSpy)}{p2(diferenciaSpy)} puntos</div>
          <div className="kpi-sub">SPY en el mismo periodo: {signo(mf.rentabilidad_spy)}{p2(mf.rentabilidad_spy)}%</div>
        </div>

        <div className="kpi">
          <span className="kpi-titulo">Posiciones <IconoRayo /></span>
          <div className="kpi-cifra">{posiciones.length}</div>
          <span className="kpi-chip">
            {alertas.length ? `${alertas.length} con resultados en 5 días` : "Ninguna presenta resultados en 5 días"}
          </span>
        </div>

        <div className="kpi">
          <span className="kpi-titulo"><T id="rebalanceo">Próximo rebalanceo</T> <IconoCalendario /></span>
          <div className="kpi-cifra">{diasRebal} {diasRebal === 1 ? "día" : "días"}</div>
          <div className="kpi-sub">
            Hábiles, hasta el {rebal.toLocaleDateString("es-ES", { weekday: "short", day: "2-digit", month: "short" })}
          </div>
        </div>

        <div className="kpi">
          <span className="kpi-titulo"><T id="media200">Tendencia del mercado</T> <IconoInfo /></span>
          <div className={`kpi-cifra ${regimen.alcista ? "positivo" : "negativo"}`}>
            {regimen.alcista ? "Alcista" : "Bajista"}
          </div>
          <div className="medidor" aria-hidden="true">
            <span className="medidor-marca" style={{ left: `${marcaMedidor}%` }} />
          </div>
          <div className="kpi-sub" style={{ marginTop: 8 }}>
            SPY {eur(regimen.spy)} · media 200 sesiones {eur(regimen.sma200)}
          </div>
        </div>
      </div>

      {alertas.length > 0 && (
        <div className="aviso" style={{ marginTop: 20 }}>
          <strong>Resultados en los próximos 5 días:</strong>{" "}
          {alertas.map(({ x, d }) => `${x.ticker} (${d === 0 ? "hoy" : `en ${d} ${d === 1 ? "día" : "días"}`})`).join(" · ")}.
          Publicar resultados suele mover mucho el precio.
        </div>
      )}

      <div className="tablero">
        <div style={{ display: "flex", flexDirection: "column", gap: 20, minWidth: 0 }}>
          <section className="seccion" style={{ marginTop: 0 }}>
            <div className="caja-cabecera">
              <span className="caja-titulo">Modelo frente al <T id="spy">SPY</T></span>
              <span className="nota">Rentabilidad acumulada desde el inicio de la cartera fantasma</span>
            </div>
            <CurvaComparada series={series} />
          </section>

          <section className="seccion" style={{ marginTop: 0 }}>
            <div className="caja-cabecera">
              <span className="caja-titulo">Las {posiciones.length} posiciones del modelo</span>
              <button className="enlace-boton" onClick={() => onIr("ranking")}>Ver ranking completo →</button>
            </div>
            <div className="desplazable">
              <table className="tabla">
                <thead>
                  <tr><th>Acción</th><th><T id="puesto">Puesto</T></th><th><T id="senal">Señal</T></th><th><T id="peso">Peso</T></th><th>Por qué está</th><th>Resultados</th></tr>
                </thead>
                <tbody>
                  {posiciones.map((t) => {
                    const x = porTicker.get(t);
                    return (
                      <tr key={t} className={`fila-senal ${elegida === t ? "fila-senal--activa" : ""}`}
                          onClick={() => setElegida(t)}>
                        <td><Activo ticker={t} sub={x ? sector(x.sector) : undefined} /></td>
                        <td>{x?.puesto ?? "—"}</td>
                        <td>{x ? <PastillaSenal nota={x.nota} /> : <span className="nota">—</span>}</td>
                        <td>{x?.peso_objetivo ? `${(100 * x.peso_objetivo).toFixed(1).replace(".", ",")}%` : "—"}</td>
                        <td style={{ whiteSpace: "normal", minWidth: 220, color: "var(--texto-medio)", fontSize: 13 }}>
                          {x?.a_favor?.length
                            ? x.a_favor.slice(0, 2).join(" · ")
                            : x ? "Se mantiene por la regla de retención" : "Fuera de los 30 primeros hoy; se mantiene por la regla de retención"}
                        </td>
                        <td className="fecha-entrada">
                          {x?.proximos_resultados
                            ? new Date(x.proximos_resultados + "T12:00:00").toLocaleDateString("es-ES", { day: "2-digit", month: "short" })
                            : "—"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p className="nota" style={{ marginTop: 12 }}>
              El modelo conserva un valor mientras siga entre los {2 * (mf.config?.n ?? 10)} primeros
              (<T id="retencion">regla de retención</T>).
            </p>
          </section>

          <MovimientosModelo />

          <p className="nota">{superaCriterio() ? TEXTO_CRITERIO_OK : TEXTO_CRITERIO_NO}</p>
        </div>

        <div className="columna-detalle">
          <DetalleSenal x={elegidaFila} />
          <MiniCalendario onVerTodo={() => onIr("calendario")} />
        </div>
      </div>
    </>
  );
}
