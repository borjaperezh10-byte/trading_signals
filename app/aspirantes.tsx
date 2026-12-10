"use client";

import { useEffect, useState } from "react";
import { Termino as T } from "./glosario";
import fuentesJson from "../public/data/fuentes.json";

/* Laboratorio > Aspirantes y alarmas. Lee public/data/aspirantes.json, que
   escribe engine/aspirantes.py cada noche despues de la v4.3. Se pide en el
   navegador porque el archivo no existe hasta la primera noche. */

type Hist = { fecha: string; equity: number; spy: number };
type Asp = {
  config: { nombre: string; motivo: string };
  inicio: string; equity: number; rentabilidad: number; rentabilidad_spy: number;
  caida_maxima: number; posiciones: Record<string, number>; pesos_objetivo?: Record<string, number>;
  historico: Hist[]; sha256: string;
};
type IC = { meses: number; serie: Record<string, number>; media: number | null; t: number | null;
            alarma: boolean; racha_bajo_umbral: number };
type Datos = {
  registrado: string; congelados_hasta: string; ensayos_tras_registro: number; regla_junio: string;
  alarma_ic: { umbral: number; meses_seguidos: number };
  aspirantes: Record<string, Asp>;
  v43_desde_inicio?: { inicio: string; rentabilidad: number; caida_maxima: number };
  ic_vivo_20s: Record<string, IC>;
  fecha_datos?: string;
};
type Fuente = { nombre: string; url?: string; estado: string; aporta?: string; motivo?: string; origen?: string };

const pct = (v: number | null | undefined) =>
  v == null ? "—" : `${v > 0 ? "+" : ""}${v.toLocaleString("es-ES", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} %`;
const n3 = (v: number | null | undefined) =>
  v == null ? "—" : v.toLocaleString("es-ES", { minimumFractionDigits: 3, maximumFractionDigits: 3 });
const cls = (v: number | null | undefined) => (v == null ? "nota" : v >= 0 ? "positivo" : "negativo");
const fechaCorta = (iso?: string) =>
  iso ? new Date(iso + "T12:00:00Z").toLocaleDateString("es-ES", { day: "numeric", month: "short", year: "numeric" }) : "—";

const NOMBRES: Record<string, string> = { v43: "v4.3 (la oficial)", v43_sin_calidad: "v4.3 sin Calidad", v42: "v4.2" };

export default function VistaAspirantes() {
  const [d, setD] = useState<Datos | null>(null);
  const [cargado, setCargado] = useState(false);
  useEffect(() => {
    fetch("/data/aspirantes.json", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null)).then(setD).catch(() => setD(null))
      .finally(() => setCargado(true));
  }, []);

  const asp = d ? Object.entries(d.aspirantes) : [];
  const v43 = d?.v43_desde_inicio;
  const ic43 = d?.ic_vivo_20s?.v43;
  const umbral = d?.alarma_ic?.umbral ?? -0.05;
  const umbralTxt = umbral.toLocaleString("es-ES").replace("-", "−");
  const mesesAlarma = d?.alarma_ic?.meses_seguidos ?? 3;
  const meses = Array.from(new Set(Object.values(d?.ic_vivo_20s ?? {}).flatMap((x) => Object.keys(x.serie)))).sort();

  const fuentes = (fuentesJson as unknown as Fuente[] | { fuentes: Fuente[] });
  const lista: Fuente[] = Array.isArray(fuentes) ? fuentes : fuentes.fuentes ?? [];
  const semanales = lista.filter((f) => (f.origen ?? "").toLowerCase().startsWith("búsqueda semanal"));
  const mesActual = new Date().toISOString().slice(0, 7);
  const esteMes = semanales.filter((f) => (f.origen ?? "").includes(mesActual)).length;

  return (
    <>
      {/* ---------- KPIs ---------- */}
      <div className="kpis">
        <div className="kpi">
          <span className="kpi-titulo"><T id="aspirante">Modelos aspirantes</T></span>
          <div className="kpi-cifra">2</div>
          <div className="kpi-sub">congelados desde el {fechaCorta(d?.registrado ?? "2026-12-10")}</div>
        </div>
        <div className="kpi">
          <span className="kpi-titulo"><T id="ic">IC del ranking completo</T></span>
          <div className={`kpi-cifra ${cls(ic43?.media)}`}>{n3(ic43?.media)}</div>
          <div className="kpi-sub">{ic43?.meses ? `${ic43.meses} ${ic43.meses === 1 ? "mes" : "meses"} medidos` : "primer dato a principios de enero"}</div>
        </div>
        <div className="kpi">
          <span className="kpi-titulo">Alarma del IC</span>
          <div className="kpi-cifra" style={{ fontSize: 22 }}>
            {ic43?.alarma
              ? <span className="pastilla pastilla--rojo">Activada</span>
              : <span className="pastilla pastilla--verde">Sin alarma</span>}
          </div>
          <div className="kpi-sub">si baja de {umbralTxt} {mesesAlarma} meses seguidos</div>
        </div>
        <div className="kpi">
          <span className="kpi-titulo"><T id="ensayo">Ensayos contados</T></span>
          <div className="kpi-cifra">{d?.ensayos_tras_registro ?? 365}</div>
          <div className="kpi-sub">para corregir la suerte en el <T id="dsr">Sharpe deflactado</T></div>
        </div>
      </div>

      {/* ---------- Aspirantes ---------- */}
      <section className="seccion">
        <div className="seccion-cabecera">
          <span className="epigrafe">Modelos aspirantes</span>
          <h2 className="seccion-titulo">¿Hay un modelo mejor que la v4.3?</h2>
          <p className="nota">Dos variantes corren en vivo desde el mismo día, cada una con su{" "}
            <T id="cartera_fantasma">cartera ficticia</T> de 5.000 €, los mismos costes y las mismas reglas.
            Quedaron fijadas antes de ver ningún dato, así que no se puede elegir después la que salió mejor
            por suerte. No cambian la v4.3.</p>
        </div>
        {cargado && !asp.length ? (
          <p className="nota">Empiezan con el cierre del 10 de diciembre de 2026. Los datos aparecerán aquí a partir de esa noche.</p>
        ) : (
          <div className="desplazable">
            <table className="tabla">
              <thead><tr><th>Modelo</th><th>Qué cambia</th><th>Desde</th><th>Rentabilidad</th>
                <th><T id="caida">Caída máxima</T></th><th><T id="ic">IC</T> medio</th><th>Cartera</th></tr></thead>
              <tbody>
                <tr>
                  <td><strong>{NOMBRES.v43}</strong></td>
                  <td style={{ whiteSpace: "normal", minWidth: 220, fontSize: 13 }}>Referencia: 4 fuentes al 25 %, reparto por volatilidad.</td>
                  <td>{fechaCorta(v43?.inicio)}</td>
                  <td className={cls(v43?.rentabilidad)}>{pct(v43?.rentabilidad)}</td>
                  <td className="negativo">{pct(v43?.caida_maxima)}</td>
                  <td className={cls(ic43?.media)}>{n3(ic43?.media)}</td>
                  <td className="nota" style={{ fontSize: 12 }}>en Hoy y Ranking</td>
                </tr>
                {asp.map(([k, a]) => {
                  const ic = d?.ic_vivo_20s?.[k];
                  return (
                    <tr key={k}>
                      <td><strong>{a.config.nombre}</strong>
                        <div className="nota" style={{ fontSize: 11 }} title={a.sha256}>sello {a.sha256.slice(0, 10)}…</div></td>
                      <td style={{ whiteSpace: "normal", minWidth: 220, fontSize: 13 }}>{a.config.motivo}</td>
                      <td>{fechaCorta(a.inicio)}</td>
                      <td className={cls(a.rentabilidad)}>{pct(a.rentabilidad)}</td>
                      <td className="negativo">{pct(a.caida_maxima)}</td>
                      <td className={cls(ic?.media)}>{n3(ic?.media)}</td>
                      <td style={{ whiteSpace: "normal", minWidth: 180, fontSize: 12 }}>{Object.keys(a.posiciones).sort().join(", ")}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <div className="aviso" style={{ marginTop: 14 }}>
          <strong>Regla de junio de 2027 (fijada hoy):</strong> sigue la v4.3 salvo que un aspirante, medido
          desde el mismo día, gane al menos 3 puntos más, no caiga más y tenga mejor IC medio en vivo. Seis
          meses dan poca seguridad estadística, así que los aspirantes seguirán corriendo después para
          compararlos con más datos hacia diciembre de 2027.
        </div>
      </section>

      {/* ---------- IC en vivo ---------- */}
      <section className="seccion">
        <div className="seccion-cabecera">
          <span className="epigrafe">Señal temprana</span>
          <h2 className="seccion-titulo">¿Acierta el orden del ranking completo?</h2>
          <p className="nota">Cada mes se compara el orden de las ~500 acciones según su nota con lo que hicieron
            en las 20 <T id="sesion">sesiones</T> siguientes. Usa mucha más información que los 10 valores de
            la cartera, así que avisa antes. Con 6 meses el margen de error del IC medio es de unos ±0,035:
            sirve para detectar que el modelo está roto, no para demostrar que funciona.</p>
        </div>
        {!meses.length ? (
          <p className="nota">El primer IC se podrá calcular a principios de enero de 2027, 20 sesiones después de la foto de diciembre.</p>
        ) : (
          <div className="desplazable">
            <table className="tabla">
              <thead><tr><th>Modelo</th>{meses.map((m) => <th key={m}>{m}</th>)}<th>Media</th><th><T id="t">t</T></th></tr></thead>
              <tbody>
                {Object.entries(d?.ic_vivo_20s ?? {}).map(([k, ic]) => (
                  <tr key={k}>
                    <td>{NOMBRES[k] ?? k}</td>
                    {meses.map((m) => {
                      const v = ic.serie[m];
                      return <td key={m} className={cls(v)} style={v != null && v < umbral ? { fontWeight: 700 } : undefined}>{n3(v)}</td>;
                    })}
                    <td className={cls(ic.media)}>{n3(ic.media)}</td>
                    <td>{ic.t == null ? "—" : ic.t.toLocaleString("es-ES")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="nota" style={{ marginTop: 10 }}>La alarma salta si el IC de la v4.3 queda por debajo de {umbralTxt}{" "}
          {mesesAlarma} meses seguidos. Si el modelo no sirviera para nada, eso pasaría por azar solo un 2 % de las
          veces. Si salta, se adelanta la revisión.</p>
      </section>

      {/* ---------- Búsqueda semanal ---------- */}
      <section className="seccion">
        <div className="seccion-cabecera">
          <span className="epigrafe">Búsqueda semanal</span>
          <h2 className="seccion-titulo">Fuentes nuevas en estudio</h2>
          <p className="nota">Cada lunes se revisan estudios recientes. Solo entra una fuente, siempre en{" "}
            <T id="sombra">sombra</T>, si cumple todo esto:</p>
        </div>
        <ul className="nota" style={{ margin: "0 0 12px 18px", lineHeight: 1.7 }}>
          <li>Está publicada en un estudio serio o replicada por otros investigadores.</li>
          <li>Sigue funcionando después de publicarse y en empresas grandes, no solo en pequeñas.</li>
          <li>Sus datos son gratuitos y tienen fecha real de publicación.</li>
          <li>No repite lo que ya miden otras fuentes.</li>
          <li>Como máximo entran 2 al mes. Cada una cuenta como ensayo, y para pasar a activa tiene que superar una corrección por comparaciones múltiples.</li>
        </ul>
        <p className="nota">Este mes: {esteMes} de 2 fuentes nuevas.</p>
        {!semanales.length ? (
          <p className="nota">Todavía no ha entrado ninguna. La primera revisión es el lunes 14 de diciembre de 2026.</p>
        ) : (
          <div className="desplazable">
            <table className="tabla">
              <thead><tr><th>Fuente</th><th>Entró</th><th>Estado</th><th>Qué aporta</th></tr></thead>
              <tbody>
                {semanales.map((f) => (
                  <tr key={f.nombre}>
                    <td>{f.url ? <a href={f.url} target="_blank" rel="noreferrer">{f.nombre}</a> : f.nombre}</td>
                    <td>{(f.origen ?? "").replace(/búsqueda semanal\s*/i, "")}</td>
                    <td><span className={`pastilla ${f.estado === "activa" ? "pastilla--verde" : f.estado === "descartada" ? "pastilla--rojo" : "pastilla--gris"}`}>{f.estado}</span></td>
                    <td style={{ whiteSpace: "normal", minWidth: 220, fontSize: 13 }}>{f.aporta ?? f.motivo ?? ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
