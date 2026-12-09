"use client";

import { useState } from "react";
import lab from "../public/data/lab_cartera.json";
import { datosMF as d, NOMBRES, TablaSenales, DetalleSenal, pct, cls, eur } from "./senales";

/* Vista del modelo multifuente en sombra. Lee dos archivos:
   - multifuente.json: cartera fantasma diaria (senales_multifuente.py)
   - lab_cartera.json: ultima validacion historica (lab_cartera.py)   */

type Metr = { cagr: number; dd: number; sharpe: number };

const l = lab as unknown as {
  recomendada?: { etiqueta: string; supera_criterio: boolean };
  resultados?: Record<string, Record<string, Metr>>;
  referencias?: Record<string, Record<string, Metr>>;
  ic?: Record<string, Record<string, { media: number | null; t: number | null }>>;
};

export function retornoMultifuente(): number | undefined {
  return d.es_demo ? undefined : d.rentabilidad;
}

export default function VistaMultifuente() {
  const [abierta, setAbierta] = useState<string | null>(d.ranking[0]?.ticker ?? null);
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
        <div className="tablero">
          <TablaSenales filas={d.ranking} elegida={abierta}
                        onElegir={(t) => setAbierta(t)} titulo="Mejores notas de hoy" />
          <div className="columna-detalle">
            <DetalleSenal x={d.ranking.find((x) => x.ticker === abierta)} />
          </div>
        </div>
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
