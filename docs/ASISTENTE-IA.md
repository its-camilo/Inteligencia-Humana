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

## Respuesta con RAG (OpenRouter)

Con `OPENROUTER_API_KEY` la búsqueda en lenguaje natural redacta una respuesta con un modelo gratis de [OpenRouter](https://openrouter.ai) (`OPENROUTER_MODEL`, por defecto `openrouter/free`; API compatible con OpenAI en `OPENROUTER_BASE_URL`, por defecto `https://openrouter.ai/api/v1`). La llave solo va por variable de entorno, nunca en el repo.

1. **Recuperación:** el motor de reglas trae de la base de datos los tutores aprobados (con materias y disponibilidad futura) y las ofertas abiertas que encajan. Eso es todo el contexto.
2. **Generación:** el modelo recibe la pregunta (máx. 300 caracteres) y ese contexto: nombre público del tutor, materias, franjas, y de cada oferta título, materia, precio, cupos, modalidad y horario. Nunca correos, teléfonos, biografías ni descripciones.
3. **Validación:** la respuesta se descarta completa si algún `pick` (`{kind, id, why}`) no está entre lo recuperado, o si el texto trae una cifra (precio, hora, fecha), un nombre propio, un enlace o un correo que no estén en el contexto. También se rechazan "mil", "millones" y horas escritas con letras.
4. **Degradación:** sin llave, sin resultados recuperados, con error o tiempo agotado del modelo (`OPENROUTER_TIMEOUT_SECONDS`), con límite diario alcanzado (`AI_DAILY_LIMIT`, compartido con el otro modelo) o con respuesta descartada, la respuesta es la de reglas de siempre.

Cuando el RAG responde, la respuesta suma `answer` (texto) y `picks` (elegidos con el motivo) y `source` vale `rag`. `tutors` y `offers` salen siempre de la base de datos. Sin RAG, la forma de la respuesta no cambia.
