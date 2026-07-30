"""
main.py
-------
Prototipo de Asistente Robótico Orientado a la Traducción Automática
Se considera únicamente la traducción entre 3 idiomas: Inglés, Quechua, Español
"""

import logging
import time
import sys
import os
import pygame
import requests

sys.path.insert(0, os.path.dirname(__file__))

from serial_listener import SerialListener
from bmo_estado import GestorEstadoBMO, EstadoBMO
from pantalla import PantallaBMO
from audio_grabacion import GrabadorAudio
from reconocimiento_voz import transcribir_audio
from traduccion_ollama import traducir_offline
from api_traduccion_online import traducir_online
from sintesis_voz import hablar_texto
from filtro_dsp import aplicar_filtro_pasa_bajas
from analisis_espectro import analizar_senal_audio

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("BMO.Main")


class BMOTraductor:
    def __init__(self):
        self.pantalla = PantallaBMO(pantalla_completa=True)
        self.gestor_estado = GestorEstadoBMO(on_cambio_estado=self._actualizar_pantalla)
        self.grabador = GrabadorAudio()
        self.listener = SerialListener(on_evento=self._manejar_evento_esp32)
        self.estado_guardado = "esperando"
        self.idioma_guardado = "ES_EN"
        self.hay_cambio_visual = True
        self.sistema_iniciado = False
        self.contador_graficas = 1

    def _actualizar_pantalla(self, estado, idioma):
        self.estado_guardado = estado
        self.idioma_guardado = idioma
        self.hay_cambio_visual = True

    def iniciar(self):
        logger.info("Iniciando BMO Traductor...")
        
        pygame.init()
        pygame.mixer.quit()  # Libera el altavoz para Piper
        self.gestor_estado.set_estado(EstadoBMO.ESPERANDO)
        
        if not self.listener.iniciar():
            logger.error("No se pudo iniciar la comunicación con el ESP32. Abortando.")
            return

        logger.info("Sistema listo. Esperando interacción del usuario...")
        try:
            while True:
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        self.listener.detener()
                        self.pantalla.cerrar()
                        pygame.quit()
                        sys.exit()

                if self.hay_cambio_visual:
                    self.pantalla.mostrar_estado(self.estado_guardado, self.idioma_guardado)
                    self.hay_cambio_visual = False

                time.sleep(0.05)
        except KeyboardInterrupt:
            logger.info("Cerrando BMO ...")
            self.listener.detener()
            self.pantalla.cerrar()
            pygame.quit()
            
    # Manejo de eventos que llegan del ESP32
    def _manejar_evento_esp32(self, tipo, valor):
        if tipo == "MODO":
            self.gestor_estado.set_modo(valor)

        elif tipo == "IDIOMA":
            self.gestor_estado.set_idioma(valor)
            
            if not self.sistema_iniciado:
                self.sistema_iniciado = True
                self.gestor_estado.set_estado(EstadoBMO.HABLANDO)
                saludo = "Hola, estoy listo para traducir."
                hablar_texto(saludo, "es", volumen=self.gestor_estado.volumen)
                self.gestor_estado.set_estado(EstadoBMO.ESPERANDO)

        elif tipo == "ACCION":
            if valor == "INICIAR_GRABACION":
                if not self.sistema_iniciado:
                    return
                self._iniciar_grabacion()
                
            elif valor == "DETENER_GRABACION":
                if not self.sistema_iniciado:
                    return
                self._detener_grabacion_y_procesar()

            elif valor == "VOLUMEN_MAS":
                self.gestor_estado.set_volumen(+10)
            elif valor == "VOLUMEN_MENOS":
                self.gestor_estado.set_volumen(-10)

    # Flujo de grabación

    def _iniciar_grabacion(self):
        self.gestor_estado.set_estado(EstadoBMO.ESCUCHANDO)
        self.grabador.iniciar_grabacion()

    def _detener_grabacion_y_procesar(self):
        ruta_audio = self.grabador.detener_grabacion()

        if not ruta_audio:
            logger.warning("No se obtuvo audio válido")
            self.gestor_estado.set_estado(EstadoBMO.ERROR_RECONOCIMIENTO)
            time.sleep(2)
            self.gestor_estado.set_estado(EstadoBMO.ESPERANDO)
            return

        self.gestor_estado.set_estado(EstadoBMO.PROCESANDO)
        ruta_filtrada = ruta_audio.replace(".wav", "_filtrado.wav")

        exito_filtro = aplicar_filtro_pasa_bajas(ruta_audio, ruta_filtrada, freq_corte=4000)
        ruta_final = ruta_filtrada if exito_filtro else ruta_audio

        logger.info("Generando gráficas de espectro...")
        try:
            analizar_senal_audio(ruta_final, self.contador_graficas)
            self.contador_graficas += 1
        except Exception as e:
            logger.error(f"Error al generar graficas: {e}")

        if self.gestor_estado.es_offline():
            self._procesar_ruta_offline(ruta_audio)
        else:
            self._procesar_ruta_online(ruta_audio)

    # Ruta A: traducción offline (ES <-> EN) usando Vosk + Ollama + Piper

    def _procesar_ruta_offline(self, ruta_audio):
        idioma_origen, idioma_destino = self.gestor_estado.idioma_origen_destino()
        logger.info(f"[Ruta OFFLINE] {idioma_origen} -> {idioma_destino}")

        try:
            texto_reconocido = transcribir_audio(ruta_audio, idioma_codigo=idioma_origen)
        except Exception as e:
            logger.error(f"Fallo en reconocimiento de voz: {e}")
            self._mostrar_error_temporal(EstadoBMO.ERROR_RECONOCIMIENTO)
            return

        if not texto_reconocido:
            logger.warning("No se reconoció ningún texto en el audio")
            self._mostrar_error_temporal(EstadoBMO.ERROR_RECONOCIMIENTO)
            return

        traduccion = traducir_offline(texto_reconocido, idioma_origen, idioma_destino)

        if not traduccion:
            logger.error("La traducción offline falló")
            self._mostrar_error_temporal(EstadoBMO.ERROR_CONEXION)
            return

        self._hablar_y_finalizar(traduccion, idioma_destino)

    # Ruta B: traduccio/ón online (incluye integración con OpenAI para Quechua)
    def _procesar_ruta_online(self, ruta_audio):
        idioma_origen, idioma_destino = self.gestor_estado.idioma_origen_destino()
        logger.info(f"[Ruta ONLINE] {idioma_origen} -> {idioma_destino}")

        texto_reconocido = None
        
        if idioma_origen in ("es", "en"):
            # RUTA 1: Usa Vosk localmente para Español e Inglés
            try:
                texto_reconocido = transcribir_audio(ruta_audio, idioma_codigo=idioma_origen)
            except Exception as e:
                logger.error(f"Falló en reconocimiento local: {e}")
        else:
            # RUTA 2: Usa la Nube oficial de OpenAI para el Quechua
            logger.info("Enviando audio a OpenAI para reconocer Quechua...")
            
            API_URL = "https://api.openai.com/v1/audio/transcriptions"
            
            OPENAI_API_KEY = "Coloca tu API KEY" 
            
            headers = {
                "Authorization": f"Bearer {OPENAI_API_KEY}"
            }
            
            try:
                with open(ruta_audio, "rb") as f:
                    files = {"file": (ruta_audio, f, "audio/wav")}
                    # Inyección de contexto - whisper-1
                    dialogo_esperado = (
                        "El siguiente audio está en quechua sudamericano. "
                        "Transcribe usando el alfabeto latino. "
                        "El usuario podría decir frases como estas: "
                        "Allillanchu. Trenqa uraypin kashan. "
                        "Arí, cheqanllata purinki. "
                        "Manan karuchu. Qayllallapin kashan. "
                        "Arí­, chaymantataq paÃ±aman. "
                        "Pisqa minutollapi chayanki. "
                        "Añay. Tupananchiskama. "
                    )
                    data = {"model": "whisper-1", "prompt": dialogo_esperado}
                    
                    # Hacemos la petición a los servidores oficiales
                    respuesta = requests.post(API_URL, headers=headers, files=files, data=data)
                
                resultado = respuesta.json()
                
                if "text" in resultado:
                    texto_reconocido = resultado["text"]
                    logger.info(f"Quechua reconocido por OpenAI: {texto_reconocido}")
                elif "error" in resultado:
                    logger.error(f"Error desde el servidor de IA: {resultado['error']['message']}")
                    
            except Exception as e:
                logger.error(f"Fallo de conexiÃ³n con la API en la nube: {e}")

        if not texto_reconocido:
            self._mostrar_error_temporal(EstadoBMO.ERROR_RECONOCIMIENTO)
            return

        try:
            # El cerebro online (Google) recibe el texto en quechua y lo traduce
            traduccion = traducir_online(texto_reconocido, idioma_origen, idioma_destino)
        except ConnectionError:
            logger.error("Sin conexión a Internet para la ruta online")
            self._mostrar_error_temporal(EstadoBMO.ERROR_CONEXION)
            return

        if not traduccion:
            self._mostrar_error_temporal(EstadoBMO.ERROR_CONEXION)
            return

        self._hablar_y_finalizar(traduccion, idioma_destino)

    # Otras Utilidades
    def _hablar_y_finalizar(self, texto, idioma_destino):
        self.gestor_estado.set_estado(EstadoBMO.HABLANDO)
        hablar_texto(texto, idioma_destino, volumen=self.gestor_estado.volumen)

        self.gestor_estado.set_estado(EstadoBMO.TRADUCCION_COMPLETA)
        time.sleep(1.5)
        self.gestor_estado.set_estado(EstadoBMO.ESPERANDO)

    def _mostrar_error_temporal(self, estado_error, segundos=2.5):
        self.gestor_estado.set_estado(estado_error)
        time.sleep(segundos)
        self.gestor_estado.set_estado(EstadoBMO.ESPERANDO)


if __name__ == "__main__":
    bmo = BMOTraductor()
    bmo.iniciar()