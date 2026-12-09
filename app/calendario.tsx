"use client";

import { Fragment, useState } from "react";
import cal from "../public/data/calendario.json";
import labCal from "../public/data/lab_calendario.json";

/* Pestaña Calendario. Lee calendario.json (engine/calendario.py, cada mañana):
   resultados empresariales, salidas a bolsa y citas macro. Solo informativo. */

type Resultado = {
  ticker: string; nombre: string | null; fecha: string; hora: string | null;
  trimestre: string | null; bpa_estimado: number | null; bpa_real: number | null;
  ingresos_estimados_m: number | null; ingresos_reales_m: number | null;
  en_cartera: boolean; en_ranking: boolean;
  veredicto?: string; motivo?: string; percentil_modelo?: number | null;
  precio_actual?: number | null; precio_objetivo?: number | null; objetivo_rango?: [number, number] | null;
  momento?: { hora_es: string | null; dia_es: string; reaccion: string; evitar_desde: string; compra_desde: string };
  linea_compra?: string | null; linea_evitar?: string | null;
  fiabilidad?: number; fiabilidad_detalle?: { pieza: string; peso: number; valor: number; texto: string }[];
};
type Ipo = {
  fecha: string | null; ticker: string | null; nombre: string | null; bolsa: string | null;
  estado: string; precio_rango: string | null; precio_salida: number | null;
  importe_m: number | null; precio_actual?: number; desde_salida_pct?: number;
  veredicto?: string; motivo?: string; certeza?: string;
};
type Esperada = { nombre: string; certeza: string; detalle: string; cuando: string; fuente: string };
type Medida = { n: number; bate_spy_pct: number; media_vs_spy_pct: number };
type Cita = { fecha: string; evento: string; hora: string };
type Aviso = { ticker: string; fecha: string; dias_habiles: number; en_cartera: boolean };

const C = cal as unknown as {
  actualizado: string | null; ventana_habil: number; resultados: Resultado[];
  ipos: Ipo[]; macro: Cita[]; aviso_cartera: Aviso[];
  ipos_esperadas?: { revisado: string; empresas: Esperada[] };
  acierto_vivo?: { desde: string | null; fotos: number;
    horizontes: Record<string, { por_etiqueta: Record<string, Medida>; por_fiabilidad: Record<string, Medida> }> };
};

type Bloque = { por_etiqueta: Record<string, Medida>; por_fiabilidad: Record<string, Medida> };
const LC = labCal as unknown as {
  n_eventos: number; tramos: Record<string, Record<string, Bloque>>;
  calibracion_fiabilidad: Record<string, { spearman_fiab_vs_resultado: number }>;
};

const hoy = new Date().toISOString().slice(0, 10);

const dia = (s: string) =>
  new Date(s + "T12:00:00").toLocaleDateString("es-ES", {
    weekday: "short", day: "2-digit", month: "short" });

const millones = (m: number | null) =>
  m == null ? "—" : m >= 1000 ? `${(m / 1000).toLocaleString("es-ES", { maximumFractionDigits: 1 })} mil M$`
    : `${m.toLocaleString("es-ES")} M$`;

const esSpac = (n: string | null) => /acquisition|spac/i.test(n ?? "");

function Etiquetas({ x }: { x: Resultado }) {
  return (
    <>
      {x.en_cartera && <span className="etiqueta destacado" style={{ marginLeft: 6 }}>en cartera</span>}
      {!x.en_cartera && x.en_ranking && <span className="etiqueta" style={{ marginLeft: 6 }}>en ranking</span>}
    </>
  );
}

const COLOR: Record<string, string> = {
  "Comprar": "verde", "Comprar tras resultados": "verde", "Vigilar": "azul",
  "Esperar": "ambar", "Esperar a resultados": "ambar", "Evitar": "rojo",
};

function Fiabilidad({ x }: { x: Resultado }) {
  if (x.fiabilidad == null) return <span className="nota">—</span>;
  const color = x.fiabilidad >= 7 ? "verde" : x.fiabilidad >= 5 ? "ambar" : "rojo";
  return (
    <details className="veredicto">
      <summary><span className={`pastilla pastilla--sin-punto pastilla--${color}`}>{x.fiabilidad}/10</span></summary>
      <div className="nota" style={{ marginTop: 6, minWidth: 260, whiteSpace: "normal" }}>
        {(x.fiabilidad_detalle ?? []).map((d) => (
          <div key={d.pieza}>
            <b>{d.pieza}</b>{d.peso ? ` (${d.peso}%)` : ""}: {d.valor > 0 ? `${d.valor}/10` : `${d.valor}`} · {d.texto}
          </div>
        ))}
      </div>
    </details>
  );
}

function Lineas({ x }: { x: Resultado }) {
  if (!x.linea_compra && !x.linea_evitar) return null;
  return (
    <div style={{ fontSize: 11.5, marginTop: 4, lineHeight: 1.4 }}>
      {x.linea_compra && <div className={x.linea_compra.startsWith("Comprar") ? "positivo" : "destacado"}>{x.linea_compra}</div>}
      {x.linea_evitar && <div className="nota">{x.linea_evitar}</div>}
    </div>
  );
}

function Objetivo({ x }: { x: Resultado }) {
  if (!x.precio_objetivo || !x.precio_actual) return <span className="nota">—</span>;
  const pot = (x.precio_objetivo / x.precio_actual - 1) * 100;
  return (
    <>
      {x.precio_objetivo} $
      <div className={pot >= 0 ? "positivo" : "negativo"} style={{ fontSize: 12 }}>
        {pot >= 0 ? "+" : ""}{pot.toFixed(0)}%
      </div>
    </>
  );
}

function Veredicto({ v, m }: { v?: string; m?: string }) {
  if (!v) return <span className="nota">—</span>;
  const p = <span className={`pastilla pastilla--${COLOR[v] ?? "gris"}`}>{v}</span>;
  if (!m) return p;
  return (
    <details className="veredicto">
      <summary>{p}</summary>
      <p className="nota" style={{ marginTop: 6, maxWidth: 420, whiteSpace: "normal" }}>{m}</p>
    </details>
  );
}

function sorpresa(real: number | null, est: number | null) {
  if (real == null || est == null || est === 0) return null;
  return ((real - est) / Math.abs(est)) * 100;
}

export default function VistaCalendario() {
  const [todos, setTodos] = useState(false);
  const [verRegistradas, setVerRegistradas] = useState(false);
  const seguidos = (x: Resultado) => x.en_cartera || x.en_ranking;

  const proximos = C.resultados.filter((x) => x.fecha >= hoy && (todos || seguidos(x)));
  const recientes = C.resultados.filter((x) => x.fecha < hoy && x.bpa_real != null && (todos || seguidos(x)));
  const porDia = proximos.reduce<Record<string, Resultado[]>>((acc, x) => {
    (acc[x.fecha] ||= []).push(x);
    return acc;
  }, {});
  const ipoRecientes = C.ipos.filter((x) => x.estado === "priced" && (x.fecha ?? "") <= hoy).reverse();
  const ipoProximas = C.ipos.filter((x) => x.certeza !== "Registrada en la SEC" && (x.fecha ?? "") > hoy);
  const registradas = C.ipos.filter((x) => x.certeza === "Registrada en la SEC")
    .sort((a, b) => (b.importe_m ?? 0) - (a.importe_m ?? 0));
  const esperadas = C.ipos_esperadas?.empresas ?? [];
  const totalSeguidos = C.resultados.filter((x) => x.fecha >= hoy && seguidos(x)).length;

  if (!C.actualizado) {
    return (
      <section className="seccion" style={{ marginTop: 0 }}>
        <div className="vacio"><p>El calendario se generará en la próxima ejecución diaria.</p></div>
      </section>
    );
  }

  return (
    <>
      <section className="seccion" style={{ marginTop: 0 }}>
        <div className="seccion-cabecera">
          <span className="epigrafe">Agenda</span>
          <h2 className="seccion-titulo">Calendario</h2>
          <p className="nota">
            Cuándo presentan resultados las empresas del S&amp;P 500 y el Nasdaq 100, las salidas
            a bolsa recientes y anunciadas, y las citas que mueven a todo el mercado (Fed,
            inflación, empleo). Se actualiza cada mañana. Solo informativo: no cambia ninguna cartera.
          </p>
        </div>

        {C.aviso_cartera.length > 0 && (
          <div className="aviso" style={{ marginBottom: 20 }}>
            <strong>Resultados en los próximos {C.ventana_habil} días hábiles:</strong>{" "}
            {C.aviso_cartera.map((a, i) => (
              <span key={a.ticker}>
                {i > 0 && ", "}<b>{a.ticker}</b> ({dia(a.fecha)}{a.en_cartera ? ", en cartera" : ""})
              </span>
            ))}
            . El sistema no abre posiciones nuevas en un valor tan cerca de sus resultados,
            porque el precio puede dar un salto fuerte en cualquier dirección.
          </div>
        )}
      </section>

      <section className="seccion" style={{ marginTop: 0 }}>
        <div className="seccion-cabecera" style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 12, flexWrap: "wrap" }}>
          <div>
            <span className="epigrafe">Próximos 60 días</span>
            <h2 className="seccion-titulo">Presentación de resultados</h2>
          </div>
          <button className="ver-mas" onClick={() => setTodos(!todos)}>
            {todos ? `Ver solo los que sigue el sistema (${totalSeguidos})` : "Ver todo el S&P 500 + Nasdaq 100"}
          </button>
        </div>
        <div className="nota" style={{ marginBottom: 14, lineHeight: 1.6 }}>
          <div><b>BPA estimado</b>: beneficio por acción que esperan los analistas para ese trimestre
            (2 $ = creen que ganará 2 $ por cada acción). Si el real sale por encima, el precio suele subir.</div>
          <div><b>Ventas estimadas</b>: ingresos totales que esperan los analistas para el trimestre.</div>
          <div><b>Objetivo analistas</b>: media de los precios objetivo publicados por los analistas y cuánto
            queda hasta él. No es una predicción nuestra y suele ir por detrás del precio.</div>
          <div><b>Fiabilidad</b>: de 1 a 10, lo sólida que es la idea de compra. Púlsala para ver de qué sale.</div>
        </div>
        <details className="ayuda-cal" style={{ marginBottom: 14 }}>
          <summary className="ver-mas">Cómo se decide «¿Qué hacer?» y la fiabilidad</summary>
          <div className="panel" style={{ marginTop: 10 }}>
            <p className="nota">Pulsa cada etiqueta para ver el motivo.</p>
            <p className="nota" style={{ marginTop: 8 }}>
              La etiqueta es lo que opina hoy el modelo de la empresa, no una apuesta a sus resultados:
              comprar semanas antes es normal. Lo que se evita es entrar en los 5 días hábiles previos y el
              día en que el precio reacciona; por eso cada valor muestra «Evitar comprar: del … al …».
              Las horas están en hora de España (la «~» indica hora habitual, no confirmada).<br />
              <b>Comprar</b>: entre los favoritos del modelo y fiabilidad de 6 o más. <b>Vigilar</b>: buena
              nota, pero sin llegar a favorito o con fiabilidad baja. <b>Esperar a resultados</b>: presenta en
              menos de 5 días hábiles (apostar al resultado es casi lanzar una moneda). <b>Evitar</b>: nota
              baja o malos resultados. <b>No destaca</b>: nada a favor ni en contra.</p>
            <p className="nota" style={{ marginTop: 8 }}>
              <b>Fiabilidad (1-10)</b> = nota del modelo (40%) + veces que batió lo esperado en 4 trimestres
              (20%) + recorrido hasta el objetivo de analistas (15%) + acuerdo entre analistas (10%) + lo
              poco que se mueve el día de resultados (15%). Si presenta en menos de 5 días hábiles se restan
              2 puntos. Un dato que falta cuenta algo por debajo de la media.</p>
            <p className="nota" style={{ marginTop: 8 }}>No es una recomendación de inversión: el modelo
              está en prueba con dinero ficticio hasta junio de 2027 y todavía no ha demostrado batir al SPY.</p>
          </div>
        </details>
        {Object.keys(porDia).length === 0 ? (
          <div className="vacio"><p>{todos ? "No hay resultados anunciados en este periodo."
            : "Ningún valor de las carteras ni del ranking presenta resultados en los próximos 60 días."}</p></div>
        ) : (
          <div className="desplazable">
            <table className="tabla">
              <thead><tr><th>Día</th><th>Empresa</th><th>Precio hoy</th><th>Objetivo analistas</th>
                <th>BPA estimado</th><th>Ventas estimadas</th><th>Fiabilidad</th><th>¿Qué hacer?</th></tr></thead>
              <tbody>
                {Object.entries(porDia).flatMap(([f, filas]) =>
                  filas.map((x, i) => (
                    <tr key={`${x.ticker}-${f}`}>
                      <td className="fecha-entrada">{i === 0 ? dia(f) : ""}
                        {x.momento?.hora_es && <div className="nota" style={{ fontSize: 11 }}>
                          {x.momento.hora_es} h España</div>}</td>
                      <td><strong>{x.ticker}</strong><Etiquetas x={x} />
                        {x.nombre && <div className="nota">{x.nombre}</div>}</td>
                      <td>{x.precio_actual != null ? `${x.precio_actual} $` : "—"}</td>
                      <td><Objetivo x={x} /></td>
                      <td>{x.bpa_estimado ?? "—"}</td>
                      <td>{millones(x.ingresos_estimados_m)}</td>
                      <td><Fiabilidad x={x} /></td>
                      <td><Veredicto v={x.veredicto} m={x.motivo} /><Lineas x={x} /></td>
                    </tr>
                  )))}
              </tbody>
            </table>
          </div>
        )}

        {recientes.length > 0 && (
          <div style={{ marginTop: 28 }}>
            <span className="epigrafe">Últimos 7 días · ya publicados</span>
            <div className="desplazable" style={{ marginTop: 10 }}>
              <table className="tabla">
                <thead><tr><th>Día</th><th>Empresa</th><th>BPA real</th><th>Estimado</th>
                  <th>Sorpresa</th><th>Ventas reales</th><th>Fiabilidad</th><th>¿Qué hacer?</th></tr></thead>
                <tbody>
                  {[...recientes].reverse().map((x) => {
                    const s = sorpresa(x.bpa_real, x.bpa_estimado);
                    return (
                      <tr key={`${x.ticker}-${x.fecha}`}>
                        <td className="fecha-entrada">{dia(x.fecha)}</td>
                        <td><strong>{x.ticker}</strong><Etiquetas x={x} />
                          {x.nombre && <div className="nota">{x.nombre}</div>}</td>
                        <td>{x.bpa_real}</td>
                        <td className="nota">{x.bpa_estimado ?? "—"}</td>
                        <td className={s == null ? "nota" : s >= 0 ? "positivo" : "negativo"}>
                          {s == null ? "—" : `${s >= 0 ? "+" : ""}${s.toFixed(1)}%`}</td>
                        <td>{millones(x.ingresos_reales_m)}</td>
                        <td><Fiabilidad x={x} /></td>
                        <td><Veredicto v={x.veredicto} m={x.motivo} /><Lineas x={x} /></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>

      <section className="seccion">
        <div className="seccion-cabecera">
          <span className="epigrafe">Prueba histórica 2016-2026</span>
          <h2 className="seccion-titulo">¿Habrían acertado estos veredictos?</h2>
          <p className="nota">
            Se ha reconstruido, sin mirar el futuro, la etiqueta que habría salido tras {LC.n_eventos.toLocaleString("es-ES")}{" "}
            presentaciones de resultados del S&amp;P 500, comprando al cierre del día que marca «a partir del…».
            Cada celda: % de veces que batió al SPY y diferencia media frente al SPY a 20 y 60 sesiones (unas 4 y 12 semanas).
          </p>
        </div>
        {(() => {
          const rho = Math.max(...Object.values(LC.calibracion_fiabilidad).map((c) => Math.abs(c.spearman_fiab_vs_resultado)));
          const tramos = Object.keys(LC.tramos);
          const grupos = (k: "por_etiqueta" | "por_fiabilidad") => Array.from(new Set(tramos.flatMap((t) =>
            Object.keys(LC.tramos[t]["20"]?.[k] ?? {})))).filter((g) => tramos.every((t) => (LC.tramos[t]["20"]?.[k]?.[g]?.n ?? 0) >= 30));
          const celda = (m?: Medida) => m ? (
            <td>{m.bate_spy_pct}%<div className={m.media_vs_spy_pct >= 0 ? "positivo" : "negativo"} style={{ fontSize: 12 }}>
              {m.media_vs_spy_pct >= 0 ? "+" : ""}{m.media_vs_spy_pct}%</div></td>) : <td className="nota">—</td>;
          return (
            <>
              <div className="aviso" style={{ marginBottom: 14 }}>
                <strong>Conclusión honesta:</strong> ninguna etiqueta bate al SPY de forma clara: todas rondan el 50 %,
                como lanzar una moneda. {rho < 0.05 ? "La fiabilidad de 1 a 10 tampoco separa bien: un 8 apenas acierta más que un 4. " : ""}
                Úsalas como orden de preferencia (en 2023-2026, a 60 sesiones, «Comprar» quedó por delante de «Evitar»), no como
                garantía. Se recalibrarán con el registro en vivo.
              </div>
              <div className="desplazable">
                <table className="tabla">
                  <thead>
                    <tr><th>Grupo</th>{tramos.map((t) => <th key={t} colSpan={2}>{t}</th>)}</tr>
                    <tr><th></th>{tramos.map((t) => <Fragment key={t}><th>20 ses.</th><th>60 ses.</th></Fragment>)}</tr>
                  </thead>
                  <tbody>
                    {grupos("por_etiqueta").map((g) => (
                      <tr key={g}><td><strong>{g}</strong></td>
                        {tramos.map((t) => <Fragment key={t}>{celda(LC.tramos[t]["20"]?.por_etiqueta[g])}{celda(LC.tramos[t]["60"]?.por_etiqueta[g])}</Fragment>)}</tr>
                    ))}
                    {grupos("por_fiabilidad").map((g) => (
                      <tr key={g}><td>Fiabilidad {g}</td>
                        {tramos.map((t) => <Fragment key={t}>{celda(LC.tramos[t]["20"]?.por_fiabilidad[g])}{celda(LC.tramos[t]["60"]?.por_fiabilidad[g])}</Fragment>)}</tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="nota" style={{ marginTop: 8 }}>Los objetivos de analistas no tienen histórico fiable y aquí cuentan como neutros.
                Solo empresas con datos de resultados en Yahoo; las que dejaron de cotizar pueden faltar.</p>
            </>
          );
        })()}
      </section>

      <section className="seccion">
        <div className="seccion-cabecera">
          <span className="epigrafe">En vivo</span>
          <h2 className="seccion-titulo">Acierto de los veredictos</h2>
          <p className="nota">
            Cada semana se guarda, sellada, la etiqueta y la fiabilidad de cada valor con su precio de ese día.
            Después se mide si a 5, 20 y 60 sesiones batió al SPY. Solo cuenta lo que pasa después del registro:
            no se puede retocar a posteriori.
          </p>
        </div>
        {(() => {
          const A = C.acierto_vivo;
          const hs = A ? Object.keys(A.horizontes) : [];
          if (!A || hs.length === 0) {
            return (
              <div className="vacio">
                <p>Registro iniciado{A?.desde ? ` el ${dia(A.desde)}` : ""}. Los primeros resultados aparecerán
                  cuando pasen 5 sesiones; los de 60 sesiones, en unos 3 meses.</p>
              </div>
            );
          }
          const etiquetas = Array.from(new Set(hs.flatMap((h) => Object.keys(A.horizontes[h].por_etiqueta))));
          const tramos = Array.from(new Set(hs.flatMap((h) => Object.keys(A.horizontes[h].por_fiabilidad))));
          const celda = (m?: Medida) => m ? (
            <td>{m.bate_spy_pct}%<div className={m.media_vs_spy_pct >= 0 ? "positivo" : "negativo"} style={{ fontSize: 12 }}>
              {m.media_vs_spy_pct >= 0 ? "+" : ""}{m.media_vs_spy_pct}% vs SPY · {m.n}</div></td>
          ) : <td className="nota">—</td>;
          return (
            <div className="desplazable">
              <table className="tabla">
                <thead><tr><th>Grupo</th>{hs.map((h) => <th key={h}>{h} sesiones</th>)}</tr></thead>
                <tbody>
                  {etiquetas.map((e) => (
                    <tr key={e}><td><strong>{e}</strong></td>{hs.map((h) => <Fragment key={h}>{celda(A.horizontes[h].por_etiqueta[e])}</Fragment>)}</tr>
                  ))}
                  {tramos.map((t) => (
                    <tr key={t}><td>Fiabilidad {t}</td>{hs.map((h) => <Fragment key={h}>{celda(A.horizontes[h].por_fiabilidad[t])}</Fragment>)}</tr>
                  ))}
                </tbody>
              </table>
              <p className="nota" style={{ marginTop: 8 }}>% de veces que batió al SPY · diferencia media frente al SPY · número de casos.
                Con pocos casos el resultado es casi azar.</p>
            </div>
          );
        })()}
      </section>

      <section className="seccion">
        <div className="seccion-cabecera">
          <span className="epigrafe">IPOs</span>
          <h2 className="seccion-titulo">Salidas a bolsa</h2>
          <p className="nota">
            Empresas que empiezan a cotizar en EE. UU. El sistema no las compra: necesita al menos
            un año de historial de precios para valorarlas. «Desde la salida» compara el precio de
            hoy con el precio al que se vendieron las acciones en la oferta. Las marcadas como SPAC son
            sociedades vacías que salen a 10 $ para comprar después otra empresa: no son negocios reales todavía.
          </p>
        </div>
        <span className="epigrafe">Próximas · con fecha</span>
        {ipoProximas.length === 0 ? (
          <div className="vacio" style={{ marginTop: 10, marginBottom: 24 }}>
            <p>Ahora mismo no hay ninguna salida a bolsa con fecha y precio anunciados en los próximos 6 meses.</p>
            <p>Es normal en diciembre: las empresas suelen fijar la fecha pocas semanas antes. Abajo tienes las
              que ya han presentado papeles y las grandes que se esperan.</p>
          </div>
        ) : (
          <div className="desplazable" style={{ marginTop: 10, marginBottom: 24 }}>
            <table className="tabla">
              <thead><tr><th>Fecha prevista</th><th>Empresa</th><th>Bolsa</th>
                <th>Precio previsto</th><th>Importe</th><th>Certeza</th><th>¿Qué hacer?</th></tr></thead>
              <tbody>
                {ipoProximas.map((x, i) => (
                  <tr key={`${x.nombre}-${i}`}>
                    <td className="fecha-entrada">{x.fecha ? dia(x.fecha) : "—"}</td>
                    <td><strong>{x.ticker ?? "—"}</strong>
                      {esSpac(x.nombre) && <span className="etiqueta" style={{ marginLeft: 6 }}>SPAC</span>}
                      <div className="nota">{x.nombre}</div></td>
                    <td className="nota">{x.bolsa ?? "—"}</td>
                    <td>{x.precio_rango ? `${x.precio_rango} $` : "—"}</td>
                    <td>{millones(x.importe_m)}</td>
                    <td><span className="pastilla pastilla--verde pastilla--sin-punto">{x.certeza ?? "Con fecha"}</span></td>
                    <td><Veredicto v={x.veredicto} m={x.motivo} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {esperadas.length > 0 && (
          <>
            <span className="epigrafe">Grandes nombres esperados · sin fecha</span>
            <p className="nota" style={{ marginTop: 6 }}>
              Lista revisada a mano el {C.ipos_esperadas?.revisado}. «Registro confidencial» significa que ya
              han enviado los papeles a la SEC sin hacerlos públicos; «rumor de prensa», que solo hay
              noticias. Ninguna tiene fecha: pueden tardar meses o no salir nunca. Veredicto para todas:
              esperar (mismos motivos que el resto de salidas a bolsa).
            </p>
            <div className="desplazable" style={{ marginTop: 10, marginBottom: 24 }}>
              <table className="tabla">
                <thead><tr><th>Empresa</th><th>Certeza</th><th>Cuándo</th><th>Qué se sabe</th></tr></thead>
                <tbody>
                  {esperadas.map((x) => (
                    <tr key={x.nombre}>
                      <td><strong>{x.nombre}</strong></td>
                      <td><span className={`pastilla pastilla--sin-punto pastilla--${x.certeza.startsWith("Rumor") ? "gris" : "azul"}`}>{x.certeza}</span></td>
                      <td className="nota">{x.cuando}</td>
                      <td className="nota" style={{ whiteSpace: "normal", maxWidth: 420 }}>{x.detalle}{" "}
                        <a href={x.fuente} target="_blank" rel="noreferrer">Fuente</a></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}

        {registradas.length > 0 && (
          <>
            <span className="epigrafe">Registradas en la SEC · sin fecha</span>
            <p className="nota" style={{ marginTop: 6 }}>
              Empresas que han presentado los papeles de salida a bolsa en los últimos 4 meses. Casi todas son
              pequeñas o SPAC; ordenadas de mayor a menor importe.
            </p>
            <div className="desplazable" style={{ marginTop: 10, marginBottom: 24 }}>
              <table className="tabla">
                <thead><tr><th>Registro</th><th>Empresa</th><th>Importe</th><th>¿Qué hacer?</th></tr></thead>
                <tbody>
                  {(verRegistradas ? registradas : registradas.slice(0, 8)).map((x, i) => (
                    <tr key={`${x.nombre}-${i}`}>
                      <td className="fecha-entrada">{x.fecha ? dia(x.fecha) : "—"}</td>
                      <td><strong>{x.ticker ?? "—"}</strong>
                        {esSpac(x.nombre) && <span className="etiqueta" style={{ marginLeft: 6 }}>SPAC</span>}
                        <div className="nota">{x.nombre}</div></td>
                      <td>{millones(x.importe_m)}</td>
                      <td><Veredicto v={x.veredicto} m={x.motivo} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {registradas.length > 8 && (
              <button className="ver-mas" style={{ marginBottom: 24 }} onClick={() => setVerRegistradas(!verRegistradas)}>
                {verRegistradas ? "Ver menos" : `Ver las ${registradas.length}`}
              </button>
            )}
          </>
        )}

        <span className="epigrafe">Ya cotizan · últimos 60 días</span>
        {ipoRecientes.length === 0 ? (
          <div className="vacio" style={{ marginTop: 10 }}><p>Sin salidas a bolsa en este periodo.</p></div>
        ) : (
          <div className="desplazable" style={{ marginTop: 10 }}>
            <table className="tabla">
              <thead><tr><th>Debut</th><th>Empresa</th><th>Bolsa</th><th>Precio salida</th>
                <th>Importe</th><th>Hoy</th><th>Desde la salida</th><th>¿Qué hacer?</th></tr></thead>
              <tbody>
                {ipoRecientes.map((x, i) => (
                  <tr key={`${x.ticker}-${i}`}>
                    <td className="fecha-entrada">{x.fecha ? dia(x.fecha) : "—"}</td>
                    <td><strong>{x.ticker ?? "—"}</strong>
                      {esSpac(x.nombre) && <span className="etiqueta" style={{ marginLeft: 6 }}>SPAC</span>}
                      <div className="nota">{x.nombre}</div></td>
                    <td className="nota">{x.bolsa ?? "—"}</td>
                    <td>{x.precio_salida != null ? `${x.precio_salida} $` : "—"}</td>
                    <td>{millones(x.importe_m)}</td>
                    <td>{x.precio_actual != null ? `${x.precio_actual} $` : "—"}</td>
                    <td className={x.desde_salida_pct == null ? "nota" : x.desde_salida_pct >= 0 ? "positivo" : "negativo"}>
                      {x.desde_salida_pct == null ? "—" : `${x.desde_salida_pct >= 0 ? "+" : ""}${x.desde_salida_pct}%`}
                    </td>
                    <td><Veredicto v={x.veredicto} m={x.motivo} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {C.macro.length > 0 && (
        <section className="seccion">
          <div className="seccion-cabecera">
            <span className="epigrafe">Macro</span>
            <h2 className="seccion-titulo">Citas que mueven a todo el mercado</h2>
            <p className="nota">
              Ese día el mercado entero suele moverse más de lo normal, sea cual sea la empresa.
            </p>
          </div>
          <div className="desplazable">
            <table className="tabla">
              <thead><tr><th>Día</th><th>Qué se publica</th><th>Hora</th></tr></thead>
              <tbody>
                {C.macro.map((c, i) => (
                  <tr key={`${c.fecha}-${i}`}>
                    <td className="fecha-entrada">{dia(c.fecha)}</td>
                    <td>{c.evento}</td>
                    <td className="nota">{c.hora}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <p className="nota" style={{ marginTop: 40 }}>
        Fuentes: Finnhub (resultados e IPOs), FRED de la Reserva Federal de St. Louis (fechas de
        IPC, empleo, PIB y PCE) y el calendario oficial de la Fed. Actualizado el{" "}
        {new Date(C.actualizado).toLocaleString("es-ES")}.
      </p>
    </>
  );
}
