/* Festivos de la bolsa de Nueva York (NYSE). Añadir 2028 cuando se acerque. */
const FESTIVOS = new Set([
  "2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
  "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
]);

/* ¿Hay bolsa ese día? Usa el día, mes y año locales de la fecha recibida. */
export function esHabil(d: Date): boolean {
  const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  return d.getDay() !== 0 && d.getDay() !== 6 && !FESTIVOS.has(iso);
}
