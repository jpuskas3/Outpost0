// ─────────────────────────────────────────────
// Outpost Conductor Firmware v0.1.0
// Arduino Uno — sole orchestration authority
// Holds compiled directive matrix in EEPROM
// Evaluates conditions, fires cues, reports over serial
// ─────────────────────────────────────────────

#include <EEPROM.h>
#include <ArduinoJson.h>

#define MAX_ROWS        20
#define SERIAL_BAUD     9600
#define HEARTBEAT_MS    60000
#define EEPROM_MAGIC    0xAB
#define EEPROM_ADDR     0

struct MatrixRow {
  uint8_t  gpio;
  uint8_t  action;
  uint16_t duration_ms;
  uint8_t  sensor_pin;
  float    threshold;
  uint8_t  comparator;
  uint32_t trigger_time;
  bool     fired;
  bool     enabled;
};

struct Matrix {
  uint8_t    magic;
  uint8_t    version;
  uint8_t    row_count;
  char       directive_id[37];
  uint32_t   loaded_at;
  MatrixRow  rows[MAX_ROWS];
};

Matrix matrix;
uint32_t lastHeartbeat = 0;
uint32_t loadTime      = 0;
bool     matrixLoaded  = false;

void saveToEEPROM() {
  matrix.magic = EEPROM_MAGIC;
  EEPROM.put(EEPROM_ADDR, matrix);
}

bool loadFromEEPROM() {
  Matrix temp;
  EEPROM.get(EEPROM_ADDR, temp);
  if (temp.magic != EEPROM_MAGIC) return false;
  matrix = temp;
  return true;
}

void clearEEPROM() {
  Matrix empty;
  memset(&empty, 0, sizeof(empty));
  EEPROM.put(EEPROM_ADDR, empty);
}

void emitEvent(const char* event, int row, uint8_t gpio,
               const char* condition, float value) {
  Serial.print(F("{\"event\":\""));
  Serial.print(event);
  Serial.print(F("\",\"row\":"));
  Serial.print(row);
  Serial.print(F(",\"gpio\":"));
  Serial.print(gpio);
  Serial.print(F(",\"condition\":\""));
  Serial.print(condition);
  Serial.print(F("\",\"value\":"));
  Serial.print(value, 2);
  Serial.print(F(",\"directive_id\":\""));
  Serial.print(matrix.directive_id);
  Serial.println(F("\"}"));
}

void emitHeartbeat() {
  Serial.print(F("{\"event\":\"heartbeat\",\"uptime_ms\":"));
  Serial.print(millis());
  Serial.print(F(",\"matrix_loaded\":"));
  Serial.print(matrixLoaded ? "true" : "false");
  Serial.print(F(",\"rows\":"));
  Serial.print(matrixLoaded ? matrix.row_count : 0);
  Serial.println(F("}"));
}

void emitMatrixLoaded() {
  Serial.print(F("{\"event\":\"matrix_loaded\",\"directive_id\":\""));
  Serial.print(matrix.directive_id);
  Serial.print(F("\",\"rows\":"));
  Serial.print(matrix.row_count);
  Serial.println(F("}"));
}

void emitMatrixComplete(int fired, int total) {
  Serial.print(F("{\"event\":\"matrix_complete\",\"rows_fired\":"));
  Serial.print(fired);
  Serial.print(F(",\"rows_total\":"));
  Serial.print(total);
  Serial.print(F(",\"directive_id\":\""));
  Serial.print(matrix.directive_id);
  Serial.println(F("\"}"));
}

void emitReady() {
  Serial.println(F("{\"event\":\"conductor_ready\",\"version\":\"0.1.0\"}"));
}

bool evaluateRow(MatrixRow& row) {
  if (!row.enabled || row.fired) return false;
  float value = 0.0;
  bool  result = false;
  if (row.comparator == 3) {
    uint32_t elapsed = millis() - loadTime;
    value = (float)elapsed;
    result = (elapsed >= row.trigger_time);
  } else if (row.sensor_pin != 255) {
    value = analogRead(row.sensor_pin) * (5.0 / 1023.0);
    switch (row.comparator) {
      case 0: result = (value >  row.threshold); break;
      case 1: result = (value <  row.threshold); break;
      case 2: result = (abs(value - row.threshold) < 0.05); break;
    }
  } else {
    return false;
  }
  return result;
}

int runMatrix() {
  if (!matrixLoaded || matrix.row_count == 0) return 0;
  int fired = 0;
  for (int i = 0; i < matrix.row_count; i++) {
    MatrixRow& row = matrix.rows[i];
    if (!row.enabled || row.fired) continue;
    bool triggered = evaluateRow(row);
    if (triggered) {
      switch (row.action) {
        case 0: digitalWrite(row.gpio, LOW);  break;
        case 1: digitalWrite(row.gpio, HIGH); break;
        case 2:
          digitalWrite(row.gpio, HIGH);
          delay(row.duration_ms);
          digitalWrite(row.gpio, LOW);
          break;
      }
      row.fired = true;
      fired++;
      char condition[32];
      snprintf(condition, sizeof(condition), "triggered");
      emitEvent("cue_fired", i, row.gpio, condition,
                row.sensor_pin != 255
                  ? analogRead(row.sensor_pin) * (5.0 / 1023.0)
                  : (float)(millis() - loadTime));
    }
  }
  return fired;
}

String serialBuffer = "";

void parseCommand(String cmd) {
  cmd.trim();
  if (cmd == "PING") {
    Serial.println(F("{\"event\":\"pong\"}"));
    return;
  }
  if (cmd == "STATUS") {
    emitHeartbeat();
    return;
  }
  if (cmd == "CLEAR") {
    clearEEPROM();
    matrixLoaded = false;
    memset(&matrix, 0, sizeof(matrix));
    Serial.println(F("{\"event\":\"matrix_cleared\"}"));
    return;
  }
  if (cmd.startsWith("LOAD:")) {
    String json = cmd.substring(5);
    StaticJsonDocument<2048> doc;
    DeserializationError err = deserializeJson(doc, json);
    if (err) {
      Serial.print(F("{\"event\":\"load_error\",\"reason\":\""));
      Serial.print(err.c_str());
      Serial.println(F("\"}"));
      return;
    }
    const char* did = doc["directive_id"] | "unknown";
    strncpy(matrix.directive_id, did, 36);
    matrix.directive_id[36] = '\0';
    matrix.version   = doc["version"]   | 1;
    matrix.row_count = 0;
    JsonArray rows = doc["rows"].as<JsonArray>();
    for (JsonObject row : rows) {
      if (matrix.row_count >= MAX_ROWS) break;
      MatrixRow& r      = matrix.rows[matrix.row_count];
      r.gpio            = row["gpio"]         | 13;
      r.action          = row["action"]       | 1;
      r.duration_ms     = row["duration_ms"]  | 1000;
      r.sensor_pin      = row["sensor_pin"]   | 255;
      r.threshold       = row["threshold"]    | 0.0f;
      r.comparator      = row["comparator"]   | 3;
      r.trigger_time    = row["trigger_time"] | 0;
      r.fired           = false;
      r.enabled         = true;
      pinMode(r.gpio, OUTPUT);
      matrix.row_count++;
    }
    loadTime         = millis();
    matrix.loaded_at = loadTime;
    matrixLoaded     = true;
    saveToEEPROM();
    emitMatrixLoaded();
  }
}

void readSerial() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      if (serialBuffer.length() > 0) {
        parseCommand(serialBuffer);
        serialBuffer = "";
      }
    } else {
      serialBuffer += c;
    }
  }
}

void setup() {
  Serial.begin(SERIAL_BAUD);
  delay(500);
  pinMode(LED_BUILTIN, OUTPUT);
  if (loadFromEEPROM()) {
    matrixLoaded = true;
    loadTime     = millis();
    for (int i = 0; i < matrix.row_count; i++) {
      if (matrix.rows[i].enabled) {
        pinMode(matrix.rows[i].gpio, OUTPUT);
      }
    }
    emitMatrixLoaded();
  }
  emitReady();
}

void loop() {
  readSerial();
  if (matrixLoaded) {
    int fired = runMatrix();
    bool allFired = true;
    for (int i = 0; i < matrix.row_count; i++) {
      if (matrix.rows[i].enabled && !matrix.rows[i].fired) {
        allFired = false;
        break;
      }
    }
    if (allFired && matrix.row_count > 0) {
      int total = matrix.row_count;
      emitMatrixComplete(total, total);
      for (int i = 0; i < matrix.row_count; i++) {
        matrix.rows[i].fired = false;
      }
      loadTime = millis();
    }
  } else {
    digitalWrite(LED_BUILTIN, HIGH);
    delay(100);
    digitalWrite(LED_BUILTIN, LOW);
    delay(900);
  }
  if (millis() - lastHeartbeat >= HEARTBEAT_MS) {
    emitHeartbeat();
    lastHeartbeat = millis();
  }
}