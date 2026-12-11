#include <ESP8266WiFi.h>
#include <ESP8266HTTPClient.h>
#include <WiFiClient.h>

// ==================== ตั้งค่าก่อนอัปโหลด ====================
const int NODE_ID = 1;                         // เปลี่ยนเลขเป็น 1, 2, 3, 4, 5 สำหรับแต่ละบอร์ด
const char* WIFI_SSID = "HEREWIFI";            // ชื่อ Wi-Fi วงเดียวกับคอมพิวเตอร์
const char* WIFI_PASS = "81882168324a";        // รหัสผ่าน Wi-Fi
const char* SERVER_IP = "192.168.1.135";       // IPv4 ของคอมพิวเตอร์ที่รัน app.py
const int SERVER_PORT = 5000;
// =========================================================

// กำหนดขา GPIO (NodeMCU)
const int BTN_PIN_EXT   = D5; // ต่อปุ่มกดภายนอกเข้า D5 กับ GND
const int BTN_PIN_BOARD = D3; // ปุ่ม FLASH บนตัวบอร์ด

const int LED_R_PIN = D1;     // สีแดง
const int LED_G_PIN = D2;     // สีเขียว
const int LED_B_PIN = D6;     // สีน้ำเงิน

const unsigned long DEBOUNCE_MS = 25;

WiFiClient wifiClient;
HTTPClient http;

bool serverConnected = false;
bool inGame = false;
String currentColor = "none";
int currentRoundToken = 0;

unsigned long lightStartMillis = 0;
unsigned long lastSyncMillis = 0;
unsigned long lastServerOkMillis = 0;

void setLedColor(String color) {
  digitalWrite(LED_R_PIN, LOW);
  digitalWrite(LED_G_PIN, LOW);
  digitalWrite(LED_B_PIN, LOW);

  if (color == "red") {
    digitalWrite(LED_R_PIN, HIGH);
  } else if (color == "green") {
    digitalWrite(LED_G_PIN, HIGH);
  } else if (color == "blue") {
    digitalWrite(LED_B_PIN, HIGH);
  } else if (color == "yellow") {
    digitalWrite(LED_R_PIN, HIGH);
    digitalWrite(LED_G_PIN, HIGH);
  } else if (color == "purple") {
    digitalWrite(LED_R_PIN, HIGH);
    digitalWrite(LED_B_PIN, HIGH);
  }
}

// จัดการไฟแสดงผลตามสถานะทั้งหมด
void applyDisplay() {
  if (!serverConnected) {
    // ยังเชื่อมต่อ Wi-Fi หรือเซิร์ฟเวอร์ไม่ได้ -> สีแดงค้าง
    setLedColor("red");
    digitalWrite(LED_BUILTIN, HIGH); // ดับไฟบนบอร์ด
  } else if (!inGame) {
    // เชื่อมต่อสำเร็จและรอเริ่มเกม -> สีน้ำเงินค้าง
    setLedColor("blue");
    digitalWrite(LED_BUILTIN, LOW);  // ติดไฟบนบอร์ด
  } else {
    // อยู่ในช่วงนับถอยหลังหรือกำลังเล่นเกม -> แสดงสีตรงกับหน้าเว็บ
    setLedColor(currentColor);
    digitalWrite(LED_BUILTIN, (currentColor == "none") ? HIGH : LOW);
  }
}

bool isButtonPressed() {
  if (digitalRead(BTN_PIN_EXT) == LOW || digitalRead(BTN_PIN_BOARD) == LOW) {
    delay(DEBOUNCE_MS);
    if (digitalRead(BTN_PIN_EXT) == LOW || digitalRead(BTN_PIN_BOARD) == LOW) {
      return true;
    }
  }
  return false;
}

void fetchStateFromServer() {
  String url = "http://" + String(SERVER_IP) + ":" + String(SERVER_PORT) + "/api/device/state/" + String(NODE_ID);
  http.setReuse(true);
  http.setTimeout(1000);

  if (http.begin(wifiClient, url)) {
    int httpCode = http.GET();
    if (httpCode == 200) {
      String payload = http.getString();

      // ดึงค่า color
      String newColor = "none";
      int cIdx = payload.indexOf("\"color\"");
      if (cIdx != -1) {
        int colon = payload.indexOf(":", cIdx);
        int q1 = payload.indexOf("\"", colon + 1);
        int q2 = payload.indexOf("\"", q1 + 1);
        if (q1 != -1 && q2 != -1) {
          newColor = payload.substring(q1 + 1, q2);
        }
      }

      // ดึงค่า round_token
      int newToken = 0;
      int tIdx = payload.indexOf("\"round_token\"");
      if (tIdx != -1) {
        int colon = payload.indexOf(":", tIdx);
        if (colon != -1) {
          newToken = payload.substring(colon + 1).toInt();
        }
      }

      // ดึงค่า in_game
      bool newInGame = (payload.indexOf("\"in_game\":true") != -1 ||
                        payload.indexOf("\"in_game\": true") != -1);

      bool wasConnected = serverConnected;
      serverConnected = true;
      lastServerOkMillis = millis();

      if (!wasConnected || newInGame != inGame || newColor != currentColor || newToken != currentRoundToken) {
        inGame = newInGame;
        currentColor = newColor;
        currentRoundToken = newToken;
        applyDisplay();

        if (inGame && currentColor != "none" && currentRoundToken > 0) {
          lightStartMillis = millis();
        }
      }
    } else {
      // เชื่อมต่อเซิร์ฟเวอร์ไม่ได้เกิน 2 วินาที -> สลับเป็นไฟแดง
      if (!serverConnected || (millis() - lastServerOkMillis > 2000)) {
        serverConnected = false;
        inGame = false;
        currentColor = "none";
        currentRoundToken = 0;
        applyDisplay();
      }
    }
    http.end();
  }
}

void sendHitToServer(unsigned long reactionMs, int token) {
  String url = "http://" + String(SERVER_IP) + ":" + String(SERVER_PORT) + "/api/device/hit";
  if (http.begin(wifiClient, url)) {
    http.addHeader("Content-Type", "application/json");
    String body = "{\"node_id\":" + String(NODE_ID) +
                  ",\"reaction_time_ms\":" + String(reactionMs) +
                  ",\"round_token\":" + String(token) + "}";
    http.POST(body);
    http.end();
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(BTN_PIN_EXT, INPUT_PULLUP);
  pinMode(BTN_PIN_BOARD, INPUT_PULLUP);
  pinMode(LED_R_PIN, OUTPUT);
  pinMode(LED_G_PIN, OUTPUT);
  pinMode(LED_B_PIN, OUTPUT);
  pinMode(LED_BUILTIN, OUTPUT);

  // เปิดเครื่องมาให้ขึ้นสีแดงทันทีจนกว่าจะเชื่อม Wi-Fi และเซิร์ฟเวอร์ติด
  serverConnected = false;
  inGame = false;
  applyDisplay();

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Connecting WiFi");
}

void loop() {
  // ถ้า Wi-Fi ยังไม่ต่อหรือหลุด -> แสดงสีแดงค้างและรอต่อใหม่
  if (WiFi.status() != WL_CONNECTED) {
    if (serverConnected) {
      serverConnected = false;
      inGame = false;
      currentColor = "none";
      currentRoundToken = 0;
    }
    applyDisplay();
    delay(200);
    return;
  }

  unsigned long now = millis();

  // ช่วงเล่นเกมจริงและไฟติดอยู่ -> ตรวจปุ่มกดทุก 1ms
  if (inGame && currentColor != "none" && currentRoundToken > 0) {
    if (isButtonPressed()) {
      unsigned long reactionTime = millis() - lightStartMillis;
      int hitToken = currentRoundToken;

      currentColor = "none";
      currentRoundToken = 0;
      applyDisplay();

      Serial.println("HIT! Time: " + String(reactionTime) + " ms");
      sendHitToServer(reactionTime, hitToken);

      while (digitalRead(BTN_PIN_EXT) == LOW || digitalRead(BTN_PIN_BOARD) == LOW) {
        delay(5);
      }
      return;
    }

    if (now - lastSyncMillis >= 120) {
      lastSyncMillis = now;
      fetchStateFromServer();
    }
    delay(1);
  } else {
    // ช่วงรอเชื่อมต่อ / รอเริ่มเกม / ช่วงนับถอยหลัง -> ซิงก์ทุก 35ms เพื่อให้ไฟนับถอยหลังขึ้นพร้อมหน้าเว็บ
    if (now - lastSyncMillis >= 35) {
      lastSyncMillis = now;
      fetchStateFromServer();
    }
    delay(5);
  }
}