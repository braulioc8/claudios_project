# 0005: Dividir el trabajo por piezas demostrables, no por capas

**Estado:** propuesta (se acepta con el PR de fundamentos).

**Contexto.** La primera organización del repositorio separaba backend y frontend en ramas largas (`backendAWS`,
`frontendAWS`). Así nada se puede mostrar hasta que las dos mitades encajan al final.

**Decisión.** Una rama de hito (`v0.0.0/toward-v0.1.0`) integra issues pequeños, cada uno demostrable por sí solo y
fusionado en cuanto está listo. Los roles definen dueños de carpetas, no límites: cualquiera toma cualquier issue.
Las ramas `backendAWS` y `frontendAWS` se borran cuando alguien las revise y rescate lo útil (issue #19).

**Consecuencias.** El hito siempre tiene un producto que funciona de punta a punta, aunque sea con fixtures, y la
demo mejora pieza por pieza.
