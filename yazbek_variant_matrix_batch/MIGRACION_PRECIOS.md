# Tarjetas de precios — 19.0.1.3.1

## Resultado

La ficha ofrece Blanco y Colores si sus mínimos difieren en Menudeo o Mayoreo. Si ambos mínimos coinciden según el redondeo real de moneda, muestra Todos los colores. También admite solo Blanco, solo Colores o Precios (sin atributo de color). Siempre anuncia Desde, porque puede haber diferencias por talla.

Las referencias proceden del cálculo existente de Odoo para 1/12 piezas y conservan impuestos, posición fiscal y moneda. La comparación usa currency.rounding, independientemente del ajuste visual de decimales. Las variantes activas se clasifican en el servidor por atributo de color y valor exacto Blanco/White, sin IDs fijos. Ante metadatos/precios incompletos conserva una referencia general; los valores inválidos o cero no se anuncian como mínimo. Los clientes especiales conservan las referencias sin precio y sin indicador activo.

No cambia el carrito, tarifas asignadas, cantidades, inventario, integraciones ni reglas por cajas. La misma carga de lotes incorpora variantGroups; no se agregan endpoints ni llamadas por variante/color. Los mínimos y el DOM de tarjetas se reconstruyen una vez por carga del caché, no al cambiar cantidades. En productos que carecen de ejes para construir matriz, el mismo cargador obtiene solo las referencias por lotes; no crea una cuadrícula ficticia. Esto supone una carga de referencias donde anteriormente no había matriz; en productos con matriz se mantiene el número de lotes existente.

## Archivos

- __manifest__.py: versión, vista y asset nuevos.
- models/website.py y models/res_config_settings.py: activación independiente por sitio, inicialmente desactivada.
- views/res_config_settings_views.xml: opción en ajustes.
- views/product_price_cards.xml: contenedor integrado en website_sale.product, sin calcular precios QWeb ni IDs duplicados.
- controllers/matrix.py: metadatos de color en la respuesta existente; filtros de variantes activas y cálculo de precios conservados.
- static/src/js/yazbek_price_groups.js: agrupación y comparación pura.
- static/src/js/yazbek_variant_matrix.js: renderizado y estado de todas las tarjetas con la lógica de tarifa existente.
- static/src/scss/yazbek_website_display.scss: estilos aislados, tarjetas iguales y adaptación móvil.
- tests/price_groups.test.cjs: comprobaciones locales.
- README.md y este documento: actualización y reversión.

## Actualizar en Odoo.sh (staging)

1. Copiar esta carpeta a la rama de staging del repositorio de Odoo.sh y guardar un commit de respaldo de la versión anterior. No desplegar directamente en producción.
2. Actualizar el módulo yazbek_variant_matrix_batch en Apps. Alternativa desde shell de staging: odoo-bin -d NOMBRE_BD -u yazbek_variant_matrix_batch --stop-after-init (usar el procedimiento habitual de esa instancia).
3. Seleccionar Yazbek México en Sitio web → Configuración → Ajustes; activar Tarjetas de precios por color. Confirmar que en Chile quede desactivado. No se activan automáticamente por país, nombre, moneda ni ID.
4. Con modo desarrollador, en Ajustes → Técnico → Interfaz de usuario → Vistas, localizar la vista manual por arquitectura: contiene yazbek-price-card y reemplaza //div[@name='product_price_container']. Guardar su nombre, ID, sitio y arquitectura como respaldo y desactivarla en México. Su nombre/ID de base de datos no puede identificarse desde este código local. La vista nueva tiene ID externo yazbek_variant_matrix_batch.product_grouped_price_cards: NO desactivarla en esta migración.
5. Si la vista manual está compartida entre sitios, antes de desactivarla restringir o conservar una copia para Chile cuando ese sitio dependa de ella. Conservar la vista que genera yazbek-variant-matrix-data: proporciona los IDs de tarifas y variantes. Esta actualización no reemplaza esa fuente.
6. Recargar con Ctrl+Shift+R y comprobar que los assets están actualizados. Si no hay suficientes datos, no se oculta el precio nativo hasta que existan referencias disponibles. No dejar dos módulos con el mismo nombre técnico.
7. Completar las pruebas siguientes y revisar errores QWeb/servidor antes de aprobar producción.

## Verificación local ejecutada

21 comprobaciones Node correctas mediante node tests/price_groups.test.cjs: Blanco menor/mayor, igualdad, diferencia solo en una tarifa, solo Blanco/Colores, sin color, mínimos independientes por talla, precisión e incremento monetario, metadatos/precio ausente, fila inválida/archivada simulada, estados 11→12→11 en ambas tarjetas, cliente especial, carga visual, agrupación/render sin RPC y reutilización del caché. Una simulación del cargador confirma 198 variantes en 8 lotes compartidos y cero lotes al repetir la carga. Las pruebas de estados son simulaciones DOM; no equivalen a una compra real.

Sintaxis JavaScript comprobada con node --check. Los tres XML se analizaron correctamente con el parser XML de PowerShell. Python/Odoo no se ejecutaron: el Python disponible es un alias de Windows que no inicia; no existe una base Odoo conectada en este entorno.

## Pruebas pendientes en staging

- Cargar/actualizar realmente modelos y vistas en Odoo 19; confirmar el XPath y la herencia con las vistas particulares de la base.
- Repetir los casos de precio anteriores con productos reales, tallas y variantes archivadas. Verificar también falta de precio y falta de embalaje en modo Cajas.
- Cliente público, autenticado y especial Descuento 14%; volver de 12 a 11 piezas, repartiendo cantidades entre varios colores/tallas y considerando las piezas ya presentes en carrito. Revisar modo Cajas.
- Validar importes contra listas Menudeo/Mayoreo a 1/12, IVA incluido/excluido, posición fiscal, moneda e importes finales del pedido. El texto de impuestos procede de la selección real del sitio.
- Escritorio y teléfono: tarjetas paralelas con espacio suficiente, apiladas cuando falta ancho, sin duplicados ni saltos de altura.
- Comparar Network con la versión anterior para el mismo producto con matriz: ceil(variantes/25) lotes iniciales, máximo dos simultáneos, cero nuevas solicitudes por actualizar el indicador y cero /shop/change_pricelist de este código. Los cambios de cantidad/mode conservan las consultas existentes necesarias.
- Chile con la opción desactivada conserva el contenedor original. Confirmar también su carrito, checkout y moneda; no se modificó sale_order.py.

## Reversión

Primero desactivar Tarjetas de precios por color en México y reactivar la vista manual respaldada para ese sitio. Recargar assets. Para retirar por completo el código, restaurar el commit/carpeta anterior, actualizar el módulo y reiniciar según el proceso de staging. Si se vuelve a código anterior, desactivar antes la vista nueva yazbek_variant_matrix_batch.product_grouped_price_cards y la vista de ajustes nueva (o restaurar su arquitectura anterior), porque referencian el campo nuevo. No borrar datos de pedidos, tarifas o variantes. Conservar el respaldo y probar la reversión en staging.
