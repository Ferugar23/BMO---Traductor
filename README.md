# BMO-Traductor: Sistema Embebido de Traducción Edge-to-Cloud

Un prototipo de hardware y software diseñado para romper barreras lingüísticas, integrando procesamiento digital de señales (DSP), control de hardware de bajo nivel y modelos de Inteligencia Artificial para la traducción bidireccional entre quechua, español e inglés.

## ⚙️ Arquitectura del Sistema

El proyecto utiliza una arquitectura de procesamiento distribuido para separar el escaneo de hardware de alta velocidad de la carga computacional algorítmica:

*   **Controlador de Entrada (Edge - ESP32):** Encargado de la lectura de interrupciones físicas (pulsadores con resistencias *pull-up* internas) y la gestión de la máquina de estados. 
*   **Cerebro de Procesamiento (Raspberry Pi 4):** Orquesta el flujo del sistema, adquiere la señal acústica, aplica filtros matemáticos y maneja el pipeline de Machine Learning.
*   **Protocolo de Comunicación:** Enlace serial asíncrono (UART) operando a niveles lógicos compartidos de 3.3V, garantizando una transferencia de datos estable sin necesidad de conversores de nivel.

## 🔌 Ruteo y Conexionado Físico

El diseño de hardware prioriza la eficiencia de componentes y la estabilidad eléctrica. 

| Componente / Función | Origen (ESP32) | Destino / Cierre |
| :--- | :--- | :--- |
| **Botón 1 (Idioma)** | GPIO 13 | GND |
| **Botón 2 (Push-to-Talk)** | GPIO 12 | GND |
| **Transmisión UART (TX)** | GPIO 17 | RX (Pin Físico 10 - RPi) |
| **Recepción UART (RX)** | GPIO 16 | TX (Pin Físico 8 - RPi) |
| **Referencia Común** | GND | GND (Pin Físico 6 - RPi) |

![Hardware del Prototipo BMO](assets/BMO - Traductor.png)

## 📡 Procesamiento Digital de Señales (DSP)

Para garantizar la precisión de la transcripción en entornos ruidosos, el audio capturado pasa por una etapa de acondicionamiento antes de ingresar a los modelos de IA. Se implementó un filtro pasa-bajas de corte en **4000 Hz** sobre el arreglo de datos. Esto elimina el ruido de alta frecuencia del ambiente y aísla el espectro fundamental de la voz humana, validado matemáticamente mediante la Transformada Rápida de Fourier (FFT).

## 🧠 Pipeline Cognitivo (NLP) y Manejo de Excepciones

El sistema cuenta con un ruteo dinámico dependiendo de los requerimientos de latencia y disponibilidad:
*   **Ruta Local (Español):** Procesamiento Edge utilizando el modelo acústico de Vosk.
*   **Ruta Cloud (Quechua/Inglés):** Integración con la API de Whisper.
*   **Filtros de Interceptación Léxica:** Para compensar las alucinaciones morfológicas de los traductores comerciales con lenguas de bajos recursos, se desarrolló una lógica de validación local que asegura la coherencia contextual durante el flujo de traducción.

## 🛠️ Tecnologías Utilizadas
*   **Hardware:** Raspberry Pi 4, NodeMCU ESP32, Micrófono USB, Sistema de altavoces ALSA.
*   **Software/Librerías:** Python 3, `pygame` (UI gráfica), `numpy` / `scipy` (Matemáticas DSP), `pyserial` (Comunicaciones), `sounddevice`.

---
**Autor:** E. Ugarte
