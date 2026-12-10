<!-- modelo: models/gemini-3.5-flash-lite -->

Como revisor cuantitativo independiente, valoro positivamente el rigor metodológico del proyecto NexTrade (registro SHA-256, uso de *Deflated Sharpe Ratio* y pruebas de supervivencia con datos de Tiingo). No obstante, para un capital de 5.000 € y un inversor particular, la complejidad operativa es elevada. 

A continuación, respondo de forma crítica y concreta a tus 5 preguntas.

---

### 1. Qué hacer en estos 6 meses sin romper la congelación (ordenado por valor)

Con 5.000 €, el tiempo del inversor es el recurso más escaso. No se debe tocar la v4.3.

1. **Auditoría de ejecución real en Paper Trading (Alpaca):** Medir el "slippage" real (diferencia entre precio de cierre teórico y precio de ejecución en paper trading). *Estimación propia:* Con 10 valores y 5.000 €, las comisiones de IBKR son despreciables, pero el deslizamiento en valores medianos del S&P 500 puede comerse parte del alfa si no se ejecutan las órdenes en la subasta de cierre (Market-on-Close).
2. **Prueba de estrés operativa (The Human Factor):** Simular el proceso completo de rebalanceo mensual de forma manual o semi-automatizada para comprobar cuánto tiempo requiere y si surgen fricciones emocionales o técnicas.
3. **Seguimiento pasivo de las fuentes en sombra:** Automatizar la recogida de datos de las fuentes en sombra mediante scripts, pero **sin mirar los resultados acumulados de IC hasta el día del corte oficial en junio**.

---

### 2. Potencia estadística en 6 meses (6 rebalanceos, 10 valores)

**La respuesta corta es: muy poca.** 
Con solo 6 rebalanceos mensuales y una cartera de 10 posiciones, la potencia estadística es insuficiente para validar con significación estadística tradicional ($p < 0,05$) si el *Sharpe* del modelo es superior al del SPY. *Referencia estándar en econometría:* Para detectar un ratio de Sharpe de 1.0 frente a 0.8 con potencia del 80%, se requieren años de datos mensuales, no meses.

**Métricas intermedias recomendadas (por orden de fiabilidad):**
1. **IC (Information Coefficient) diario/semanal del ranking completo:** No depende de la cartera final de 10 valores, sino de la correlación de Spearman entre la puntuación del modelo y los retornos futuros a 1, 5 y 20 sesiones de *todo* el S&P 500. Al evaluar ~500 acciones x semanas, el tamaño muestral es mucho mayor y da señales de vida mucho antes.
2. **Spread Top-Bottom (Quintil 1 vs Quintil 5):** Si el modelo funciona, el 20% superior debe batir consistentemente al 20% inferior. Es una métrica más robusta a corto plazo que el retorno absoluto de la cartera.
3. **Comparación con carteras aleatorias:** Menos útil a 6 meses por ruido de mercado, pero sirve para comprobar si el modelo se comporta dentro del intervalo de confianza esperado.

---

### 3. Búsqueda automatizada de nuevas fuentes en sombra

**Recomendación:** No conviene abrir la puerta a una búsqueda semanal automatizada y descontrolada. 

* **Riesgo:** *Data snooping* y sobreajuste por múltiples pruebas (*multiple testing problem*). Si evalúas 50 fuentes en sombra durante 6 meses, por pura probabilidad estadística (falsos positivos al 5%), al menos 2 o 3 parecerán rentables por puro azar.
* **Criterios de entrada estrictos:** Solo admitir una fuente nueva si está respaldada por *literatura académica previa y revisada por pares* (ej. anomalías contrastadas como *Accruals* o *Low Volatility*), nunca por minería de datos ciega (*data mining*).
* **Corrección estadística:** Si se evalúan múltiples fuentes en sombra simultáneamente, se debe aplicar una corrección de p-valores (ej. *Bonferroni* o tasa de falsos descubrimientos FDR) para evitar incorporar ruido.

---

### 4. Lanzamiento de modelos "aspirantes" en paralelo

**Recomendación:** Sí, pero limitados a un máximo de **dos** aspirantes claros para evitar el sesgo de selección y la parálisis por análisis.

* **Candidatos a elegir:** 
  1. *Aspirante A (v4.3 sin Calidad):* Dado que señalas que la Calidad tiene IC negativo desde 2023, este modelo aísla el problema.
  2. *Aspirante B (v4.2):* Para comprobar si el exceso de restricciones (como el tope sectorial) está penalizando la rentabilidad.
* **Candidatos a descartar:** El tope sectorial al 20% (ya probado y descartado por aportar peor relación rentabilidad/riesgo en el backtest).
* **Cómo evitar trampas:** Registrar los modelos aspirantes hoy mismo con un *hash* SHA-256 inmutable. **En junio no se puede elegir el que mejor lo haya hecho en esos 6 meses**, ya que 6 meses es un periodo dominado por la suerte (ruido de mercado). La decisión en junio debe basarse en la lógica teórica combinada con el IC a largo plazo, no en el retorno de 6 meses de paper trading.

---

### 5. Señales de alarma (*Kill Switches*) para adelantar la revisión

No esperes a junio si se activa alguna de estas tres condiciones objetivas:

1. **Divergencia extrema Paper vs Teórico:** Si la diferencia acumulada entre la cartera teórica y la ejecución en paper trading supera el **2%** en un solo mes (indicando problemas graves de liquidez o deslizamiento en los valores seleccionados).
2. **IC persistentemente negativo en el ranking completo:** Si durante 3 meses consecutivos el *Information Coefficient* global del modelo es significativamente negativo ($IC < -0,05$), indicando que las señales están haciendo lo contrario de lo previsto.
3. **Fallo operativo grave:** Si el script de rebalanceo falla, el bróker (IBKR/Alpaca) rechaza órdenes sistemáticamente o el inversor experimenta una carga de estrés psicológico incompatible con su operativa en vivo prevista para junio de 2027.
