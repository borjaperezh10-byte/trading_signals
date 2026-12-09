"use client";

import { useState } from "react";
import mf from "../public/data/multifuente.json";
import lab from "../public/data/lab_cartera.json";

/* Vista del modelo multifuente en sombra. Lee dos archivos:
   - multifuente.json: cartera fantasma diaria (senales_multifuente.py)
   - lab_cartera.json: ultima validacion historica (lab_cartera.py)   */

type Fila = {
  ticker: string; sector: string; nota: number; en_cartera: boolean;
  peso_objetivo: number; fuentes: Record<string, number | null>;
  a_favor?: string[]; en_contra?: string[]; proximos_resultados?: string | null;
  precios?: [string, number][];
};
type Metr = { cagr: number; dd: number; sharpe: number };

const d = mf as unknown as {
  es_demo?: boolean; capital_inicial: number; equity: number; rentabilidad: number;
  rentabilidad_spy: number; posiciones: Record<string, number>; ranking: Fila[];
  pesos_fuentes: Record<string, number>; fecha_datos: string;
  historico: { fecha: string; equity: number; spy: number }[];
  operaciones: { fecha: string; ticker: string; accion: string; importe: number }[];
};
const l = lab as unknown as {
  recomendada?: { etiqueta: string; supera_criterio: boolean };
  resultados?: Record<string, Record<string, Metr>>;
  referencias?: Record<string, Record<string, Metr>>;
  ic?: Record<string, Record<string, { media: number | null; t: number | null }>>;
};

const NOMBRES: Record<string, string> = {
  tendencia: "Tendencia", calidad: "Calidad", resultados: "Resultados y analistas",
  valoracion: "Valoración", directivos: "Directivos (sombra)",
  estabilidad: "Baja volatilidad (sombra)", sorpresa_sec: "Sorpresa BPA SEC (sombra)",
  reaccion_resultados: "Reacción a resultados (sombra)", maximo_52s: "Cerca del máximo anual (sombra)",
  precio_objetivo: "Precio objetivo analistas (sombra)",
  casas_buenas: "Casas de análisis con buen historial (sombra)",
  cortos: "Posiciones bajistas FINRA (sombra)",
  rentabilidad_bruta: "Rentabilidad bruta sola (sombra)",
  inversores_13f: "Grandes inversores value, 13F (sombra)",
};

function MiniGrafico({ precios }: { precios: [string, number][] }) {
  if (precios.length < 2) return null;
  const W = 600, H = 160, P = 6;
  const v = precios.map((p) => p[1]);
  const min = Math.min(...v), max = Math.max(...v), rango = max - min || 1;
  const x = (i: number) => P + (i / (v.length - 1)) * (W - 2 * P);
  const y = (n: number) => H - P - ((n - min) / rango) * (H - 2 * P);
  const d = v.map((n, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(n).toFixed(1)}`).join(" ");
  const sube = v[v.length - 1] >= v[0];
  return (
    <div className="grafico">
      <svg viewBox={`0 0 ${W} ${H}`} role="img"
           aria-label={`Precio del último año, de ${min.toFixed(2)} a ${max.toFixed(2)}`}>
        <path d={d} fill="none" stroke={sube ? "#3fb950" : "#f85149"} strokeWidth="1.5" />
      </svg>
      <p className="nota">Último año: {precios[0][0]} → {precios[precios.length - 1][0]} ·
        mín. {min.toFixed(2)} · máx. {max.toFixed(2)} · último {v[v.length - 1].toFixed(2)}</p>
    </div>
  );
}

function Ficha({ x }: { x: Fila }) {
  return (
    <div className="explicacion" style={{ marginTop: 12 }}>
      <div className="explicacion-titulo">{x.ticker} · {x.sector}
        {x.proximos_resultados ? ` · próximos resultados ${x.proximos_resultados}` : ""}</div>
      {x.precios && <MiniGrafico precios={x.precios} />}
      <div className="duo" style={{ marginTop: 12 }}>
        <div className="explicacion-grupo">
          <div className="explicacion-titulo positivo">A favor</div>
          {(x.a_favor ?? []).length ? (x.a_favor ?? []).map((t) => <p className="nota" key={t}>+ {t}</p>)
            : <p className="nota">Ninguna fuente destaca a favor.</p>}
        </div>
        <div className="explicacion-grupo">
          <div className="explicacion-titulo negativo">En contra</div>
          {(x.en_contra ?? []).length ? (x.en_contra ?? []).map((t) => <p className="nota" key={t}>− {t}</p>)
            : <p className="nota">Ninguna fuente destaca en contra.</p>}
        </div>
      </div>
      <div className="desplazable" style={{ marginTop: 12 }}>
        <table className="tabla"><tbody>
          {Object.entries(x.fuentes).map(([f, v]) => (
            <tr key={f}><td>{NOMBRES[f] ?? f}</td>
              <td className={v == null ? "" : v >= 0 ? "positivo" : "negativo"}>{v == null ? "—" : v.toFixed(2)}</td></tr>
          ))}
        </tbody></table>
      </div>
      {x.proximos_resultados && (
        <p className="nota" style={{ marginTop: 8 }}>Ojo: publicar resultados suele mover mucho el precio.
          Evita abrir una posición nueva en los días previos.</p>
      )}
    </div>
  );
}
const pct = (n: number) => `${n >= 0 ? "+" : ""}${n.toFixed(1)}%`;
const cls = (n: number) => (n >= 0 ? "positivo" : "negativo");
const eur = (n: number) =>
  n.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function retornoMultifuente(): number | undefined {
  return d.es_demo ? undefined : d.rentabilidad;
}

export default function VistaMultifuente() {
  const [abierta, setAbierta] = useState<string | null>(null);
  const rec = l.recomendada;
  const val = rec && l.resultados?.validacion?.[rec.etiqueta];
  const m24 = rec && l.resultados?.["24m"]?.[rec.etiqueta];
  const spyVal = l.referencias?.validacion?.SPY;
  const spy24 = l.referencias?.["24m"]?.SPY;
  const ic = l.ic?.largo ?? {};

  return (
    <>
      <section className="seccion" style={{ marginTop: 0 }}>
        <div className="seccion-cabecera">
          <span className="epigrafe">Modelo en sombra</span>
          <h2 className="seccion-titulo">Multifuente</h2>
          <p className="nota">
            Combina varias fuentes (tendencia, calidad, resultados y analistas, valoración)
            con pesos que se recalibran según lo que acierta cada una. Cartera fantasma de
            {" "}{eur(d.capital_inicial)} €, rebalanceo mensual. <strong>Todavía no ha
            superado el criterio</strong> (batir al SPY con menos caída), así que sus
            señales son para observar, no para operar.
          </p>
        </div>

        {d.es_demo ? (
          <div className="vacio"><p>La cartera empezará con la primera ejecución del flujo
            <em> Señales multifuente (sombra)</em>.</p></div>
        ) : (
          <div className="duo">
            <div className="panel">
              <span className="panel-titulo"><span>Cartera fantasma</span>
                <span className="etiqueta">{d.fecha_datos}</span></span>
              <div className={`panel-cifra ${cls(d.rentabilidad)}`}>{pct(d.rentabilidad)}</div>
              <p className="nota">{eur(d.equity)} € · {Object.keys(d.posiciones).length} posiciones</p>
            </div>
            <div className="panel">
              <span className="panel-titulo"><span>SPY mismo periodo</span></span>
              <div className={`panel-cifra ${cls(d.rentabilidad_spy)}`}>{pct(d.rentabilidad_spy)}</div>
              <p className="nota">La referencia a batir</p>
            </div>
          </div>
        )}
      </section>

      {rec && val && spyVal && (
        <section className="seccion">
          <div className="seccion-cabecera">
            <span className="epigrafe">Validación histórica</span>
            <h2 className="seccion-titulo">Cómo le habría ido</h2>
            <p className="nota">Configuración elegida con 2016-2022 y medida en datos que no vio.</p>
          </div>
          <div className="desplazable">
            <table className="tabla">
              <thead><tr><th>Periodo</th><th>Modelo anual</th><th>Caída</th><th>SPY anual</th><th>Caída SPY</th></tr></thead>
              <tbody>
                <tr><td>2023-2026</td><td>{val.cagr}%</td><td>{val.dd}%</td><td>{spyVal.cagr}%</td><td>{spyVal.dd}%</td></tr>
                {m24 && spy24 && (
                  <tr><td>Últimos 24 meses</td><td>{m24.cagr}%</td><td>{m24.dd}%</td><td>{spy24.cagr}%</td><td>{spy24.dd}%</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="seccion">
        <div className="seccion-cabecera">
          <span className="epigrafe">Fuentes</span>
          <h2 className="seccion-titulo">Peso actual y acierto histórico</h2>
          <p className="nota">IC: correlación entre la nota de hoy y la rentabilidad del mes
            siguiente (2016-2026). Por encima de 0,02 de forma estable ya es útil.</p>
        </div>
        <div className="desplazable">
          <table className="tabla">
            <thead><tr><th>Fuente</th><th>Peso</th><th>IC</th><th>t</th></tr></thead>
            <tbody>
              {Object.keys(NOMBRES).map((f) => (
                <tr key={f}>
                  <td>{NOMBRES[f]}</td>
                  <td>{d.pesos_fuentes[f] !== undefined ? `${Math.round(100 * d.pesos_fuentes[f])}%` : "0%"}</td>
                  <td>{ic[f]?.media ?? "—"}</td>
                  <td>{ic[f]?.t ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {d.ranking.length > 0 && (
        <section className="seccion">
          <div className="seccion-cabecera">
            <span className="epigrafe">Ranking</span>
            <h2 className="seccion-titulo">Mejores notas de hoy</h2>
            <p className="nota">Cada fuente puntúa de −1 a +1. ● = en la cartera fantasma.
              Pulsa un valor para ver su ficha.</p>
          </div>
          <div className="desplazable">
            <table className="tabla">
              <thead><tr><th>Valor</th><th>Sector</th><th>Nota</th><th>Peso</th>
                <th>Tend.</th><th>Cal.</th><th>Res.</th><th>Val.</th></tr></thead>
              <tbody>
                {d.ranking.slice(0, 25).map((x) => (
                  <tr key={x.ticker} style={{ cursor: "pointer" }}
                      onClick={() => setAbierta(abierta === x.ticker ? null : x.ticker)}>
                    <td style={{ fontWeight: 600 }}>{x.en_cartera ? "● " : ""}{x.ticker}</td>
                    <td>{x.sector}</td>
                    <td>{x.nota.toFixed(2)}</td>
                    <td>{x.peso_objetivo ? `${(100 * x.peso_objetivo).toFixed(1)}%` : "—"}</td>
                    {["tendencia", "calidad", "resultados", "valoracion"].map((f) => (
                      <td key={f} className={x.fuentes[f] == null ? "" : cls(x.fuentes[f] as number)}>
                        {x.fuentes[f] == null ? "—" : (x.fuentes[f] as number).toFixed(2)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {abierta && d.ranking.find((x) => x.ticker === abierta) && (
            <Ficha x={d.ranking.find((x) => x.ticker === abierta) as Fila} />
          )}
        </section>
      )}

      <section className="seccion">
        <p className="nota">
          Informe completo del modelo frente al SPY desde 2016 (rentabilidades, caídas, meses
          buenos y malos): <a href="/informes/multifuente_backtest.html" target="_blank"
          rel="noreferrer">abrir informe QuantStats</a>.
        </p>
      </section>
    </>
  );
}
