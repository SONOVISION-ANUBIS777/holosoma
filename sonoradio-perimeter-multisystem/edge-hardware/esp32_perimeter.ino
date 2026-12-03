/* SonoRadio Perimeter — nodo ESP32 real
   Lee sensores (PIR + micrófono analógico) y publica eventos al orquestador
   por HTTP POST a /api/events. Configura WiFi, zona y GPS en wifi.h o aquí.
   Librerías: WiFi.h y HTTPClient (incluidas con el core ESP32 de Arduino). */

#include <WiFi.h>
#include <HTTPClient.h>

// ---------------- CONFIGURA ESTO ----------------
const char* WIFI_SSID = "TU_RED_WIFI";
const char* WIFI_PASS = "TU_CLAVE_WIFI";
const char* ORQUESTADOR = "http://192.168.1.10:8080";  // IP del orquestador FastAPI

const char* ZONA = "porton";      // zona física de este nodo
const float GPS_LAT = 19.432608;  // posición real del nodo
const float GPS_LON = -99.133208;
const char* ROL = "unknown_intruder";  // visitor | provider | resident | unknown_intruder
// ------------------------------------------------

const int PIN_PIR = 13;        // sensor de movimiento PIR (OUT)
const int PIN_MIC = 34;        // micrófono analógico (opcional, ADC)
const int UMBRAL_RUIDO = 3200; // ajusta según tu micrófono
const int CALMA_MS = 20000;    // no reenviar el mismo evento antes de 20 s

unsigned long ultimoEnvio = 0;

void conectarWiFi() {
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) {
    delay(400);
    Serial.print(".");
  }
  Serial.printf("\nWiFi OK: %s\n", WiFi.localIP().toString().c_str());
}

void enviarEvento(const char* severidad, float confianza, const char* detalle) {
  if (WiFi.status() != WL_CONNECTED) conectarWiFi();
  HTTPClient http;
  http.begin(String(ORQUESTADOR) + "/api/events");
  http.addHeader("Content-Type", "application/json");
  String cuerpo = String("{\"zone\":\"") + ZONA +
                  "\",\"role_context\":\"" + ROL +
                  "\",\"severity\":\"" + severidad +
                  "\",\"confidence\":" + String(confianza, 2) +
                  ",\"detail\":\"" + detalle + " (ESP32 " + String(ZONA) + ")" +
                  "\",\"lat\":" + String(GPS_LAT, 6) +
                  ",\"lon\":" + String(GPS_LON, 6) + "}";
  int codigo = http.POST(cuerpo);
  Serial.printf("Evento %s -> HTTP %d\n", severidad, codigo);
  http.end();
  ultimoEnvio = millis();
}

void registrarNodo() {
  // La conciencia del sistema conoce este nodo: aparece en el mapa de inmersión
  HTTPClient http;
  http.begin(String(ORQUESTADOR) + "/api/nodos/registrar");
  http.addHeader("Content-Type", "application/json");
  String cuerpo = String("{\"id\":\"esp32-\"") + ZONA +
                   "\",\"tipo\":\"esp32\",\"zona\":\"" + ZONA +
                   "\",\"lat\":" + String(GPS_LAT, 6) +
                   ",\"lon\":" + String(GPS_LON, 6) +
                   ",\"capacidades\":[\"pir\",\"microfono\"]}";
  int codigo = http.POST(cuerpo);
  Serial.printf("Registro de nodo -> HTTP %d\n", codigo);
  http.end();
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_PIR, INPUT);
  conectarWiFi();
  registrarNodo();
}

void loop() {
  bool movimiento = digitalRead(PIN_PIR) == HIGH;
  int ruido = analogRead(PIN_MIC);

  if (movimiento && millis() - ultimoEnvio > CALMA_MS) {
    enviarEvento("medium", 0.75, "Movimiento detectado por PIR");
  } else if (ruido > UMBRAL_RUIDO && millis() - ultimoEnvio > CALMA_MS) {
    enviarEvento("low", 0.5, "Ruido fuerte detectado");
  }

  if (Serial.available()) {           // botón de pánico por consola serial
    char c = Serial.read();
    if (c == 'e') enviarEvento("emergency", 1.0, "Botón de pánico del nodo");
  }
  delay(200);
}
