"use client";

import { Termino as T } from "./glosario";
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
  fin: string | null; datos_hasta?: string | null; "cobertura_%"?: number | null; generado?: string | null; spy: Record<string, M>; versiones: Record<string, Record<string, M>>;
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
  const [abierta, setAbierta] = useState<string | null>(null);
  const r = V.referencia;
  const lista = [...V.versiones].reverse();
  const hayW = !!W.fin;
  return (
    <section className="seccion" style={{ marginTop: 0 }}>
      <div className="seccion-cabecera">
        <span className="epigrafe">Historial</span>
        <h2 className="seccion-titulo">Versiones del modelo</h2>
        <p className="nota">Cada versión recalculada con los datos actuales (incluidas las empresas
          deslistadas) en los últimos 1, 2, 5 y 10 años, frente al SPY:
          <T id="cagr">rentabilidad anual</T> / <T id="caida">caída máxima</T>, y debajo la diferencia con el <T id="spy">SPY</T>. Pulsa una versión
          para ver qué cambia y su veredicto.</p>
        {hayW && (
          <p style={{ marginTop: 8 }}>
            <span className="pastilla pastilla--azul pastilla--sin-punto">
              Datos hasta: {W.datos_hasta ?? W.fin}
            </span>
            {W["cobertura_%"] != null && (
              <span className="nota" style={{ marginLeft: 10 }}>
                Cobertura de precios: {W["cobertura_%"]!.toLocaleString("es-ES")} % de los valores.
              </span>
            )}
            <span className="nota" style={{ marginLeft: 10 }}>Se recalcula el día 1 de cada mes.</span>
          </p>
        )}
        <p className="nota">Los últimos 1 y 2 años son datos que ninguna versión usó para elegir su
          configuración. Los de 5 y 10 años incluyen el periodo de diseño (2016-2022), así que ahí
          los modelos parten con ventaja (<T id="sobreajuste">riesgo de sobreajuste</T>). Criterio para darlo por bueno: ganar más que el SPY con
          menos caída.</p>
      </div>
      <div className="desplazable">
        <table className="tabla">
          <thead><tr><th>Versión</th><th>Título</th>
            {VENTANAS.map((k) => <th key={k}>{ETIQ[k]}</th>)}</tr></thead>
          <tbody>
            <tr><td><strong>SPY</strong></td><td className="nota">Referencia a batir</td>
              {VENTANAS.map((k) => (
                <td key={k}>{hayW && W.spy[k] ? <>{W.spy[k]!.cagr}%<span className="nota"> / {W.spy[k]!.dd}%</span></> : "—"}</td>
              ))}</tr>
            {lista.map((v) => {
              const abiertaEsta = abierta === v.version;
              return (
                <Fragment key={v.version}>
                  <tr style={{ cursor: "pointer" }} onClick={() => setAbierta(abiertaEsta ? null : v.version)}
                    title="Pulsa para ver el detalle">
                    <td><strong>v{v.version}</strong><div className="nota">{v.fecha}</div></td>
                    <td><strong>{v.nombre}</strong>
                      <div className="nota" style={{ fontSize: 12 }}>{abiertaEsta ? "▲ ocultar detalle" : "▼ ver detalle"}</div></td>
                    {VENTANAS.map((k) => (
                      <Fragment key={k}>{celda(W.versiones[v.version]?.[k] ?? null, W.spy[k] ?? null)}</Fragment>
                    ))}
                  </tr>
                  {abiertaEsta && (
                    <tr>
                      <td colSpan={2 + VENTANAS.length}>
                        <p className="nota"><strong>Qué cambia:</strong> {v.cambios}</p>
                        <p className="nota" style={{ marginTop: 6 }}><strong>Costes:</strong> {v.costes}</p>
                        <p className="nota" style={{ marginTop: 6 }}><strong>Veredicto:</strong> {v.veredicto}</p>
                        <p className="nota" style={{ marginTop: 6 }}><strong>Resultado cuando se probó</strong>
                          {" "}(con los datos de ese momento):
                          {" "}2023-2026 {v.validacion?.cagr ?? "—"}% / {v.validacion?.dd ?? "—"}% (SPY {r.validacion?.cagr}% / {r.validacion?.dd}%) ·
                          {" "}últimos 24 meses {v["24m"]?.cagr ?? "—"}% / {v["24m"]?.dd ?? "—"}% (SPY {r["24m"]?.cagr}% / {r["24m"]?.dd}%) ·
                          {" "}2016-2026 {v.largo?.cagr ?? "—"}% / {v.largo?.dd ?? "—"}% (SPY {r.largo?.cagr}% / {r.largo?.dd}%)</p>
                        {!W.versiones[v.version] && hayW && (
                          <p className="nota" style={{ marginTop: 6 }}>Esta versión no se puede recalcular igual
                            con el código actual (usaba otros pesos de partida).</p>
                        )}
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
                    <td><T id={f.estado === "activa" ? "activa" : f.estado === "sombra" ? "sombra" : f.estado === "descartada" ? "descartada" : "-"}><span className={color(f.estado)}>{f.estado}</span></T></td>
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
