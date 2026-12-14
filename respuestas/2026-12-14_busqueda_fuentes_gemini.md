<!-- modelo: models/gemini-3.8-flash -->

**1. Emisión neta de acciones**
* **Viabilidad post-2005 en S&P 500:** Cumple los criterios. Aunque McLean y Pontiff (2016) documentan una atenuación media del 58% post-publicación en anomalías, la emisión neta persiste con significación estadística superior a la media, impulsada en el S&P 500 por la señal de recompras.
* **Redundancia:** No es redundante. Presenta correlaciones bajas con valor y devengos contables; captura decisiones corporativas activas de estructura de capital y *market timing* directivo, no solo rentabilidad estática.
* **Riesgos XBRL:** Críticos. El tag `dei:EntityCommonStockSharesOutstanding` reporta acciones sin ajustar por *splits* posteriores, lo que exige emparejarlo con factores de ajuste corporativo de precios. Además, ignora múltiples clases de acciones (p. ej., Clase A vs. C) si no se agregan manualmente, y subestima la dilución silenciosa por compensación en acciones (*SBC*), la cual se refleja mejor en las acciones diluidas promedio del estado de resultados que en el balance puntual.

**2. Implicaciones de Chen y Welch (2026)**
Sin alterar el modelo congelado hasta 2027, la gestión cuantitativa debe:
* **Fijar métricas de fallo en vivo:** Medir la atribución de retornos separada por factor. Registrar si la contribución marginal de valor y tendencia es estadísticamente nula tras costes de transacción.
* **Preparar la arquitectura 2027:** No intervenir prematuramente evita el sesgo de sobreajuste por datos recientes, pero los hallazgos justifican priorizar en la incubadora "en sombra" factores de rentabilidad neta y financiación externa (como la de la pregunta 1) para reemplazar o reducir el peso de valor/momentum al descongelar.
* **Vigilancia de correlaciones:** Comprobar si el binomio valor-momentum sigue ofreciendo diversificación interna por correlación negativa, aun con alfa promedio cercano a cero.

**3. Estacionalidad (Heston y Sadka 2008)**
**No merece entrar en sombra** para el horizonte de NexTrade. 
La anomalía predice retornos exclusivamente en el mismo mes de calendario del año anterior (efecto a 1 mes vista). En un horizonte de tenencia de 1 a 6 meses, la señal se diluye drásticamente en los meses 2 a 6. Estudios como Keloharju, Linnainmaa y Nyberg (2016) muestran que explotar estacionalidades mensuales exige una rotación (*turnover*) extrema. En acciones del S&P 500, los costes de fricción y el desfase temporal destruyen cualquier alfa residual en carteras multimes.
