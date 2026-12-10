"use client";

import { useEffect, useState } from "react";
import tope from "../public/data/lab_tope_sector.json";
import { Termino as T } from "./glosario";

/* Laboratorio: prueba del tope por sector y control semanal fantasma vs Alpaca. */

type M = { cagr?: number; dd?: number; sharpe?: number; rotacion?: number };
const TS = tope as unknown as {
  variantes?: Record<string, Record<string, M | number> & { sector_mayor_medio_valores?: number }>;
  spy?: Record<string, M>;
};
const NOMBRES: Record<string, string> = {
  v43_sector30: "v4.3: máx. 30 % por sector",
  sector20: "Máx. 20 % por sector",
  sector30_industria1: "30 % por sector y 1 valor por industria",
  sector20_industria1: "20 % por sector y 1 valor por industria",
};
const TRAMOS: [string, string][] = [["disenyo", "2016-22"], ["validacion", "2023-26"], ["24m", "24 meses"], ["largo", "2016-26"]];

export function LabTopeSector() {
  if (!TS.variantes) return null;
  const celda = (m?: M) => m?.cagr != null
    ? <>{m.cagr}%<span className="nota"> / {m.dd}%</span></> : <span className="nota">—</span>;
  return (
    <section className="seccion">
      <div className="seccion-cabecera">
        <span className="epigrafe">Prueba de concentración</span>
        <h2 className="seccion-titulo">¿Conviene un <T id="tope_sectorial">tope por sector</T> más estricto?</h2>
        <p className="nota">Se probó limitar más cuánto dinero va a un mismo sector o industria, para no
          depender de dos temas (por ejemplo petróleo y seguros). Cada celda: <T id="cagr">rentabilidad
          anual</T> / <T id="caida">caída máxima</T>.</p>
      </div>
      <div className="aviso aviso--rojo" style={{ marginBottom: 14 }}>
        <strong>No se adopta.</strong> Los topes más estrictos no mejoran de forma clara: se mantiene el 30 %.
      </div>
      <div className="desplazable">
        <table className="tabla">
          <thead><tr><th>Variante</th>{TRAMOS.map(([, et]) => <th key={et}>{et}</th>)}<th>Valores del sector mayor</th></tr></thead>
          <tbody>
            {Object.entries(TS.variantes).map(([k, v]) => (
              <tr key={k}>
                <td>{NOMBRES[k] ?? k}</td>
                {TRAMOS.map(([t]) => <td key={t}>{celda(v[t] as M)}</td>)}
                <td>{typeof v.sector_mayor_medio_valores === "number" ? v.sector_mayor_medio_valores.toLocaleString("es-ES") : "—"}</td>
              </tr>
            ))}
            {TS.spy && (
              <tr><td><strong><T id="spy">SPY</T></strong></td>{TRAMOS.map(([t]) => <td key={t}>{celda(TS.spy?.[t])}</td>)}<td>—</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}

type Semana = { semana?: string; fecha?: string; lotes?: number; lotes_rotos?: number;
  "diferencia_pesos_%"?: number | null; ok?: boolean; problemas?: unknown[]; avisos?: unknown[];
  pesos?: { ticker?: string; "fantasma_%"?: number; "alpaca_%"?: number }[] };
type PesoObj = { "fantasma_%"?: number; "alpaca_%"?: number; fantasma?: number; alpaca?: number };
type Control = { actualizado?: string; "umbral_%"?: number; ultimo?: Semana;
  pesos?: Record<string, PesoObj>; historico?: Semana[]; semanas?: Semana[] };

const num = (v: unknown): number | null => (typeof v === "number" && isFinite(v) ? v : null);

function filasPesos(c: Control | null): { t: string; f: number | null; a: number | null }[] {
  const lista = c?.ultimo?.pesos;
  if (Array.isArray(lista) && lista.length > 0)
    return lista.map((p) => ({ t: String(p.ticker ?? "?"), f: num(p["fantasma_%"]), a: num(p["alpaca_%"]) }));
  if (c?.pesos && typeof c.pesos === "object")
    return Object.entries(c.pesos).map(([t, p]) => ({ t, f: num(p?.["fantasma_%"] ?? p?.fantasma), a: num(p?.["alpaca_%"] ?? p?.alpaca) }));
  return [];
}

export function ControlSemanal() {
  const [c, setC] = useState<Control | null>(null);
  useEffect(() => {
    fetch("/data/control_semanal.json", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null)).then(setC).catch(() => setC(null));
  }, []);
  const u = c?.ultimo;
  const umbral = c?.["umbral_%"] ?? 0.5;
  const pct = (v: number | null) => (v == null ? "—" : `${v.toLocaleString("es-ES", { maximumFractionDigits: 2 })} %`);
  const filas = filasPesos(c).sort((x, y) => x.t.localeCompare(y.t));
  const semanas = Array.isArray(c?.historico) ? c!.historico! : Array.isArray(c?.semanas) ? c!.semanas! : [];
  const texto = (x: unknown) => (typeof x === "string" ? x : JSON.stringify(x));

  return (
    <section className="seccion">
      <div className="seccion-cabecera">
        <span className="epigrafe">Control semanal</span>
        <h2 className="seccion-titulo">¿Coinciden la cartera fantasma y <T id="alpaca">Alpaca</T>?</h2>
        <p className="nota">Cada semana se comprueba que los pesos de las dos carteras no se separan más
          de un {umbral.toLocaleString("es-ES")} % y que los <T id="lote_sellado">lotes sellados</T> siguen intactos.</p>
      </div>
      {!u ? (
        <p className="nota">El primer control se hará en la próxima ejecución semanal.</p>
      ) : (
        <>
          <div className={`aviso ${u.ok ? "" : "aviso--rojo"}`} style={{ marginBottom: 14 }}>
            <strong>{u.ok ? "Todo en orden" : "Hay problemas"}</strong> · semana {u.semana ?? u.fecha}:
            diferencia de pesos {pct(num(u["diferencia_pesos_%"]))},
            {" "}{u.lotes ?? 0} {(u.lotes ?? 0) === 1 ? "lote revisado" : "lotes revisados"}, {u.lotes_rotos ?? 0} con la huella rota.
            {(u.problemas ?? []).length > 0 && <ul style={{ margin: "6px 0 0 18px" }}>{u.problemas!.map((p, i) => <li key={i}>{texto(p)}</li>)}</ul>}
            {(u.avisos ?? []).length > 0 && <ul style={{ margin: "6px 0 0 18px", color: "var(--texto-medio)" }}>{u.avisos!.map((p, i) => <li key={i}>{texto(p)}</li>)}</ul>}
          </div>
          {filas.length > 0 && (
            <div className="desplazable">
              <table className="tabla">
                <thead><tr><th>Valor</th><th>Peso fantasma</th><th>Peso Alpaca</th><th>Diferencia</th></tr></thead>
                <tbody>
                  {filas.map(({ t, f, a }) => {
                    const d = f != null && a != null ? Math.round((a - f) * 100) / 100 : null;
                    return (
                      <tr key={t}><td style={{ fontWeight: 600 }}>{t}</td><td>{pct(f)}</td><td>{pct(a)}</td>
                        <td className={d != null && Math.abs(d) > umbral ? "negativo" : "nota"}>{pct(d)}</td></tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          {semanas.length > 1 && (
            <p className="nota" style={{ marginTop: 10 }}>
              Semanas anteriores: {semanas.slice(-8).map((s) => `${s.semana ?? s.fecha} ${s.ok ? "✓" : "✗"}`).join(" · ")}
            </p>
          )}
        </>
      )}
    </section>
  );
}
