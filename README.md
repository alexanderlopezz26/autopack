# AutoPack

Simulación del proceso de emplayado con HMI y clasificación de cajas por webcam.
Los sensores y actuadores se simulan; la webcam sí usa imágenes reales.

## Para iniciar

Abre `iniciar_hmi.bat`. La pantalla está en http://127.0.0.1:8876.
Deja abierta la terminal mientras uses la HMI. Para cerrar el servidor, Ctrl+C.
El lanzador busca primero el Python de `.venv` en esta carpeta y después uno
instalado en la máquina.

En VSCode selecciona `.venv/Scripts/python.exe` y ejecuta `servidor_hmi.py`.
Para demostrar el lote solo en terminal, ejecuta `main.py`.
Las librerías de cámara y entrenamiento están en `requirements-ia.txt`.

## Archivos de entrada

- `datos/cajas_simulacion.csv`: un color por fila. Cada fila es una caja y el lote
  termina al procesarlas todas. El archivo incluye ocho cajas de ejemplo.
- `datos/simulacion_hmi.csv`: tiempos, vueltas y umbral de sujeción.

## Pantalla

- **Proceso**: sensores, actuadores, cámara y controles del ciclo.
  Con **Iniciar ciclo** se manejan las entradas manualmente.
  Con **Simular CSV** y Webcam apagada se procesa el lote del archivo.
  Escape solicita paro.
- **Registro de envíos**: cajas que completaron el ciclo y eventos.
  Se guardan en `registros/`. Restablecer no borra los envíos acumulados.
  En el código se conserva el nombre `Inventario` y el archivo `inventario.csv`.
- **Calibración**: carga de imágenes y entrenamiento de un modelo candidato.

## Para calibrar el modelo

1. Detén el ciclo. Selecciona una categoría, elige las imágenes y pulsa
   **Guardar imágenes**. Repite para todas las categorías, incluida **Nada**,
   que corresponde al fondo sin caja. Puedes añadir categorías o cambiar su
   nombre sin cambiar el identificador.
2. Usa JPEG, PNG o WebP, hasta 6 MB y 20 megapíxeles por imagen.
   Se guardan en `calibracion/imagenes/`, dentro de esta carpeta.
   Se necesitan al menos cinco imágenes por categoría. Usa ejemplos variados;
   cargar el mínimo no asegura una buena clasificación.
3. Ajusta épocas, lote y tasa de aprendizaje. Los valores iniciales son
   50, 16 y 0.001. Para usar los del nuevo entrenamiento de Teachable Machine,
   cambia a 200, 32 y 0.001.
4. Pulsa **Entrenar candidato**. Se reserva cerca del 20 % de cada clase para
   validación. Mientras entrena no se puede iniciar un ciclo.
5. Revisa las métricas antes de pulsar **Aplicar candidato**. La webcam se apaga;
   actívala de nuevo para cargar el modelo aplicado.

`autopack/calibracion.py` usa el extractor MobileNetV2 del modelo original sin
cambiar sus pesos. Entrena el clasificador de 100 unidades ReLU y una salida
softmax por categoría. Usa transferencia de aprendizaje, aunque no replica
todos los pasos internos de Teachable Machine. El entrenamiento se hace en
Python, no en el navegador, y las imágenes no se envían a Teachable Machine.

Los candidatos, etiquetas e historial quedan en `modelos/versiones/`.
`modelos/activo.json` indica cuál se usa. El original sigue en `modelos/cajas/`.
Para volver al original, cierra el servidor y retira `modelos/activo.json`.
Las categorías nuevas se usan con visión; el CSV conserva sus colores admitidos.
Abrir la HMI no inicia un entrenamiento.

## Si se pierde la conexión

La pantalla manda contacto cada 500 ms. Si pasan más de cinco segundos sin
contacto durante un ciclo, el servidor solicita paro.
