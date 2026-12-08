"use client";

import { useState } from "react";
import ver from "../public/data/versiones.json";
import fu from "../public/data/fuentes.json";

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
type Fuente = { nombre: string; tipo: string; estado: string; motivo: string; origen: string; url: string | null };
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
      </div>
      <div className="desplazable">
        <table className="tabla">
          <thead><tr><th>Versión</th><th>Qué cambió</th><th>2023-2026</th>
            <th>Últimos 24 meses</th><th>2016-2026</th><th>Veredicto</th></tr></thead>
          <tbody>
            <tr><td><strong>SPY</strong></td><td className="nota">Referencia a batir</td>
              {celda(r.validacion, null)}{celda(r["24m"], null)}{celda(r.largo, null)}<td /></tr>
            {lista.map((v) => (
              <tr key={v.version}>
                <td><strong>v{v.version}</strong><div className="nota">{v.fecha}</div></td>
                <td><strong>{v.nombre}</strong><div className="nota">{v.cambios}</div>
                  <div className="nota">Costes: {v.costes}</div></td>
                {celda(v.validacion, r.validacion)}{celda(v["24m"], r["24m"])}{celda(v.largo, r.largo)}
                <td className="nota">{v.veredicto}</td>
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
  const lista = F.fuentes.filter((f) => filtro === "todas" || f.estado === filtro);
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
          <thead><tr><th>Fuente</th><th>Tipo</th><th>Estado</th><th>Motivo</th><th>Propuesta por</th></tr></thead>
          <tbody>
            {lista.map((f) => (
              <tr key={f.nombre}>
                <td>{f.url ? <a href={f.url} target="_blank" rel="noreferrer">{f.nombre}</a> : f.nombre}</td>
                <td>{f.tipo}</td>
                <td><span className={f.estado === "activa" ? "positivo" : f.estado === "descartada" ? "negativo" : ""}>
                  {f.estado}</span></td>
                <td className="nota">{f.motivo}</td>
                <td>{f.origen}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
