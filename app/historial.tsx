"use client";

import { Fragment, useState } from "react";
import ver from "../public/data/versiones.json";
import fu from "../public/data/fuentes.json";
import vv from "../public/data/versiones_ventanas.json";

/* Dos pestañas: historial de versiones del modelo frente al SPY, y registro
   de todas las fuentes/repositorios evaluados con su estado. */

type M = { cagr: number | null; dd: number | null } | null;
type Version = {
  version: string; fecha: string; nombre: string; cambios: string; costes: string;
  validacion: M; "24m": M; largo: M; veredicto: string;
};
const V = ver as unknown as {
  nota: string; referencia: Record<string, M> & { nombre: string }; versiones: Version[];
};
const W = vv as unknown as {
  fin: string | null; spy: Record<string, M>; versiones: Record<string, Record<string, M>>;
};
const VENTANAS = ["1a", "2a", "5a", "10a"];
const ETIQ: Record<string, string> = {
  "1a": "Último año", "2a": "Últimos 2 años", "5a": "Últimos 5 años", "10a": "Últimos 10 años",
};

type Fuente = {
  nombre: string; tipo: string; estado: string; motivo: string; origen: string;
  url: string | null; peso?: string; aporta?: string;
};
const F = fu as unknown as { nota: string; fuentes: Fuente[] };

function celda(m: M, ref: M) {
  if (!m || m.cagr == null) return <td className="nota">—</td>;
  const dif = ref && ref.cagr != null ? m.cagr - ref.cagr : null;
  return (
    <td>
      {m.cagr}%{m.dd != null && <span className="nota"> / {m.dd}%</span>}
      {dif != null && (
        <div className={dif >= 0 ? "positivo" : "negativo"} style={{ fontSize: 12 }}>
          {dif >= 0 ? "+" : ""}{dif.toFixed(1)} vs SPY
        </div>
      )}
    </td>
  );
}

export function VistaVersiones() {
  const r = V.referencia;
  const lista = [...V.versiones].reverse();
  return (
    <section className="seccion" style={{ marginTop: 0 }}>
      <div className="seccion-cabecera">
        <span className="epigrafe">Historial</span>
        <h2 className="seccion-titulo">Versiones del modelo</h2>
        <p className="nota">{V.nota} Criterio para darlo por bueno: ganar más que el SPY
          con menos caída en 2023-2026.</p>
        {W.fin && (
          <p className="nota">Columnas de la derecha: cada versión recalculada con los datos actuales
            (incluidas las empresas deslistadas) en los últimos 1, 2, 5 y 10 años hasta {W.fin},
            frente al SPY. Rentabilidad anual / caída máxima. Los últimos 1 y 2 años son datos que
            ninguna versión usó para elegir su configuración; los de 5 y 10 años incluyen el periodo
            de diseño (2016-2022), así que ahí los modelos parten con ventaja.
            La v2.0 no se puede recalcular igual (usaba otros pesos de partida).</p>
        )}
      </div>
      <div className="desplazable">
        <table className="tabla">
          <thead><tr><th>Versión</th><th>Qué cambió</th><th>2023-2026</th>
            <th>Últimos 24 meses</th><th>2016-2026</th><th>Veredicto</th>
            {W.fin && VENTANAS.map((k) => <th key={k} style={{ borderLeft: k === "1a" ? "2px solid var(--borde, #334)" : undefined }}>{ETIQ[k]}</th>)}</tr></thead>
          <tbody>
            <tr><td><strong>SPY</strong></td><td className="nota">Referencia a batir</td>
              {celda(r.validacion, null)}{celda(r["24m"], null)}{celda(r.largo, null)}<td />
              {W.fin && VENTANAS.map((k) => <td key={k}>{W.spy[k]?.cagr}%<span className="nota"> / {W.spy[k]?.dd}%</span></td>)}</tr>
            {lista.map((v) => (
              <tr key={v.version}>
                <td><strong>v{v.version}</strong><div className="nota">{v.fecha}</div></td>
                <td><strong>{v.nombre}</strong><div className="nota">{v.cambios}</div>
                  <div className="nota">Costes: {v.costes}</div></td>
                {celda(v.validacion, r.validacion)}{celda(v["24m"], r["24m"])}{celda(v.largo, r.largo)}
                <td className="nota">{v.veredicto}</td>
                {W.fin && VENTANAS.map((k) => (
                  <Fragment key={k}>{celda(W.versiones[v.version]?.[k] ?? null, W.spy[k] ?? null)}</Fragment>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

const ESTADOS = ["todas", "activa", "sombra", "pendiente", "descartada"];

export function VistaFuentes() {
  const [filtro, setFiltro] = useState("todas");
  const [abierta, setAbierta] = useState<string | null>(null);
  const lista = F.fuentes.filter((f) => filtro === "todas" || f.estado === filtro);
  const color = (e: string) => (e === "activa" ? "positivo" : e === "descartada" ? "negativo" : "");
  return (
    <section className="seccion" style={{ marginTop: 0 }}>
      <div className="seccion-cabecera">
        <span className="epigrafe">Registro</span>
        <h2 className="seccion-titulo">Fuentes y repositorios</h2>
        <p className="nota">{F.nota}</p>
      </div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
        {ESTADOS.map((e) => (
          <button key={e} className={`menu-item ${filtro === e ? "menu-item--activo" : ""}`}
            onClick={() => setFiltro(e)}>
            {e} ({e === "todas" ? F.fuentes.length : F.fuentes.filter((f) => f.estado === e).length})
          </button>
        ))}
      </div>
      <div className="desplazable">
        <table className="tabla">
          <thead><tr><th>Fuente</th><th>Enlace</th><th>Tipo</th><th>Estado</th><th>Peso</th></tr></thead>
          <tbody>
            {lista.map((f) => {
              const ayuda = `QUÉ APORTA: ${f.aporta ?? "—"}\n\nMOTIVO: ${f.motivo}`;
              const abiertaEsta = abierta === f.nombre;
              return (
                <Fragment key={f.nombre}>
                  <tr title={ayuda} style={{ cursor: "pointer" }}
                    onClick={() => setAbierta(abiertaEsta ? null : f.nombre)}>
                    <td><strong>{f.nombre}</strong>
                      <div className="nota" style={{ fontSize: 12 }}>Propuesta por {f.origen}</div></td>
                    <td>{f.url
                      ? <a href={f.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>
                          {new URL(f.url).hostname.replace("www.", "")}</a>
                      : <span className="nota">—</span>}</td>
                    <td>{f.tipo}</td>
                    <td><span className={color(f.estado)}>{f.estado}</span></td>
                    <td>{f.peso ?? "—"}</td>
                  </tr>
                  {abiertaEsta && (
                    <tr>
                      <td colSpan={5}>
                        <p className="nota"><strong>Qué aporta:</strong> {f.aporta ?? "—"}</p>
                        <p className="nota" style={{ marginTop: 6 }}>
                          <strong>Por qué está {f.estado === "activa" ? "activa" : `en estado «${f.estado}»`}:</strong> {f.motivo}</p>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
