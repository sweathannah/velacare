#include <Wire.h>
#include <LiquidCrystal_I2C.h>

// Change 0x27 to 0x3F if your LCD lights up with no text
LiquidCrystal_I2C lcd(0x27, 16, 2);

// ===== YOUR EXACT ESP32 PINS =====
const int BTN_B1     = 32; // B1: 1.Very High / YES / NEXT
const int BTN_B2     = 25; // B2: 2.Normal / NO
const int BTN_B3     = 26; // B3: SELECT CASE
const int BTN_B4     = 27; // B4: HOME / EXIT
const int BUZZER_PIN = 14; // HXD Buzzer on D14
const int LED_PIN    = 33; // LED strip transistor switch on D33

// Active-LOW buzzer logic (swap LOW/HIGH if it stays constantly on)
const int BUZZER_ON  = LOW;
const int BUZZER_OFF = HIGH;

// ===== FUNCTION PROTOTYPES =====
void showWelcome();
bool selectCaseMenu();
void runScreening(bool veryHighCase);
bool askQuestion(const char* q);
bool buttonPressed(int pin);
void waitForButton(int pin);
void beep(int times, int onMs, int offMs);

void setup() {
  Serial.begin(115200);
  Wire.begin(21, 22); // SDA = D21, SCL = D22
  lcd.init();
  lcd.backlight();

  pinMode(BTN_B1, INPUT_PULLUP);
  pinMode(BTN_B2, INPUT_PULLUP);
  pinMode(BTN_B3, INPUT_PULLUP);
  pinMode(BTN_B4, INPUT_PULLUP);

  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(BUZZER_PIN, BUZZER_OFF);

  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);

  showWelcome();
}

void loop() {
  // 1. Wait for B3 on Welcome Screen to open Case Selection
  if (buttonPressed(BTN_B3)) {
    bool veryHighCase = selectCaseMenu();
    runScreening(veryHighCase);
  }
  delay(10);
}

void showWelcome() {
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Welcome VelaCare");
  lcd.setCursor(0, 1);
  lcd.print("B3: Select Case");
}

bool selectCaseMenu() {
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("1.Very High (B1)");
  lcd.setCursor(0, 1);
  lcd.print("2.Normal    (B2)");

  while (true) {
    if (buttonPressed(BTN_B1)) {
      beep(1, 80, 50);
      return true;  // Very High Case selected
    }
    if (buttonPressed(BTN_B2)) {
      beep(1, 80, 50);
      return false; // Normal Case selected
    }
    delay(10);
  }
}

void runScreening(bool veryHighCase) {
  // --- 2. TEST FOR BP ---
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Test: BP Monitor");
  lcd.setCursor(0, 1);
  lcd.print("B1: Start BP");
  waitForButton(BTN_B1);

  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Measuring BP...");
  lcd.setCursor(0, 1);
  lcd.print("Please wait...");
  delay(2200);

  int sys = veryHighCase ? 168 : 118;
  int dia = veryHighCase ? 114 : 76;

  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("BP:");
  lcd.print(sys);
  lcd.print("/");
  lcd.print(dia);
  lcd.print(" mmHg");
  lcd.setCursor(0, 1);
  lcd.print("B1: Next (Pulse)");
  waitForButton(BTN_B1);

  // --- 3. TEST FOR PULSE OXIMETER ---
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Test: Pulse Ox");
  lcd.setCursor(0, 1);
  lcd.print("B1: Start Pulse");
  waitForButton(BTN_B1);

  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Measuring Pulse");
  lcd.setCursor(0, 1);
  lcd.print("Please wait...");
  delay(2000);

  int pulse = veryHighCase ? 102 : 74;

  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Pulse: ");
  lcd.print(pulse);
  lcd.print(" bpm");
  lcd.setCursor(0, 1);
  lcd.print("B1: Next (Urine)");
  waitForButton(BTN_B1);

  // --- 4. URINE STRIP SCAN & INITIAL PROCESSING ---
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Insert Urine");
  lcd.setCursor(0, 1);
  lcd.print("Strip  B1: Scan");
  waitForButton(BTN_B1);

  digitalWrite(LED_PIN, HIGH);
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Scanning Strip..");
  lcd.setCursor(0, 1);
  lcd.print("Processing...");
  delay(2200);
  digitalWrite(LED_PIN, LOW);

  const char* proteinLabel = veryHighCase ? "2+" : "Negative";
  bool proteinPositive = veryHighCase;

  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Prot: ");
  lcd.print(proteinLabel);
  lcd.setCursor(0, 1);
  lcd.print("B1: Questions");
  waitForButton(BTN_B1);

  // --- 5. FOLLOW-UP SYMPTOM QUESTIONS ---
  bool headache = askQuestion("Headache?");
  bool blurred  = askQuestion("Blurred vision?");
  bool belly    = askQuestion("Upper abd pain?");
  bool swelling = askQuestion("Face/hand swell?");

  int symptomCount = (headache ? 1 : 0) + (blurred ? 1 : 0) +
                     (belly ? 1 : 0) + (swelling ? 1 : 0);

  // --- 6. OVERALL PROCESSING & STORAGE ---
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Processing all");
  lcd.setCursor(0, 1);
  lcd.print("Saving data...");
  delay(2200);

  // --- 7. RESULT & BUZZER ALERT ---
  if (sys >= 160 || dia >= 110 || (sys >= 140 && proteinPositive) || symptomCount >= 2) {
    lcd.clear();
    lcd.setCursor(0, 0);
    lcd.print("RED - VERY HIGH");
    lcd.setCursor(0, 1);
    lcd.print("BP! URGENT CARE");
    beep(6, 120, 80); // Urgent scream
  } else if (sys >= 140 || dia >= 90 || proteinPositive || symptomCount == 1) {
    lcd.clear();
    lcd.setCursor(0, 0);
    lcd.print("AMBER - MOD HIGH");
    lcd.setCursor(0, 1);
    lcd.print("ATTENTION NEEDED");
    beep(3, 250, 200); // Moderate alert
  } else {
    lcd.clear();
    lcd.setCursor(0, 0);
    lcd.print("GREEN - NORMAL");
    lcd.setCursor(0, 1);
    lcd.print("BP. ALL GOOD.");
    beep(1, 150, 100); // Soft chime
  }
  delay(3200);

  // --- 8. PRINT THERMAL QR SLIP ---
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Printing QR Slip");
  lcd.setCursor(0, 1);
  lcd.print("Check site srvr");
  delay(3200);

  // --- 9. EXIT / GO BACK HOME ---
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("Done! Saved.");
  lcd.setCursor(0, 1);
  lcd.print("B4: Home / Exit");
  waitForButton(BTN_B4);
  showWelcome();
}

// ===== HELPER FUNCTIONS =====
bool askQuestion(const char* q) {
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print(q);
  lcd.setCursor(0, 1);
  lcd.print("B1:YES   B2:NO");
  while (true) {
    if (buttonPressed(BTN_B1)) return true;
    if (buttonPressed(BTN_B2)) return false;
    delay(10);
  }
}

bool buttonPressed(int pin) {
  if (digitalRead(pin) == LOW) {
    delay(40);
    if (digitalRead(pin) == LOW) {
      while (digitalRead(pin) == LOW) {
        delay(10);
      }
      return true;
    }
  }
  return false;
}

void waitForButton(int pin) {
  while (!buttonPressed(pin)) {
    delay(15);
  }
}

void beep(int times, int onMs, int offMs) {
  for (int i = 0; i < times; i++) {
    digitalWrite(BUZZER_PIN, BUZZER_ON);
    delay(onMs);
    digitalWrite(BUZZER_PIN, BUZZER_OFF);
    delay(offMs);
  }
}