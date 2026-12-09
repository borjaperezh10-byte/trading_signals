"use client";

import cal from "../public/data/calendario.json";
import { Termino as T } from "./glosario";

/* Radar macro de Polymarket (fuente en sombra, solo contexto). Lee el bloque
   polymarket_macro de calendario.json que genera engine/calendario.py. */

type Opcion = { opcion: string; prob: number; delta_24h_pp: number | null; slug?: string };
type Evento = {
  categoria: string; evento: string; slug?: string; cierre?: string; volumen_24h?: number;
  multiple?: boolean; favorito?: Opcion; mas_movida?: Opcion; shock?: boolean;
  sectores_sensibles?: string[]; valores_cartera_afectados?: string[];
};
const P = (cal as unknown as {
  polymarket_macro?: { actualizado?: string; fecha?: string; desfasado?: boolean; nota?: string;
    eventos: Evento[]; shocks: Evento[] };
}).polymarket_macro;

const CATEGORIAS: [string, string][] = [
  ["fed_tipos", "Fed y tipos de interés"],
  ["inflacion_pib", "Inflación y crecimiento"],
  ["aranceles_comercio", "Aranceles y comercio"],
];

const pp = (v: number | null | undefined) =>
  v == null ? "—" : `${v > 0 ? "+" : ""}${v.toLocaleString("es-ES", { maximumFractionDigits: 1 })} pts`;
const pr = (v: number) => `${v.toLocaleString("es-ES", { maximumFractionDigits: 1 })} %`;

function Tarjeta({ e }: { e: Evento }) {
  const f = e.favorito;
  const m = e.mas_movida;
  const otraMovida = m && f && m.opcion !== f.opcion && Math.abs(m.delta_24h_pp ?? 0) >= 1;
  const afectados = e.valores_cartera_afectados ?? [];
  return (
    <div className="panel" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 8, alignItems: "flex-start" }}>
        <span style={{ fontWeight: 600, fontSize: 14 }}>
          {e.slug ? <a href={`https://polymarket.com/event/${e.slug}`} target="_blank" rel="noreferrer"
                       style={{ color: "inherit" }}>{e.evento}</a> : e.evento}
        </span>
        {e.shock && <T id="shock"><span className="pastilla pastilla--rojo">Shock</span></T>}
      </div>
      {f && (
        <div>
          <div className="nota" style={{ fontSize: 12 }}>Lo más probable</div>
          <div style={{ fontWeight: 600 }}>{e.multiple ? f.opcion : "Sí"}</div>
          <div style={{ display: "flex", alignItems: "baseline", gap: 8, marginTop: 2 }}>
            <span style={{ fontSize: 22, fontWeight: 700 }}>{pr(f.prob)}</span>
            <span className={`variacion ${(f.delta_24h_pp ?? 0) >= 0 ? "positivo" : "negativo"}`}>
              {pp(f.delta_24h_pp)} en 24 h
            </span>
          </div>
        </div>
      )}
      {otraMovida && (
        <p className="nota">Lo que más se ha movido: {m!.opcion} ({pr(m!.prob)}, {pp(m!.delta_24h_pp)})</p>
      )}
      {afectados.length > 0 && (
        <T id="-" texto={`Valores de la cartera del modelo de los sectores más sensibles a este tema: ${afectados.join(", ")}.`}>
          <span className="pastilla pastilla--ambar" style={{ alignSelf: "flex-start" }}>
            Afecta a {afectados.length} {afectados.length === 1 ? "valor" : "valores"} de la cartera
          </span>
        </T>
      )}
    </div>
  );
}

export default function RadarMacro() {
  if (!P || !P.eventos?.length) {
    return (
      <section className="seccion">
        <span className="caja-titulo">Radar <T id="polymarket">Polymarket</T></span>
        <p className="nota" style={{ marginTop: 8 }}>
          Aquí aparecerán las probabilidades de los mercados de predicción sobre la Fed, inflación y
          aranceles tras la próxima ejecución.
        </p>
      </section>
    );
  }
  return (
    <section className="seccion">
      <div className="seccion-cabecera">
        <span className="epigrafe">Contexto macro · fuente en sombra</span>
        <h2 className="seccion-titulo">Radar <T id="polymarket">Polymarket</T></h2>
        <p className="nota">Qué probabilidad da el dinero apostado a lo que hará la Fed, la inflación o
          los aranceles, y cuánto ha cambiado en 24 horas. Solo contexto: no cambia la cartera.
          {P.fecha ? ` Datos del ${P.fecha}.` : ""}</p>
      </div>
      {P.desfasado && (
        <div className="aviso" style={{ marginBottom: 12 }}>
          <strong>Datos atrasados.</strong> El radar no se ha podido actualizar hoy.
        </div>
      )}
      {P.shocks?.length > 0 && (
        <div className="aviso aviso--rojo" style={{ marginBottom: 12 }}>
          <strong>Saltos de hoy:</strong>{" "}
          {P.shocks.map((s) => `${s.evento} (${pp(s.mas_movida?.delta_24h_pp)})`).join(" · ")}
        </div>
      )}
      {CATEGORIAS.map(([k, et]) => {
        const lista = P.eventos.filter((e) => e.categoria === k);
        if (!lista.length) return null;
        return (
          <div key={k} style={{ marginTop: 14 }}>
            <div className="detalle-bloque-titulo" style={{ marginBottom: 10 }}>{et}</div>
            <div className="duo">{lista.map((e) => <Tarjeta key={e.slug ?? e.evento} e={e} />)}</div>
          </div>
        );
      })}
    </section>
  );
}
