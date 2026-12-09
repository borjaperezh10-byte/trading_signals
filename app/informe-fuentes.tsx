"use client";

import { useEffect, useState } from "react";
import { Termino as T } from "./glosario";

/* Informe trimestral de fuentes (engine, cada trimestre). Se pide en el
   navegador porque el archivo no existe hasta el primer informe. */

type Fila = {
  fuente: string; nombre: string; estado: string; ic20_acumulado: number | null; t20: number | null;
  ic60_acumulado: number | null; ic20_trimestre: number | null; ic60_trimestre: number | null;
  meses_con_datos: number; meses_positivos_ultimos_6: number | null; veredicto: string;
};
type Informe = { generado?: string; fecha?: string; resumen?: string; fuentes: Fila[] };

const n3 = (v: number | null) => (v == null ? "—" : v.toLocaleString("es-ES", { maximumFractionDigits: 3 }));
const cls = (v: number | null) => (v == null ? "nota" : v >= 0 ? "positivo" : "negativo");

export default function InformeFuentes() {
  const [inf, setInf] = useState<Informe | null>(null);
  useEffect(() => {
    fetch("/data/informe_fuentes.json", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null)).then(setInf).catch(() => setInf(null));
  }, []);

  return (
    <section className="seccion" style={{ marginTop: 0 }}>
      <div className="seccion-cabecera">
        <span className="epigrafe">Informe trimestral</span>
        <h2 className="seccion-titulo">¿Qué fuentes están acertando de verdad?</h2>
        <p className="nota">Cada trimestre se mide, con datos reales posteriores a cada señal, cuánto
          acierta cada <T id="fuente">fuente</T> (<T id="activa">activas</T> y en{" "}
          <T id="sombra">sombra</T>) a 20 y 60 sesiones.</p>
      </div>
      {!inf || !inf.fuentes?.length ? (
        <p className="nota">El primer informe se publicará el 4 de enero de 2027.</p>
      ) : (
        <>
          {inf.resumen && <div className="aviso" style={{ marginBottom: 14 }}><strong>Resumen{inf.fecha ? ` (${inf.fecha})` : ""}:</strong> {inf.resumen}</div>}
          <div className="desplazable">
            <table className="tabla">
              <thead><tr><th>Fuente</th><th>Estado</th><th><T id="ic">IC</T> 20 ses.</th><th><T id="t">t</T></th>
                <th>IC 60 ses.</th><th>Último trimestre (20 / 60)</th><th>Meses buenos de 6</th><th>Veredicto</th></tr></thead>
              <tbody>
                {inf.fuentes.map((f) => (
                  <tr key={f.fuente}>
                    <td>{f.nombre}<div className="nota" style={{ fontSize: 12 }}>{f.meses_con_datos} meses con datos</div></td>
                    <td><T id={f.estado}><span className={`pastilla ${f.estado === "activa" ? "pastilla--verde" : "pastilla--gris"}`}>{f.estado}</span></T></td>
                    <td className={cls(f.ic20_acumulado)}>{n3(f.ic20_acumulado)}</td>
                    <td>{n3(f.t20)}</td>
                    <td className={cls(f.ic60_acumulado)}>{n3(f.ic60_acumulado)}</td>
                    <td><span className={cls(f.ic20_trimestre)}>{n3(f.ic20_trimestre)}</span> / <span className={cls(f.ic60_trimestre)}>{n3(f.ic60_trimestre)}</span></td>
                    <td>{f.meses_positivos_ultimos_6 ?? "—"}</td>
                    <td style={{ whiteSpace: "normal", minWidth: 200, fontSize: 13 }}>{f.veredicto}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
