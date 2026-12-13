# contract/

El formato de datos entre el backend y el tablero.

- `openapi.yaml`: rutas de la API y formas de cada dato (`components/schemas`). Se puede abrir en
  https://editor.swagger.io para verlo navegable.
- `fixtures/`: datos de ejemplo válidos, uno por respuesta. El tablero los usa mientras el backend no existe, y el
  backend puede devolverlos tal cual al principio. Todos llevan `provenance.origin: "demo"`.
- `validate.py`: comprueba que cada fixture cumpla el contrato.
- `frontend-payloads.txt`: guía informativa en español con los flujos y ejemplos JSON del área Conexiones (no normativa; la fuente de verdad es `openapi.yaml`).

```bash
pip install pyyaml jsonschema
python contract/validate.py
```

Para cambiar el contrato: un PR pequeño solo con ese cambio, fixtures actualizadas y `validate.py` en verde.
Avísalo en los issues de quienes dependen de la forma que cambias.
