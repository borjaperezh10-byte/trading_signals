"use client";

import plan from "../public/data/plan_junio_2027.json";
import { Termino as T } from "./glosario";

/* Pestaña Plan junio 2027: hoja de ruta para pasar a dinero real.
   Lee public/data/plan_junio_2027.json, que el motor recalcula cada noche. */

type Estado = { ok: boolean | null; texto: string; valor?: number | null; objetivo?: number };
const P = plan as unknown as {
  titulo: string; fecha_decision: string; congelada_desde?: string; capital_eur?: number; broker?: string;
  resumen: string;
  requisitos: { id: string; titulo: string; detalle: string }[];
  metricas: { id: string; metrica: string; go: string; referencia: string; no_go: string }[];
  fricciones: { titulo: string; detalle: string }[];
  escenarios: { id: string; titulo: string; condicion: string; accion: string }[];
  notas: string[];
  estado?: Record<string, Estado>;
  estado_actualizado?: string;
};

function Pildora({ e, enCurso }: { e?: Estado; enCurso?: boolean }) {
  if (!e || e.ok === null || e.ok === undefined)
    return <span className="pastilla pastilla--gris">Pendiente</span>;
  if (enCurso) return <span className="pastilla pastilla--ambar">En curso</span>;
  return e.ok ? <span className="pastilla pastilla--verde">Cumple</span>
    : <span className="pastilla pastilla--rojo">No cumple</span>;
}

const COLOR_ESC: Record<string, string> = { A: "pastilla--verde", B: "pastilla--ambar", C: "pastilla--rojo" };

export default function VistaPlan() {
  const decision = new Date(P.fecha_decision + "T12:00:00");
  const dias = Math.max(0, Math.ceil((decision.getTime() - Date.now()) / 86400000));
  const reb = P.estado?.rebalanceos;
  const hechos = reb?.valor ?? 0, objetivo = reb?.objetivo ?? 6;
  const rebEnCurso = !!reb && hechos < objetivo;
  const fechaLarga = decision.toLocaleDateString("es-ES", { day: "numeric", month: "long", year: "numeric" });

  return (
    <>
      <div className="kpis">
        <div className="kpi">
          <span className="kpi-titulo">Decisión sobre dinero real</span>
          <div className="kpi-cifra">{dias} días</div>
          <div className="kpi-sub">hasta el {fechaLarga}</div>
        </div>
        <div className="kpi">
          <span className="kpi-titulo"><T id="rebalanceo">Rebalanceos en vivo</T></span>
          <div className="kpi-cifra">{hechos} de {objetivo}</div>
          <div className="barra-nota" style={{ width: "100%", height: 8, marginTop: 10 }}>
            <span style={{ width: `${(100 * hechos) / objetivo}%`, background: "var(--ambar)" }} />
          </div>
        </div>
        <div className="kpi">
          <span className="kpi-titulo">Capital previsto</span>
          <div className="kpi-cifra">{(P.capital_eur ?? 5000).toLocaleString("es-ES", { useGrouping: "always" })} €</div>
          <div className="kpi-sub">en {P.broker ?? "Interactive Brokers"}, solo si se da luz verde</div>
        </div>
        <div className="kpi">
          <span className="kpi-titulo">Modelo congelado</span>
          <div className="kpi-cifra" style={{ fontSize: 22 }}>v4.3</div>
          <div className="kpi-sub">{P.congelada_desde ? `desde el ${P.congelada_desde}` : ""} · si se toca, la cuenta vuelve a cero</div>
        </div>
      </div>

      <section className="seccion">
        <div className="seccion-cabecera">
          <span className="epigrafe">Hoja de ruta</span>
          <h2 className="seccion-titulo">{P.titulo}</h2>
          <p className="nota">{P.resumen}</p>
          {P.estado_actualizado && (
            <p className="nota" style={{ fontSize: 12, marginTop: 6 }}>
              Estado recalculado el {new Date(P.estado_actualizado).toLocaleString("es-ES", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })}.
            </p>
          )}
        </div>
      </section>

      <section className="seccion">
        <div className="caja-cabecera"><span className="caja-titulo">Requisitos previos</span></div>
        <div className="desplazable">
          <table className="tabla">
            <thead><tr><th>Requisito</th><th>Situación hoy</th><th>Estado</th></tr></thead>
            <tbody>
              {P.requisitos.map((r) => {
                const e = P.estado?.[r.id];
                return (
                  <tr key={r.id}>
                    <td style={{ whiteSpace: "normal", minWidth: 260 }}>
                      <T id="-" texto={r.detalle}><strong>{r.titulo}</strong></T>
                    </td>
                    <td style={{ whiteSpace: "normal", color: "var(--texto-medio)", fontSize: 13 }}>{e?.texto ?? "—"}</td>
                    <td><Pildora e={e} enCurso={r.id === "rebalanceos" && rebEnCurso} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="seccion">
        <div className="caja-cabecera"><span className="caja-titulo">Qué tiene que pasar en vivo</span></div>
        <p className="nota" style={{ marginBottom: 12 }}>Hasta que haya al menos 20 sesiones, los resultados son provisionales.</p>
        <div className="desplazable">
          <table className="tabla">
            <thead><tr><th>Métrica</th><th>Para seguir adelante</th><th>Referencia</th><th>Situación hoy</th><th>Estado</th></tr></thead>
            <tbody>
              {P.metricas.map((m) => {
                const e = P.estado?.[m.id];
                return (
                  <tr key={m.id}>
                    <td style={{ whiteSpace: "normal", minWidth: 150 }}>
                      <T id="-" texto={`Si no se cumple: ${m.no_go}`}><strong>{m.metrica}</strong></T>
                    </td>
                    <td style={{ whiteSpace: "normal", fontSize: 13 }}>{m.go}</td>
                    <td style={{ whiteSpace: "normal", fontSize: 13, color: "var(--texto-medio)" }}>{m.referencia}</td>
                    <td style={{ whiteSpace: "normal", fontSize: 13, color: "var(--texto-medio)" }}>{e?.texto ?? "Se mide en los informes trimestrales"}</td>
                    <td><Pildora e={e} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="nota" style={{ marginTop: 10 }}>Pasa el ratón por el nombre de cada métrica para ver qué se haría si no se cumple.</p>
      </section>

      <section className="seccion">
        <div className="caja-cabecera"><span className="caja-titulo">Qué se decidirá en junio</span></div>
        <div className="duo" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))" }}>
          {P.escenarios.map((s) => (
            <div className="panel" key={s.id}>
              <span className={`pastilla ${COLOR_ESC[s.id] ?? "pastilla--gris"}`}>Escenario {s.id}</span>
              <div className="detalle-bloque-titulo" style={{ marginTop: 10 }}>{s.titulo}</div>
              <p className="nota" style={{ marginTop: 6 }}><strong>Si:</strong> {s.condicion}</p>
              <p className="nota" style={{ marginTop: 6 }}><strong>Entonces:</strong> {s.accion}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="seccion">
        <div className="caja-cabecera"><span className="caja-titulo">Costes a vigilar</span></div>
        {P.fricciones.map((f) => (
          <div key={f.titulo} style={{ marginBottom: 12 }}>
            <div className="detalle-bloque-titulo">{f.titulo}</div>
            <p className="nota">{f.detalle}</p>
          </div>
        ))}
        {P.notas.length > 0 && (
          <div style={{ marginTop: 14 }}>
            {P.notas.map((n) => <p className="nota" key={n} style={{ marginTop: 4 }}>· {n}</p>)}
          </div>
        )}
      </section>
    </>
  );
}
