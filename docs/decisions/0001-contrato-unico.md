# 0001: El contrato OpenAPI es el único formato entre backend y tablero

**Estado:** propuesta (se acepta con el PR de fundamentos).

**Contexto.** El tablero depende de la forma de los datos, y el backend junta tres proveedores con formatos distintos.
Sin un formato común, cada lado espera al otro y la integración llega al final, cuando ya no hay margen.

**Decisión.** `contract/openapi.yaml` define las rutas y las formas. Los conectores normalizan cada proveedor a esas
formas; el tablero solo depende de ellas y se construye desde el principio contra `contract/fixtures/`. Todo valor de
un proveedor lleva `provenance` (`real`, `estimated` o `demo`, y cuándo se obtuvo).

**Alternativas descartadas.** Tipos de TypeScript compartidos: obligarían a que el backend también fuera TypeScript.
Acordar formas en el chat: se pierden y se desincronizan.

**Consecuencias.** Un cambio del contrato es un PR pequeño propio, con fixtures actualizadas y el validador en verde.
