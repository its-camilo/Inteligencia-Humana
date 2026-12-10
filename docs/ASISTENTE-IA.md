# Asistente de IA

`ai/` entiende una frase como "tutor de cálculo mañana en la tarde, máximo 30 mil, virtual" y busca sobre los datos reales:
tutores aprobados con su disponibilidad y clases abiertas con cupo. No inventa resultados.

| Ruta | Qué hace |
|---|---|
| `POST ai/search/ {query}` | Búsqueda en lenguaje natural. |
| `GET ai/recommendations/?subject_id=&date=AAAA-MM-DD&part_of_day=MORNING\|AFTERNOON\|EVENING&max_price=` | Recomendación con filtros ya elegidos. |

La respuesta trae `understood` (lo que entendió, en frases cortas para mostrar como etiquetas), `tutors` (con `reasons`: por qué se recomienda cada uno), `offers`, `message` y `source`.
Si no hay resultados con todo lo pedido, suelta primero el horario y luego el presupuesto, y lo avisa en `relaxed` y `message`.

**Cómo ordena:** materia que enseña, horario libre que cae en lo pedido, clase abierta dentro del presupuesto, tutorías realizadas y si está en tus favoritos.
Los tutores no tienen precio fijo (quien pide lo propone), así que el presupuesto filtra las clases y solo ordena a los tutores.

## Modelo externo (opcional)

Con `AI_API_KEY` el modelo ayuda a entender la frase. Sirve cualquier servicio con la API de chat de OpenAI (`AI_BASE_URL`, `AI_MODEL`).
Sin llave, o si el modelo falla, tarda más de `AI_TIMEOUT_SECONDS` o ya se llegó a `AI_DAILY_LIMIT` consultas en 24 horas, se usan solo las reglas y la persona no nota un error.

- Al modelo solo viaja la frase (máximo 300 caracteres) y los nombres de las materias. Nunca datos de cuentas.
- Su respuesta se valida: las materias deben existir, el precio y las fechas deben ser razonables, y lo inválido se descarta. El resultado siempre sale de la base de datos.
- La llave se manda solo por https (o a un modelo local en `localhost`).
- Se guarda cuántas consultas hizo cada persona, no lo que escribió.

La búsqueda en lenguaje natural es una funcionalidad de pago por uso si se activa el modelo externo: el límite diario existe para controlar el costo.
