"use client";

import { Termino as T } from "./glosario";
import lab from "../public/data/lab_cartera.json";
import reg from "../public/data/registro_senales.json";
import poly from "../public/data/polymarket.json";
import rob from "../public/data/lab_robustez.json";
import fug from "../public/data/lab_auditoria_fugas.json";
import pead from "../public/data/lab_pead_rvol.json";
import { LabTopeSector, ControlSemanal } from "./tope-control";
import { datosMF as d, NOMBRES } from "./senales";

/* Vista del modelo multifuente en sombra. Lee dos archivos:
   - multifuente.json: cartera fantasma diaria (senales_multifuente.py)
   - lab_cartera.json: ultima validacion historica (lab_cartera.py)   */

type Metr = { cagr: number; dd: number; sharpe: number };

const l = lab as unknown as {
  recomendada?: { etiqueta: string; supera_criterio: boolean };
  resultados?: Record<string, Record<string, Metr>>;
  referencias?: Record<string, Record<string, Metr>>;
  ic?: Record<string, Record<string, { media: number | null; t: number | null }>>;
};

const RB = rob as unknown as {
  config?: { etiqueta?: string };
  azar?: Record<string, { modelo_cagr: number; modelo_dd: number; azar_mediana: number;
    azar_p10: number; azar_p90: number; percentil_modelo: number }>;
  dsr?: { ensayos_declarados?: number } & Record<string, { "dsr_%"?: number; aprueba_95?: boolean } | number | undefined>;
};

export function superaCriterio(): boolean {
  return !!(d.config?.supera_criterio ?? l.recomendada?.supera_criterio);
}
export const TEXTO_CRITERIO_OK =
  "El modelo supera su criterio en el backtest (batir al SPY con menos caída), pero aún debe " +
  "confirmarlo en la cartera fantasma durante unos meses: sus señales son para observar y " +
  "practicar, todavía no para dinero real.";
export const TEXTO_CRITERIO_NO =
  "El modelo aún no ha superado su criterio (batir al SPY con menos caída): sus señales son " +
  "para observar, no para operar.";

export function retornoMultifuente(): number | undefined {
  return d.es_demo ? undefined : d.rentabilidad;
}

export default function VistaValidacion() {
  const rec = l.recomendada;
  const val = rec && l.resultados?.validacion?.[rec.etiqueta];
  const m24 = rec && l.resultados?.["24m"]?.[rec.etiqueta];
  const spyVal = l.referencias?.validacion?.SPY;
  const spy24 = l.referencias?.["24m"]?.SPY;
  const ic = l.ic?.largo ?? {};
  const azar = RB.azar ?? {};
  const TRAMOS: [string, string][] = [["disenyo", "Diseño 2016-2022"], ["validacion", "Validación 2023-2026"], ["24m", "Últimos 24 meses"], ["largo", "Todo 2016-2026"]];

  return (
    <>
      <section className="seccion" style={{ marginTop: 0 }}>
        <div className="seccion-cabecera">
          <span className="epigrafe">Modelo multifuente</span>
          <h2 className="seccion-titulo">Cómo funciona y cómo se valida</h2>
          <p className="nota">
            Combina cuatro fuentes activas (tendencia, calidad, resultados y analistas,
            valoración) con el mismo peso. Las demás se miden en sombra hasta demostrar que
            aciertan. Rebalanceo mensual. {superaCriterio() ? TEXTO_CRITERIO_OK : TEXTO_CRITERIO_NO}
          </p>
        </div>
      </section>

      {rec && val && spyVal && (
        <section className="seccion">
          <div className="seccion-cabecera">
            <span className="epigrafe">Validación histórica</span>
            <h2 className="seccion-titulo">Cómo le habría ido</h2>
            <p className="nota">Configuración elegida con 2016-2022 y medida en datos que no vio.</p>
          </div>
          <div className="desplazable">
            <table className="tabla">
              <thead><tr><th>Periodo</th><th><T id="cagr">Modelo anual</T></th><th><T id="caida">Caída</T></th><th><T id="spy">SPY</T> anual</th><th>Caída SPY</th></tr></thead>
              <tbody>
                <tr><td>2023-2026</td><td>{val.cagr}%</td><td>{val.dd}%</td><td>{spyVal.cagr}%</td><td>{spyVal.dd}%</td></tr>
                {m24 && spy24 && (
                  <tr><td>Últimos 24 meses</td><td>{m24.cagr}%</td><td>{m24.dd}%</td><td>{spy24.cagr}%</td><td>{spy24.dd}%</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="seccion">
        <div className="seccion-cabecera">
          <span className="epigrafe">Fuentes</span>
          <h2 className="seccion-titulo">Peso actual y acierto histórico</h2>
          <p className="nota">Medido de 2016 a 2026. Las fuentes en <T id="sombra">sombra</T> tienen peso 0 %.</p>
        </div>
        <div className="desplazable">
          <table className="tabla">
            <thead><tr><th><T id="fuente">Fuente</T></th><th><T id="peso">Peso</T></th><th><T id="ic">IC</T></th><th><T id="t">t</T></th></tr></thead>
            <tbody>
              {Object.keys(NOMBRES).map((f) => (
                <tr key={f}>
                  <td>{NOMBRES[f]}</td>
                  <td>{d.pesos_fuentes[f] !== undefined ? `${Math.round(100 * d.pesos_fuentes[f])}%` : "0%"}</td>
                  <td>{ic[f]?.media ?? "—"}</td>
                  <td>{ic[f]?.t ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {Object.keys(azar).length > 0 && (
        <section className="seccion">
          <div className="seccion-cabecera">
            <span className="epigrafe">Robustez</span>
            <h2 className="seccion-titulo">¿Aporta el ranking o es suerte?</h2>
            <p className="nota">Se comparan 300 carteras al azar construidas con las mismas reglas.
              {RB.config?.etiqueta ? ` Configuración medida: ${RB.config.etiqueta}.` : ""}</p>
          </div>
          <div className="desplazable">
            <table className="tabla">
              <thead><tr><th>Tramo</th><th><T id="cagr">Modelo anual</T></th><th><T id="caida">Caída</T></th><th>Azar (mediana)</th><th>Azar 10-90 %</th><th><T id="percentil">Percentil</T></th></tr></thead>
              <tbody>
                {TRAMOS.filter(([k]) => azar[k]).map(([k, et]) => {
                  const z = azar[k];
                  return (
                    <tr key={k}><td>{et}</td><td>{z.modelo_cagr}%</td><td>{z.modelo_dd}%</td>
                      <td>{z.azar_mediana}%</td><td>{z.azar_p10}% a {z.azar_p90}%</td>
                      <td className={z.percentil_modelo >= 90 ? "positivo" : ""}>{z.percentil_modelo}</td></tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {RB.dsr && (
            <p className="nota" style={{ marginTop: 12 }}>
              <strong><T id="dsr">Sharpe deflactado</T></strong> (tras probar unas
              {" "}{RB.dsr.ensayos_declarados ?? "—"} configuraciones):{" "}
              {[["validacion", "validación"], ["largo", "2016-2026"]].map(([k, et]) => {
                const x = RB.dsr?.[k] as { "dsr_%"?: number; aprueba_95?: boolean } | undefined;
                return x?.["dsr_%"] != null ? `${et} ${x["dsr_%"]} %${x.aprueba_95 ? " (aprueba)" : " (no llega al 95 %)"}` : null;
              }).filter(Boolean).join(" · ")}.
            </p>
          )}
        </section>
      )}

      <AuditoriaFugas />
      <LabPead />
      <LabTopeSector />
      <VistaFiscal />
      <ControlSemanal />
      <RegistroSenales />

      <section className="seccion">
        <p className="nota">
          Informe completo del modelo frente al SPY desde 2016 (rentabilidades, caídas, meses
          buenos y malos): <a href="/informes/multifuente_backtest.html" target="_blank"
          rel="noreferrer">abrir informe QuantStats</a>.
        </p>
      </section>
    </>
  );
}

type Apunte = { fecha: string; puesto: number; ticker: string; precio: number;
  resultado: Record<string, { accion: number; spy: number; extra: number }> };
type PorH = Record<string, number | null>;
const R = reg as unknown as {
  senales: Apunte[]; resumen: Record<string, { n: number; extra_medio?: number; baten_spy_pct?: number }>;
  resumen_lotes?: { lotes: number; maduros?: PorH; integridad_rota?: number | unknown[];
    alfa_top10?: PorH; "acierto_top10_%"?: PorH; spread_top_menos_bottom?: PorH };
};

const fmtPct = (v: number | null | undefined) =>
  v == null ? "—" : `${v >= 0 ? "+" : ""}${v.toLocaleString("es-ES")} %`;

function LotesSellados() {
  const L = R.resumen_lotes;
  if (!L || !L.lotes) return null;
  const rotos = Array.isArray(L.integridad_rota) ? L.integridad_rota.length : (L.integridad_rota ?? 0);
  return (
    <div style={{ marginTop: 18 }}>
      <div className="detalle-bloque-titulo"><T id="lote_sellado">Lotes semanales sellados</T> ({L.lotes})</div>
      <p className="nota">Cada semana se guardan los 10 mejores, los puestos 11-20 y los 10 peores con
        una huella digital (SHA-256) que impide cambiarlos después. Si el modelo sirve, los 10 mejores
        deben batir al SPY y a los 10 peores.</p>
      {rotos > 0 && (
        <div className="aviso aviso--rojo" style={{ marginTop: 8 }}>
          <strong>{rotos} lote(s) con la huella rota:</strong> alguien o algo los ha modificado.
        </div>
      )}
      <div className="desplazable" style={{ marginTop: 10 }}>
        <table className="tabla">
          <thead><tr><th>Horizonte</th><th>Lotes medidos</th><th><T id="alfa">10 mejores vs SPY</T></th><th>Aciertan</th><th>Mejores − peores</th></tr></thead>
          <tbody>
            {["5", "20", "60"].map((h) => {
              const alfa = L.alfa_top10?.[h];
              const sp = L.spread_top_menos_bottom?.[h];
              return (
                <tr key={h}>
                  <td>{h} sesiones</td>
                  <td>{L.maduros?.[h] ?? 0}</td>
                  <td className={alfa == null ? "nota" : alfa >= 0 ? "positivo" : "negativo"}>{fmtPct(alfa)}</td>
                  <td>{L["acierto_top10_%"]?.[h] != null ? `${L["acierto_top10_%"]![h]} %` : "—"}</td>
                  <td className={sp == null ? "nota" : sp >= 0 ? "positivo" : "negativo"}>{sp == null ? "—" : `${sp >= 0 ? "+" : ""}${sp.toLocaleString("es-ES")} puntos`}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

type Fiscal = { desde: string; anos: number; modelo_neto_eur: number; fondo_neto_eur: number;
  modelo_cagr_neto: number; fondo_cagr_neto: number; ventaja_anual_pp: number; ventaja_eur: number };
const FIS = (l as unknown as { fiscal_espana?: Record<string, Fiscal | unknown> }).fiscal_espana;

function VistaFiscal() {
  if (!FIS) return null;
  const tramos: [string, string][] = [["2a", "Últimos 2 años"], ["2023-26", "Validación 2023-2026"], ["5a", "Últimos 5 años"], ["10a", "Últimos 10 años"]];
  const eu = (n: number) => n.toLocaleString("es-ES", { maximumFractionDigits: 0 });
  return (
    <section className="seccion">
      <div className="seccion-cabecera">
        <span className="epigrafe">En euros y tras impuestos</span>
        <h2 className="seccion-titulo">¿Compensa frente a un fondo indexado?</h2>
        <p className="nota">Con 5.000 € de partida, cambio euro/dólar real, comisiones de
          {" "}<T id="ibkr">Interactive Brokers</T> e IRPF del ahorro pagado cada año por las
          ventas del modelo. El fondo indexado al <T id="sp500">S&amp;P 500</T> no paga impuestos
          hasta que vendes (se le aplican al final). La métrica clave es la ventaja anual.</p>
      </div>
      <div className="desplazable">
        <table className="tabla">
          <thead><tr><th>Periodo</th><th>Modelo, neto</th><th>Fondo indexado, neto</th>
            <th><T id="cagr">Anual</T> modelo</th><th>Anual fondo</th><th>Ventaja anual</th></tr></thead>
          <tbody>
            {tramos.map(([k, et]) => {
              const x = FIS[k] as Fiscal | undefined;
              if (!x || x.modelo_neto_eur == null) return null;
              return (
                <tr key={k}>
                  <td>{et}<div className="nota" style={{ fontSize: 12 }}>desde {x.desde}</div></td>
                  <td>{eu(x.modelo_neto_eur)} €</td>
                  <td>{eu(x.fondo_neto_eur)} €</td>
                  <td>{x.modelo_cagr_neto.toLocaleString("es-ES")} %</td>
                  <td>{x.fondo_cagr_neto.toLocaleString("es-ES")} %</td>
                  <td className={x.ventaja_anual_pp >= 0 ? "positivo" : "negativo"}>
                    {x.ventaja_anual_pp >= 0 ? "+" : ""}{x.ventaja_anual_pp.toLocaleString("es-ES")} puntos
                    <span className="nota"> ({x.ventaja_eur >= 0 ? "+" : ""}{eu(x.ventaja_eur)} €)</span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

type MetP = { cagr?: number; dd?: number; ic_1m?: number };
const PD = pead as unknown as { diseno?: Record<string, MetP>; validacion?: Record<string, MetP>;
  ganadora?: string; adoptar?: boolean; veredicto?: string };
const NOMBRES_PEAD: Record<string, string> = {
  v43_actual: "v4.3 tal cual", sin_rvol: "Deriva tras resultados, sin volumen",
  estricta_rvol3: "Solo con volumen 3 veces el normal", puerta_decaimiento: "Con volumen y desgaste en el tiempo",
};

function LabPead() {
  if (!PD.diseno) return null;
  return (
    <section className="seccion">
      <div className="seccion-cabecera">
        <span className="epigrafe">Prueba de una fuente nueva</span>
        <h2 className="seccion-titulo"><T id="pead">Deriva tras resultados</T> con <T id="rvol">volumen</T></h2>
        <p className="nota">¿Mejora el modelo si premia a las empresas que sorprenden en resultados con
          mucho volumen? Se elige la mejor variante con 2016-2022 y se examina en 2023-2026.</p>
      </div>
      {PD.veredicto && (
        <div className={`aviso ${PD.adoptar ? "" : "aviso--rojo"}`} style={{ marginBottom: 14 }}>
          <strong>{PD.adoptar ? "Se adopta." : "No se adopta."}</strong>{" "}
          {PD.adoptar
            ? `La variante «${NOMBRES_PEAD[PD.ganadora ?? ""] ?? PD.ganadora}» mejora el modelo también en validación.`
            : `La mejor variante en diseño («${NOMBRES_PEAD[PD.ganadora ?? ""] ?? PD.ganadora}») empeora en los años de validación, así que se mantiene la v4.3.`}
        </div>
      )}
      <div className="desplazable">
        <table className="tabla">
          <thead><tr><th>Variante</th><th><T id="diseno">Diseño 2016-22</T></th><th><T id="ic">IC</T> a 1 mes</th><th><T id="validacion">Validación 2023-26</T></th></tr></thead>
          <tbody>
            {Object.entries(PD.diseno).map(([k, v]) => {
              const val = PD.validacion?.[k];
              return (
                <tr key={k}>
                  <td>{NOMBRES_PEAD[k] ?? k}{PD.ganadora === k && <span className="etiqueta" style={{ marginLeft: 6 }}>elegida</span>}</td>
                  <td>{v.cagr}%<span className="nota"> / {v.dd}%</span></td>
                  <td>{v.ic_1m ?? "—"}</td>
                  <td>{val ? <>{val.cagr}%<span className="nota"> / {val.dd}%</span></> : <span className="nota">—</span>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

type MetT = { cagr?: number; dd?: number; ic?: number };
const FU = fug as unknown as { matriz?: { veredicto?: string }; test4?: Record<string, Record<string, MetT>> };
const VARIANTES: Record<string, string> = {
  A_v43_actual: "v4.3 tal cual",
  B_solo_sorpresa_yahoo: "Solo sorpresa de resultados (Yahoo)",
  C_solo_recomendaciones_yahoo: "Solo recomendaciones (Yahoo)",
  D_tres_fuentes: "Sin resultados y analistas (3 fuentes)",
  E_sorpresa_sec: "Sorpresa de resultados de la SEC",
  F_recomendaciones_retraso_1d: "Recomendaciones con 1 día de retraso",
};

function AuditoriaFugas() {
  const t4 = FU.test4;
  if (!t4 && !FU.matriz?.veredicto) return null;
  const tramos: [string, string][] = [["disenyo", "2016-22"], ["validacion", "2023-26"], ["24m", "24 meses"], ["largo", "2016-26"]];
  return (
    <section className="seccion">
      <div className="seccion-cabecera">
        <span className="epigrafe">Auditoría de fugas</span>
        <h2 className="seccion-titulo">¿Está inflado el <T id="backtest">backtest</T>?</h2>
        <p className="nota">Se comprueba si los datos de Yahoo (resultados y recomendaciones de
          analistas) cuelan información del futuro, cambiando esa fuente por alternativas. Cada celda:
          rentabilidad anual / caída máxima.</p>
      </div>
      {FU.matriz?.veredicto && (
        <div className="aviso" style={{ marginBottom: 14 }}><strong>Veredicto:</strong> {FU.matriz.veredicto}</div>
      )}
      {t4 && (
        <div className="desplazable">
          <table className="tabla">
            <thead><tr><th>Variante</th>{tramos.map(([, et]) => <th key={et}>{et}</th>)}</tr></thead>
            <tbody>
              {Object.entries(t4).map(([k, v]) => (
                <tr key={k}>
                  <td>{VARIANTES[k] ?? k.replace(/^[A-Z]_/, "").replace(/_/g, " ")}</td>
                  {tramos.map(([t]) => (
                    <td key={t}>{v[t]?.cagr != null ? `${v[t].cagr}%` : "—"}
                      {v[t]?.dd != null && <span className="nota"> / {v[t].dd}%</span>}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function RegistroSenales() {
  const ultimos = [...R.senales].reverse().slice(0, 30);
  return (
    <section className="seccion">
      <div className="seccion-cabecera">
        <span className="epigrafe">Auditoría</span>
        <h2 className="seccion-titulo"><T id="registro">Registro de señales</T></h2>
        <p className="nota">Cada día se apuntan las 10 mejores notas con su precio de cierre, sin
          poder cambiarlas después. A los 5, 20 y 60 días se mide cuánto ganaron o perdieron frente
          al SPY. Es la prueba real del modelo, fuera de cualquier backtest.</p>
      </div>
      <div className="duo">
        {["5", "20", "60"].map((h) => {
          const x = R.resumen?.[h];
          return (
            <div className="panel" key={h}>
              <span className="panel-titulo"><span>A {h} días</span></span>
              {x && x.n > 0 ? (
                <>
                  <div className={`panel-cifra ${(x.extra_medio ?? 0) >= 0 ? "positivo" : "negativo"}`}>
                    {(x.extra_medio ?? 0) >= 0 ? "+" : ""}{x.extra_medio}% vs SPY</div>
                  <p className="nota">{x.baten_spy_pct}% baten al SPY · {x.n} señales medidas</p>
                </>
              ) : <p className="nota">Aún no han pasado {h} sesiones desde el primer apunte.</p>}
            </div>
          );
        })}
      </div>
      <LotesSellados />
      {ultimos.length > 0 && (
        <div className="desplazable" style={{ marginTop: 12 }}>
          <table className="tabla">
            <thead><tr><th>Fecha</th><th>#</th><th>Valor</th><th>Precio</th><th>5 días</th><th>20 días</th><th>60 días</th></tr></thead>
            <tbody>
              {ultimos.map((x) => (
                <tr key={x.fecha + x.ticker}>
                  <td>{x.fecha}</td><td>{x.puesto}</td><td>{x.ticker}</td><td>{x.precio}</td>
                  {["5", "20", "60"].map((h) => {
                    const r = x.resultado?.[h];
                    return <td key={h} className={r ? (r.extra >= 0 ? "positivo" : "negativo") : "nota"}>
                      {r ? `${r.extra >= 0 ? "+" : ""}${r.extra}%` : "—"}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

type Mercado = { id: string; pregunta: string; prob: number; cambio: number | null; volumen_24h: number; slug?: string };
const PM = poly as unknown as { hoy: Mercado[]; saltos: Mercado[]; actualizado?: string };

export function RadarPolymarket() {
  if (!PM.hoy || PM.hoy.length === 0) return null;
  return (
    <section className="seccion">
      <div className="seccion-cabecera">
        <span className="epigrafe">Contexto macro (sombra)</span>
        <h2 className="seccion-titulo">Radar <T id="polymarket">Polymarket</T></h2>
        <p className="nota">Probabilidades de los mercados de predicción sobre la Fed, tipos,
          aranceles o recesión. Lo que importa es el salto: si una probabilidad se mueve 15 puntos o
          más en un día, es información nueva. No influye en la cartera; se está midiendo.</p>
      </div>
      {PM.saltos.length > 0 && (
        <div className="aviso" style={{ marginBottom: 12 }}>
          <strong>Saltos de hoy:</strong> {PM.saltos.map((x) => `${x.pregunta} (${x.cambio! > 0 ? "+" : ""}${Math.round(100 * x.cambio!)} pts)`).join(" · ")}
        </div>
      )}
      <div className="desplazable">
        <table className="tabla">
          <thead><tr><th>Pregunta</th><th>Probabilidad</th><th>Cambio 1 día</th></tr></thead>
          <tbody>
            {PM.hoy.slice(0, 15).map((x) => (
              <tr key={x.id}>
                <td>{x.slug ? <a href={`https://polymarket.com/market/${x.slug}`} target="_blank" rel="noreferrer">{x.pregunta}</a> : x.pregunta}</td>
                <td>{Math.round(100 * x.prob)}%</td>
                <td className={x.cambio == null ? "nota" : x.cambio >= 0 ? "positivo" : "negativo"}>
                  {x.cambio == null ? "—" : `${x.cambio >= 0 ? "+" : ""}${Math.round(100 * x.cambio)} pts`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
