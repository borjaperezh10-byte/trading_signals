"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";

/* Glosario único de NexTrade. Cada término técnico de la web se envuelve en
   <Termino id="...">texto</Termino> y muestra su explicación al pasar el
   ratón por encima o al tocarlo en el móvil. Para añadir un término nuevo,
   basta con una línea aquí. */

export const GLOSARIO: Record<string, string> = {
  // Mercado
  spy: "Fondo que replica el S&P 500, las 500 mayores empresas de EE. UU. Es la referencia a batir: si el modelo no gana al SPY, mejor comprar el SPY y olvidarse.",
  sp500: "Índice con las 500 mayores empresas de EE. UU. Es el universo del que el modelo elige sus acciones.",
  media200: "Precio medio de las últimas 200 sesiones (unos 10 meses). Si el SPY está por encima, el mercado se considera alcista; si está por debajo, bajista.",
  alcista: "El SPY cotiza por encima de su media de 200 sesiones: la tendencia de fondo es al alza.",
  bajista: "El SPY cotiza por debajo de su media de 200 sesiones: la tendencia de fondo es a la baja.",
  sesion: "Un día en que la bolsa abre. Una semana tiene 5 sesiones y un año unas 252.",

  // Modelo y cartera
  cartera_fantasma: "Cartera con dinero ficticio pero precios reales. Sirve para comprobar si el modelo funciona antes de arriesgar dinero de verdad.",
  modelo: "El sistema que puntúa cada acción combinando varias fuentes de información y elige las 10 mejores.",
  nota: "Puntuación de −1 a +1 que el modelo da a cada acción. Es la media de sus fuentes activas: cuanto más alta, más a favor.",
  puesto: "Posición de la acción en el ranking de hoy según su nota. El 1 es la mejor.",
  senal: "Lo que sugiere la nota: «Muy favorable» (0,5 o más), «Favorable» (entre 0 y 0,5) o «Desfavorable» (negativa).",
  peso: "Parte de la cartera que el modelo dedica a esa acción. Un 10 % de 5.000 € son 500 €.",
  rebalanceo: "Revisión mensual de la cartera: se venden las acciones que han perdido puesto y se compran las nuevas mejores, ajustando el dinero de cada una.",
  retencion: "Regla para no comprar y vender de más: una acción que ya está en cartera se conserva mientras siga entre los 20 primeros (el doble de las 10 que se compran).",
  zona_compra: "Puestos 1 a 10: son las que el modelo compraría hoy.",
  zona_retencion: "Puestos 11 a 20: no se compran nuevas, pero si ya están en cartera se conservan.",
  zona_venta: "Del puesto 21 en adelante: si una acción de la cartera cae aquí, se vende en el próximo rebalanceo.",
  inv_vol: "Reparto inverso a la volatilidad: las acciones más tranquilas reciben más dinero y las más nerviosas menos, para que todas aporten un riesgo parecido.",
  tope_sectorial: "Límite de dinero por sector (un 30 %), para no depender de un único negocio como el petróleo o la banca.",
  alpaca: "Bróker de prueba donde se copian automáticamente las órdenes del modelo con dinero ficticio, para comprobar que se podrían ejecutar de verdad.",
  ibkr: "Interactive Brokers, el bróker de referencia. Sus comisiones (0,35 $ por orden + 0,05 %) se descuentan en todas las simulaciones.",

  // Fuentes
  fuente: "Cada tipo de información que puntúa las acciones: tendencia, calidad, resultados y analistas, valoración...",
  activa: "Fuente que ya cuenta en la nota del modelo porque ha demostrado que aporta.",
  sombra: "Fuente que se calcula y se mide, pero que todavía no cuenta en la nota. Pasa a activa solo si demuestra que acierta durante meses.",
  descartada: "Fuente probada que no aportaba nada o empeoraba el modelo.",
  tendencia: "Si la acción lleva meses subiendo con fuerza. Las que suben suelen seguir subiendo un tiempo (efecto momentum).",
  calidad: "Si la empresa es rentable, genera caja y no está muy endeudada, según sus cuentas oficiales (SEC).",
  resultados: "Si la empresa batió lo que esperaban los analistas en sus últimos resultados y si estos mejoran su recomendación.",
  valoracion: "Si la acción está barata frente a lo que gana y la caja que genera.",

  // Resultados empresariales
  bpa: "Beneficio por acción: lo que gana la empresa dividido entre sus acciones. Si es 2 $, gana 2 $ por cada acción.",
  bpa_estimado: "Beneficio por acción que esperan los analistas para ese trimestre (2 $ = creen que ganará 2 $ por acción). Si el real sale por encima, el precio suele subir.",
  ventas_estimadas: "Ingresos totales que esperan los analistas para el trimestre.",
  sorpresa: "Diferencia entre el beneficio real y el esperado. Una sorpresa positiva suele hacer subir el precio.",
  objetivo_analistas: "Media de los precios objetivo publicados por los analistas y cuánto queda hasta él. No es una predicción nuestra y suele ir por detrás del precio.",
  fiabilidad: "De 1 a 10, lo sólida que es la idea de compra. Sale de la nota del modelo (40 %), cuántas veces batió lo esperado en los últimos 4 trimestres (20 %), el recorrido hasta el objetivo de los analistas (15 %), el acuerdo entre analistas (10 %) y lo poco que se mueve el precio el día de resultados (15 %). Resta 2 puntos si presenta resultados en 5 días hábiles o menos.",
  pead: "Deriva tras resultados: cuando una empresa sorprende para bien, su precio suele seguir subiendo durante semanas, no solo el primer día.",
  rvol: "Volumen relativo: cuántas acciones se negociaron frente a lo normal. Un RVOL de 3 = el triple de lo habitual, señal de que hay interés real.",
  ipo: "Salida a bolsa: el momento en que una empresa empieza a cotizar.",
  spac: "Sociedad vacía que sale a bolsa a 10 $ para comprar después otra empresa. No es un negocio real todavía.",

  // Medidas de resultado
  cagr: "Rentabilidad anual media. Un 15 % durante 3 años significa que el dinero creció como si ganara un 15 % cada año.",
  caida: "Caída máxima: lo peor que llegó a perder la cartera desde un máximo hasta un mínimo. Mide el susto que hay que aguantar.",
  sharpe: "Rentabilidad por cada unidad de riesgo. Por encima de 1 es bueno; el SPY suele rondar 0,7.",
  calmar: "Rentabilidad anual dividida entre la caída máxima. Más alto = se gana más por cada susto.",
  dsr: "Sharpe deflactado: corrige la suerte de haber probado muchas configuraciones. Por encima del 95 % se considera que la ventaja no es casualidad.",
  ic: "Coeficiente de información: cuánto se parece el orden de las notas de hoy al orden de rentabilidades del mes siguiente. Un 0,02 estable ya es útil en bolsa.",
  t: "Estadístico t: lo seguro que es el IC. Por encima de 2, es poco probable que sea casualidad.",
  percentil: "Comparación con 300 carteras elegidas al azar con las mismas reglas. Percentil 90 = el modelo lo hizo mejor que 9 de cada 10.",
  aspirante: "Modelo alternativo que corre en vivo junto a la v4.3, con su propia cartera ficticia. Se fijó antes de ver los datos para poder compararlo sin trampas.",
  ensayo: "Cada configuración del modelo que se ha probado. Cuantas más se prueban, más fácil es que alguna salga bien por suerte, así que se cuentan todas.",
  rotacion: "Qué parte de la cartera se cambia cada año. Más rotación = más comisiones.",
  alfa: "Lo que ganó una acción por encima (o por debajo) del SPY en el mismo periodo.",
  validacion: "Años (2023-2026) que el modelo no vio al diseñarse. Sirve de examen: si solo funciona en los años de diseño, está sobreajustado.",
  diseno: "Años (2016-2022) con los que se eligió la configuración del modelo.",
  backtest: "Simulación de cómo le habría ido al modelo en el pasado con datos reales.",
  sobreajuste: "Cuando un modelo se ajusta tanto al pasado que solo funciona ahí y falla con datos nuevos.",
  deslistada: "Empresa que dejó de cotizar (por quiebra, compra o fusión). Hay que incluirlas en las pruebas: si no, el pasado parece mejor de lo que fue.",
  split: "División de acciones: la empresa parte cada acción en varias (por ejemplo, 1 en 10). El precio baja en proporción, pero el valor no cambia.",
  lote_sellado: "Foto semanal de las señales guardada con una huella digital (SHA-256): no se puede cambiar después sin que se note.",
  registro: "Diario de las señales del modelo, apuntadas el mismo día y medidas a 5, 20 y 60 sesiones. Es la prueba real, fuera de cualquier simulación.",
  polymarket: "Mercado de predicciones donde se apuesta dinero sobre sucesos (por ejemplo, si la Fed bajará tipos). Sus precios funcionan como probabilidades.",
  shock: "Salto brusco de probabilidad en Polymarket en un día: información nueva que el mercado aún puede no haber digerido.",
  fed: "Reserva Federal, el banco central de EE. UU. Sus decisiones sobre tipos de interés mueven toda la bolsa.",
  ipc: "Índice de precios al consumo: la inflación. Un dato alto puede hacer que la Fed suba tipos.",
};

export function Termino({ id, children, texto }: { id: string; children: ReactNode; texto?: string }) {
  const def = texto ?? GLOSARIO[id];
  const ref = useRef<HTMLSpanElement>(null);
  const [pos, setPos] = useState<{ x: number; y: number; arriba: boolean } | null>(null);
  useEffect(() => {
    if (!pos) return;
    const c = () => setPos(null);
    window.addEventListener("scroll", c, true);
    return () => window.removeEventListener("scroll", c, true);
  }, [pos]);
  if (!def) return <>{children}</>;

  const abiertoEn = useRef(0);
  const abrir = () => {
    abiertoEn.current = Date.now();
    const r = ref.current?.getBoundingClientRect();
    if (!r) return;
    const ancho = Math.min(300, window.innerWidth - 24);
    const x = Math.max(12, Math.min(r.left, window.innerWidth - ancho - 12));
    const arriba = r.bottom + 160 > window.innerHeight && r.top > 170;
    setPos({ x, y: arriba ? r.top - 8 : r.bottom + 8, arriba });
  };
  const cerrar = () => setPos(null);

  return (
    <span ref={ref} className="termino" tabIndex={0} role="button" aria-label={`${typeof children === "string" ? children : ""}: ${def}`}
          onPointerEnter={(e) => { if (e.pointerType === "mouse") abrir(); }}
          onPointerLeave={(e) => { if (e.pointerType === "mouse") cerrar(); }} onFocus={abrir} onBlur={cerrar}
          onClick={(e) => {
            e.stopPropagation();
            // Al tocar en el móvil llegan juntos el foco y el clic: no cerrar lo que se acaba de abrir
            if (pos && Date.now() - abiertoEn.current > 400) cerrar(); else abrir();
          }}>
      {children}
      {pos && (
        <span className="termino-burbuja" role="tooltip"
              style={{ left: pos.x, top: pos.y, transform: pos.arriba ? "translateY(-100%)" : undefined }}>
          {def}
        </span>
      )}
    </span>
  );
}
