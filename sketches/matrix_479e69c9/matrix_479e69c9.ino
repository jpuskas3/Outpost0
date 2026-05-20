
// Outpost Arduino Conductor
// Matrix version: 0.0.1-test
// Directive: test-001
// Generated: 2026-03-23T18:27:58.744472+00:00

void setup() {
  Serial.begin(9600);
  pinMode(LED_BUILTIN, OUTPUT);
  Serial.println("{\"event\":\"matrix_loaded\",\"version\":\"0.0.1-test\",\"rows\":0}");
}

void loop() {
  unsigned long uptime = millis();
  // Heartbeat every 60 seconds
  if (uptime % 60000 < 100) {
    Serial.println("{\"event\":\"heartbeat\",\"uptime_ms\":" + String(uptime) + "}");
  }

  // Default heartbeat — no matrix loaded
  digitalWrite(LED_BUILTIN, HIGH);
  delay(1000);
  digitalWrite(LED_BUILTIN, LOW);
  delay(1000);

  // Report matrix complete each full cycle
  Serial.println("{\"event\":\"matrix_complete\",\"rows_fired\":0,\"rows_total\":0}");
  delay(500);
}
