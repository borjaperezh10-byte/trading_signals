"use client";

import { useState } from "react";
import cal from "../public/data/calendario.json";

/* Pestaña Calendario. Lee calendario.json (engine/calendario.py, cada mañana):
   resultados empresariales, salidas a bolsa y citas macro. Solo informativo. */

type Resultado = {
  ticker: string; nombre: string | null; fecha: string; hora: string | null;
  trimestre: string | null; bpa_estimado: number | null; bpa_real: number | null;
  ingresos_estimados_m: number | null; ingresos_reales_m: number | null;
  en_cartera: boolean; en_ranking: boolean;
  veredicto?: string; motivo?: string; percentil_modelo?: number | null;
};
type Ipo = {
  fecha: string | null; ticker: string | null; nombre: string | null; bolsa: string | null;
  estado: string; precio_rango: string | null; precio_salida: number | null;
  importe_m: number | null; precio_actual?: number; desde_salida_pct?: number;
  veredicto?: string; motivo?: string; certeza?: string;
};
type Esperada = { nombre: string; certeza: string; detalle: string; cuando: string; fuente: string };
type Cita = { fecha: string; evento: string; hora: string };
type Aviso = { ticker: string; fecha: string; dias_habiles: number; en_cartera: boolean };

const C = cal as unknown as {
  actualizado: string | null; ventana_habil: number; resultados: Resultado[];
  ipos: Ipo[]; macro: Cita[]; aviso_cartera: Aviso[];
  ipos_esperadas?: { revisado: string; empresas: Esperada[] };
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
  "Favorable": "verde", "Favorable tras resultados": "verde", "Vigilar": "azul",
  "Esperar": "ambar", "Esperar a los resultados": "ambar", "Evitar": "rojo",
};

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
        <p className="nota" style={{ marginBottom: 14 }}>
          BPA = beneficio por acción. «Estimado» es la media de lo que esperan los analistas:
          si la empresa lo supera, el precio suele subir, y si se queda corta, suele bajar.
        </p>
        <details className="explicacion-detalle" style={{ marginBottom: 14 }}>
          <summary className="info-toggle">Cómo se decide «¿Entrar?»</summary>
          <div className="explicacion">
            <p className="nota">Pulsa cada veredicto para ver el motivo. Se combinan tres cosas:
              la nota del modelo multifuente (en qué posición queda el valor dentro del S&amp;P 500 +
              Nasdaq 100), cuántas veces ha batido lo esperado en sus últimos 4 trimestres y cuánto
              suele moverse su precio el día de resultados.</p>
            <p className="nota" style={{ marginTop: 8 }}>
              <b>Favorable</b>: entre los favoritos del modelo. <b>Vigilar</b>: buena nota sin llegar a
              favorito. <b>Esperar</b>: presenta en menos de 5 días hábiles (apostar al resultado es casi
              una moneda al aire) o falta información. <b>Evitar</b>: nota baja o malos resultados.
              <b> Sin ventaja</b>: nada a favor ni en contra.</p>
            <p className="nota" style={{ marginTop: 8 }}>No es una recomendación de compra: el modelo
              sigue en sombra y todavía no ha demostrado batir al SPY con dinero ficticio en tiempo real.</p>
          </div>
        </details>
        {Object.keys(porDia).length === 0 ? (
          <div className="vacio"><p>{todos ? "No hay resultados anunciados en este periodo."
            : "Ningún valor de las carteras ni del ranking presenta resultados en los próximos 60 días."}</p></div>
        ) : (
          <div className="desplazable">
            <table className="tabla">
              <thead><tr><th>Día</th><th>Empresa</th><th>Cuándo</th><th>Trimestre</th>
                <th>BPA estimado</th><th>Ventas estimadas</th><th>¿Entrar?</th></tr></thead>
              <tbody>
                {Object.entries(porDia).flatMap(([f, filas]) =>
                  filas.map((x, i) => (
                    <tr key={`${x.ticker}-${f}`}>
                      <td className="fecha-entrada">{i === 0 ? dia(f) : ""}</td>
                      <td><strong>{x.ticker}</strong><Etiquetas x={x} />
                        {x.nombre && <div className="nota">{x.nombre}</div>}</td>
                      <td className="nota">{x.hora ?? "—"}</td>
                      <td className="nota">{x.trimestre ?? "—"}</td>
                      <td>{x.bpa_estimado ?? "—"}</td>
                      <td>{millones(x.ingresos_estimados_m)}</td>
                      <td><Veredicto v={x.veredicto} m={x.motivo} /></td>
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
                  <th>Sorpresa</th><th>Ventas reales</th><th>¿Entrar?</th></tr></thead>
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
                        <td><Veredicto v={x.veredicto} m={x.motivo} /></td>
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
                <th>Precio previsto</th><th>Importe</th><th>Certeza</th><th>¿Entrar?</th></tr></thead>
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
                <thead><tr><th>Registro</th><th>Empresa</th><th>Importe</th><th>¿Entrar?</th></tr></thead>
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
                <th>Importe</th><th>Hoy</th><th>Desde la salida</th><th>¿Entrar?</th></tr></thead>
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
