"use client";

import { datosMF as mf, filasCompletas } from "./senales";
import { Termino as T } from "./glosario";

/* Movimientos de la cartera fantasma del modelo, reconstruidos a partir de
   multifuente.json "operaciones". Cada valor se sigue con su coste medio:
   las compras suben el coste medio, las ventas realizan ganancia o pérdida.
   Los costes son los de Interactive Brokers que aplica el motor. */

const COSTE = 0.0005;   // horquilla por lado (engine/senales_multifuente.py)
const ORDEN = 0.35;     // por orden

type Op = { fecha: string; ticker: string; accion: string; acciones?: number; precio?: number; importe: number };
type Cerrada = {
  ticker: string; entrada: string; salida: string; pEntrada: number; pSalida: number;
  invertido: number; recuperado: number; pnl: number; pct: number; dias: number;
};
type Abierta = { ticker: string; entrada: string; acciones: number; pEntrada: number; invertido: number };

const eur = (n: number) => n.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fechaC = (s: string) =>
  new Date(s + "T12:00:00").toLocaleDateString("es-ES", { day: "2-digit", month: "short", year: "2-digit" });

/* Ajusta las operaciones anteriores a un split: más acciones, precio menor,
   mismo importe. Los splits se encadenan. */
function ajustarSplits(ops: Op[], splits: { ticker: string; fecha: string; factor: number }[]): Op[] {
  return ops.map((o) => {
    let f = 1;
    for (const s of splits) if (s.ticker === o.ticker && o.fecha < s.fecha) f *= s.factor;
    if (f === 1) return o;
    return { ...o, acciones: o.acciones != null ? o.acciones * f : undefined,
      precio: o.precio != null ? o.precio / f : undefined };
  });
}

export function reconstruir(opsCrudas: Op[]) {
  const splits = (mf as unknown as { ajustes_split?: { ticker: string; fecha: string; factor: number }[] }).ajustes_split ?? [];
  const ops = ajustarSplits(opsCrudas, splits);
  const abiertas = new Map<string, Abierta & { recuperado: number }>();
  const cerradas: Cerrada[] = [];
  for (const o of [...ops].sort((a, b) => a.fecha.localeCompare(b.fecha))) {
    const acc = o.acciones ?? (o.precio ? o.importe / o.precio : 0);
    const px = o.precio ?? (acc ? o.importe / acc : 0);
    const coste = o.importe * COSTE + ORDEN;
    const a = abiertas.get(o.ticker);
    if (o.accion === "compra") {
      if (a) {
        const tot = a.acciones + acc;
        a.pEntrada = (a.pEntrada * a.acciones + px * acc) / tot;
        a.acciones = tot;
        a.invertido += o.importe + coste;
      } else {
        abiertas.set(o.ticker, { ticker: o.ticker, entrada: o.fecha, acciones: acc, pEntrada: px,
          invertido: o.importe + coste, recuperado: 0 });
      }
    } else if (a) {
      a.recuperado += o.importe - coste;
      a.acciones -= acc;
      if (a.acciones <= 1e-6) {
        const pnl = a.recuperado - a.invertido;
        cerradas.push({
          ticker: o.ticker, entrada: a.entrada, salida: o.fecha, pEntrada: a.pEntrada, pSalida: px,
          invertido: a.invertido, recuperado: a.recuperado, pnl, pct: (100 * pnl) / a.invertido,
          dias: Math.round((new Date(o.fecha).getTime() - new Date(a.entrada).getTime()) / 86400000),
        });
        abiertas.delete(o.ticker);
      }
    }
  }
  return { cerradas: cerradas.reverse(), abiertas: [...abiertas.values()] };
}

/* Último precio conocido: el que publique el motor para las posiciones o,
   si no, el de la ficha de la acción (solo las 30 primeras). */
function precioHoy(t: string): number | null {
  const pp = (mf as unknown as { precios_posiciones?: Record<string, number> }).precios_posiciones;
  if (pp?.[t] != null) return pp[t];
  const f = filasCompletas().find((x) => x.ticker === t);
  return f?.precios?.length ? f.precios[f.precios.length - 1][1] : null;
}

export default function MovimientosModelo() {
  const { cerradas, abiertas } = reconstruir((mf.operaciones ?? []) as Op[]);
  const totalCerradas = cerradas.reduce((s, c) => s + c.pnl, 0);
  const ganadoras = cerradas.filter((c) => c.pnl > 0).length;

  return (
    <section className="seccion" style={{ marginTop: 0 }}>
      <div className="caja-cabecera">
        <span className="caja-titulo">Movimientos de la cartera del modelo</span>
        {cerradas.length > 0 && (
          <span className="nota">
            {cerradas.length} cerradas · {ganadoras} con ganancia ·{" "}
            <span className={totalCerradas >= 0 ? "positivo" : "negativo"}>
              {totalCerradas >= 0 ? "+" : ""}{eur(totalCerradas)} € en total
            </span>
          </span>
        )}
      </div>

      <div className="detalle-bloque-titulo">Operaciones cerradas</div>
      {cerradas.length === 0 ? (
        <p className="nota" style={{ margin: "4px 0 16px" }}>
          Todavía no ha salido ningún valor. Las primeras salidas llegarán en el próximo{" "}
          <T id="rebalanceo">rebalanceo</T>, si algún valor cae fuera de los 20 primeros.
        </p>
      ) : (
        <div className="desplazable" style={{ margin: "8px 0 18px" }}>
          <table className="tabla">
            <thead><tr><th>Valor</th><th>Entrada</th><th>Precio entrada</th><th>Salida</th>
              <th>Precio salida</th><th>Días</th><th>Resultado</th></tr></thead>
            <tbody>
              {cerradas.map((c, i) => (
                <tr key={c.ticker + i}>
                  <td style={{ fontWeight: 600 }}>{c.ticker}</td>
                  <td className="fecha-entrada">{fechaC(c.entrada)}</td>
                  <td>{eur(c.pEntrada)} $</td>
                  <td className="fecha-entrada">{fechaC(c.salida)}</td>
                  <td>{eur(c.pSalida)} $</td>
                  <td>{c.dias}</td>
                  <td className={c.pnl >= 0 ? "positivo" : "negativo"}>
                    {c.pct >= 0 ? "+" : ""}{c.pct.toFixed(1).replace(".", ",")} %
                    <span style={{ opacity: 0.7, fontSize: "0.85em" }}> ({c.pnl >= 0 ? "+" : ""}{eur(c.pnl)} €)</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="detalle-bloque-titulo">Posiciones abiertas</div>
      <div className="desplazable" style={{ marginTop: 8 }}>
        <table className="tabla">
          <thead><tr><th>Valor</th><th>Entrada</th><th>Precio entrada</th><th>Precio hoy</th>
            <th>Invertido</th><th>Resultado sin cerrar</th></tr></thead>
          <tbody>
            {abiertas.map((a) => {
              const px = precioHoy(a.ticker);
              const valor = px != null ? a.acciones * px * (1 - COSTE) - ORDEN : null;
              const pnl = valor != null ? valor - a.invertido : null;
              return (
                <tr key={a.ticker}>
                  <td style={{ fontWeight: 600 }}>{a.ticker}</td>
                  <td className="fecha-entrada">{fechaC(a.entrada)}</td>
                  <td>{eur(a.pEntrada)} $</td>
                  <td>{px != null ? `${eur(px)} $` : "—"}</td>
                  <td>{eur(a.invertido)} €</td>
                  <td className={pnl == null ? "nota" : pnl >= 0 ? "positivo" : "negativo"}>
                    {pnl == null ? "—" : <>
                      {pnl >= 0 ? "+" : ""}{((100 * pnl) / a.invertido).toFixed(1).replace(".", ",")} %
                      <span style={{ opacity: 0.7, fontSize: "0.85em" }}> ({pnl >= 0 ? "+" : ""}{eur(pnl)} €)</span>
                    </>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="nota" style={{ marginTop: 12 }}>
        Resultados con las comisiones de <T id="ibkr">Interactive Brokers</T> ya descontadas
        (al comprar y al vender). Si se recompra o se ajusta un valor, el precio de entrada es el
        coste medio.
      </p>
    </section>
  );
}
