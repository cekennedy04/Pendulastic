// Encoder pendulum logger. One sketch for any Arduino-compatible board.
// Talks to encoder_fixture_hub.py over USB serial.
//
// STATUS (2026-12-08): compiles for the boards listed in docs/bench/ENCODER_PENDULUM_PILOT_RUN_SHEET.md
// and its logic is exercised on a simulated board (tests/test_encoder_firmware_host.py).
// NOT YET RUN ON A REAL BOARD.
//
// What it does: counts a two-channel (A/B) quadrature encoder on two interrupt pins and sends
// the count with the board's own microsecond clock at a fixed rate. Nothing else.
//
// It uses only the core Arduino functions (no extra libraries), so the same file builds for
// AVR boards (Uno, Nano, Mega, Leonardo), Uno R4, Teensy, ESP32, ESP8266, RP2040, SAMD.
//
// Wiring: encoder supply and ground, then A and B to two pins that can raise an interrupt.
// The sketch switches on the board's internal pull-ups, which is what an open-collector
// encoder needs. On a 3.3 V board (Teensy 4, ESP32, ESP8266, RP2040, SAMD) the two signal
// pins must never see 5 V: if there are external pull-ups they must go to 3.3 V. Uno, Nano,
// Mega, Leonardo and Uno R4 are 5 V boards and take either.
// On Uno and Nano only pins 2 and 3 can raise an interrupt; use those.
// Default pins are 2 and 3 (18 and 19 on a classic ESP32, 4 and 5 on other ESP boards).
// "a<A>,<B>" changes them at once and stores them where the board has storage.
//
// Lines sent ('\n' ended):
//   # pendulastic-board fw=1.2.0 board=uno cpr=2400 rate=500 pins=2,3 cfg=default missed=0 invalid=0 tok=0 sum=<sum>
//                                   at start and in reply to "i". tok is the number the hub gave with
//                                   its last "z<tok>"; it is 0 again after any restart, which is how
//                                   the hub knows the count no longer starts from its zero
//   S,<t_us>,<count>,<sum>          every sample. t_us is micros(): 32 bits, wraps after 71.6 min;
//                                   the hub carries the wraps
//   P,<id>,<t_us>,<sum>             reply to "p<id>"
//   Z,<tok>,<t_us>,<sum>            reply to "z<tok>": the count is now 0
//                                   <sum> is the sum of the characters before its comma, modulo 256:
//                                   a line damaged on a plain serial link is dropped, not believed
//   F,<pin>,<changes> ... F,done    reply to "f"
//   A,<A>,<B>,stored|session        reply to "a<A>,<B>"       E,<text>   a refused command
// Commands ('\n' ended): "p<id>" ping, "z<tok>" zero the count, "i" header, "f" find pins, "a<A>,<B>" set pins.
//
// Two health counters, both in the header line:
//   missed   samples that were skipped because the loop ran late (the stream has a hole there)
//   invalid  times both channels changed between two looks: an edge was lost or a noise spike
//            arrived. The count is then uncertain by 2 per event. A clean signal gives 0.

#include <Arduino.h>

#define FW_VERSION "1.2.0"

const long COUNTS_PER_REV = 2400;          // 600 pulses per turn x 4 edges
const unsigned long BAUD = 500000UL;       // exact on 16 MHz AVR; ignored by native-USB boards

#if defined(__AVR__)
const unsigned long RATE_HZ = 500;         // an 8-bit board cannot format and send 1000 lines a second with margin
#else
const unsigned long RATE_HZ = 1000;
#endif
const unsigned long PERIOD_US = 1000000UL / RATE_HZ;

#if defined(CONFIG_IDF_TARGET_ESP32)
const int DEFAULT_A = 18, DEFAULT_B = 19;
#elif defined(ESP32) || defined(ESP8266)
const int DEFAULT_A = 4, DEFAULT_B = 5;
#else
const int DEFAULT_A = 2, DEFAULT_B = 3;
#endif

#if !defined(IRAM_ATTR) && defined(ICACHE_RAM_ATTR)
#define IRAM_ATTR ICACHE_RAM_ATTR          // older ESP8266 cores
#endif
#ifndef IRAM_ATTR
#define IRAM_ATTR
#endif
#ifndef DRAM_ATTR
#define DRAM_ATTR
#endif
#ifndef NOT_AN_INTERRUPT
#define NOT_AN_INTERRUPT -1
#endif

// ---- pin storage: only where the core has an EEPROM (or an emulated one) ----
#if defined(ARDUINO_ARCH_SAMD) || defined(ARDUINO_ARCH_MBED) || defined(ARDUINO_ARCH_NRF52)
#define HAVE_STORE 0
#else
#include <EEPROM.h>
#define HAVE_STORE 1
#endif
#if defined(ESP32) || defined(ESP8266) || defined(ARDUINO_ARCH_RP2040)
#define STORE_NEEDS_COMMIT 1
#else
#define STORE_NEEDS_COMMIT 0
#endif
const uint8_t STORE_MAGIC = 0xE8;

// ---- the pin search needs to know which pins are safe to touch ----
#if defined(NUM_DIGITAL_PINS) && !(defined(ESP32) && !defined(CONFIG_IDF_TARGET_ESP32))
#define CAN_FIND 1
#else
#define CAN_FIND 0
#endif

int pin_a = DEFAULT_A, pin_b = DEFAULT_B;
const char *cfg = "default";

volatile long count = 0;
unsigned long token = 0;                   // from the hub's last "z<tok>"; 0 since this start
volatile uint8_t prev_state = 0;
volatile unsigned long invalid = 0;
unsigned long missed = 0;
uint32_t next_us = 0;

// prev state (A,B) in bits 3..2, new state in bits 1..0. One step either way is +1 or -1;
// no change is 0; both channels changed is 0 and is counted as invalid.
static const int8_t DRAM_ATTR QDEC[16] = {0, 1, -1, 0, -1, 0, 0, 1, 1, 0, 0, -1, 0, -1, 1, 0};

void IRAM_ATTR on_edge() {
  uint8_t s = (uint8_t)((digitalRead(pin_a) ? 2 : 0) | (digitalRead(pin_b) ? 1 : 0));
  int8_t d = QDEC[(uint8_t)((prev_state << 2) | s)];
  if (d) count += d;
  else if (s != prev_state) invalid++;
  prev_state = s;
}

static bool can_interrupt(int p) {
  if (p < 0) return false;
#ifdef NUM_DIGITAL_PINS
  if (p >= (int)NUM_DIGITAL_PINS) return false;
#endif
  return (int)digitalPinToInterrupt(p) != (int)NOT_AN_INTERRUPT;
}

// Pins this sketch must leave alone: the light, the serial port, an ESP module's flash.
static bool reserved_pin(int p) {
#ifdef LED_BUILTIN
  if (p == (int)LED_BUILTIN) return true;
#endif
#if defined(__AVR__) && !defined(USBCON)
  if (p == 0 || p == 1) return true;
#endif
#if defined(CONFIG_IDF_TARGET_ESP32) || defined(ESP8266)
  if (p == 1 || p == 3 || (p >= 6 && p <= 11)) return true;       // serial port, module flash
#endif
#if defined(CONFIG_IDF_TARGET_ESP32)
  // 16, 17: flash or memory inside some modules. 20, 24, 28-31: not real pins.
  // 34-39: inputs with no pull-up, which an open-collector encoder cannot drive.
  if (p == 16 || p == 17 || p == 20 || p == 24 || (p >= 28 && p <= 31) || p >= 34) return true;
#endif
#if defined(ARDUINO_ARCH_RP2040)
  if (p == 23 || p == 24 || p == 25 || p == 29) return true;      // power, light and radio pins on Pico boards
#endif
  return false;
}

static bool usable_pin(int p) { return can_interrupt(p) && !reserved_pin(p); }

static void attach_pins() {
  pinMode(pin_a, INPUT_PULLUP);
  pinMode(pin_b, INPUT_PULLUP);
  noInterrupts();
  prev_state = (uint8_t)((digitalRead(pin_a) ? 2 : 0) | (digitalRead(pin_b) ? 1 : 0));
  interrupts();
  attachInterrupt(digitalPinToInterrupt(pin_a), on_edge, CHANGE);
  attachInterrupt(digitalPinToInterrupt(pin_b), on_edge, CHANGE);
}

static long read_count() {
  noInterrupts();
  long c = count;
  interrupts();
  return c;
}

static unsigned long read_invalid() {
  noInterrupts();
  unsigned long v = invalid;
  interrupts();
  return v;
}

// Decimal text of v at p; returns the end. No printf: it is missing or slow on small boards.
static char *put_u32(char *p, uint32_t v) {
  char tmp[10];
  uint8_t n = 0;
  do { tmp[n++] = (char)('0' + (v % 10)); v /= 10; } while (v);
  while (n) *p++ = tmp[--n];
  return p;
}

static char *put_i32(char *p, long v) {
  if (v < 0) { *p++ = '-'; return put_u32(p, (uint32_t)(-(v + 1)) + 1u); }
  return put_u32(p, (uint32_t)v);
}

static void send_pair(char tag, uint32_t a_is_unsigned, long b, bool b_signed, const char *id) {
  char line[48];
  char *p = line;
  *p++ = tag;
  *p++ = ',';
  if (id) {                                   // P,<id>,<t_us>
    while (*id && p < line + 16) *p++ = *id++;
    *p++ = ',';
    p = put_u32(p, a_is_unsigned);
  } else {                                    // S,<t_us>,<count>
    p = put_u32(p, a_is_unsigned);
    *p++ = ',';
    p = b_signed ? put_i32(p, b) : put_u32(p, (uint32_t)b);
  }
  uint8_t sum = 0;                            // of everything so far; the hub checks it
  for (const char *q = line; q < p; q++) sum = (uint8_t)(sum + (uint8_t)*q);
  *p++ = ',';
  p = put_u32(p, sum);
  *p++ = '\n';
  Serial.write((const uint8_t *)line, (size_t)(p - line));
}

// The header is sent in pieces; each piece is added to its check sum as it goes.
static uint8_t head_sum;
static void emit(const char *s) {
  size_t n = 0;
  for (; s[n]; n++) head_sum = (uint8_t)(head_sum + (uint8_t)s[n]);
  Serial.write((const uint8_t *)s, n);
}
static void emit_u(unsigned long v) {
  char b[12];
  *put_u32(b, (uint32_t)v) = 0;
  emit(b);
}

static void emit_board() {
#if defined(ARDUINO_TEENSY40)
  emit("teensy40");
#elif defined(ARDUINO_TEENSY41)
  emit("teensy41");
#elif defined(TEENSYDUINO)
  emit("teensy");
#elif defined(ARDUINO_AVR_UNO)
  emit("uno");
#elif defined(ARDUINO_AVR_NANO)
  emit("nano");
#elif defined(ARDUINO_AVR_MEGA2560)
  emit("mega");
#elif defined(ARDUINO_AVR_LEONARDO)
  emit("leonardo");
#elif defined(ARDUINO_BOARD)
  for (const char *s = ARDUINO_BOARD; *s; s++) {
    char c[2] = {(char)(*s == ' ' ? '_' : *s), 0};
    emit(c);
  }
#elif defined(__AVR__)
  emit("avr");
#else
  emit("unknown");
#endif
}

static void header() {
  head_sum = 0;
  emit("# pendulastic-board fw=" FW_VERSION " board=");
  emit_board();
  emit(" cpr=");
  emit_u((unsigned long)COUNTS_PER_REV);
  emit(" rate=");
  emit_u(RATE_HZ);
  emit(" pins=");
  emit_u((unsigned long)pin_a);
  emit(",");
  emit_u((unsigned long)pin_b);
  emit(" cfg=");
  emit(cfg);
  emit(" missed=");
  emit_u(missed);
  emit(" invalid=");
  emit_u(read_invalid());
  emit(" tok=");
  emit_u(token);
  uint8_t sum = head_sum;                     // of everything before " sum="
  Serial.print(F(" sum="));
  Serial.println(sum);
}

// Watch every safe pin for five seconds while the encoder is turned by hand.
static void find_pins() {
#if CAN_FIND
  static uint8_t level[NUM_DIGITAL_PINS];
  static uint16_t changes[NUM_DIGITAL_PINS];
  for (int p = 0; p < (int)NUM_DIGITAL_PINS; p++) {
    changes[p] = 0;
    if (!usable_pin(p)) continue;
    if (p != pin_a && p != pin_b) pinMode(p, INPUT_PULLUP);
    level[p] = (uint8_t)digitalRead(p);
  }
  uint32_t t0 = millis();
  while ((uint32_t)(millis() - t0) < 5000UL) {
    for (int p = 0; p < (int)NUM_DIGITAL_PINS; p++) {
      if (!usable_pin(p)) continue;
      uint8_t v = (uint8_t)digitalRead(p);
      if (v != level[p]) {
        level[p] = v;
        if (changes[p] < 65535u) changes[p]++;
      }
    }
    yield();
  }
  for (int p = 0; p < (int)NUM_DIGITAL_PINS; p++) {
    if (!usable_pin(p)) continue;
    if (p != pin_a && p != pin_b) pinMode(p, INPUT);      // leave the board as it was found
    if (changes[p] > 0) {
      Serial.print(F("F,"));
      Serial.print(p);
      Serial.print(',');
      Serial.println(changes[p]);
    }
  }
#else
  Serial.println(F("E,the pin search is not available on this board: give the pins with a<A>,<B>"));
#endif
  Serial.println(F("F,done"));
  next_us = micros() + PERIOD_US;             // the search is not a string of missed samples
}

static void set_pins(const char *arg) {
  const char *comma = strchr(arg, ',');
  int a = atoi(arg), b = comma ? atoi(comma + 1) : -1;
  bool digits = comma && arg[0] >= '0' && arg[0] <= '9' && comma[1] >= '0' && comma[1] <= '9';
  if (!digits || a == b || !usable_pin(a) || !usable_pin(b)) {
    Serial.println(F("E,bad pins: two different pins that can raise an interrupt and are not the light or the serial port"));
    return;
  }
  detachInterrupt(digitalPinToInterrupt(pin_a));
  detachInterrupt(digitalPinToInterrupt(pin_b));
  pin_a = a;
  pin_b = b;
  attach_pins();
#if HAVE_STORE
  EEPROM.write(0, STORE_MAGIC);
  EEPROM.write(1, (uint8_t)a);
  EEPROM.write(2, (uint8_t)b);
#if STORE_NEEDS_COMMIT
  EEPROM.commit();
#endif
  cfg = "stored";
#else
  cfg = "session";                            // this board forgets them at power-off
#endif
  Serial.print(F("A,"));
  Serial.print(a);
  Serial.print(',');
  Serial.print(b);
  Serial.print(',');
  Serial.println(cfg);
}

void setup() {
  Serial.begin(BAUD);
  uint32_t t0 = millis();
  while (!Serial && (uint32_t)(millis() - t0) < 3000UL) {}
#if HAVE_STORE
#if STORE_NEEDS_COMMIT
  EEPROM.begin(16);
#endif
  if (EEPROM.read(0) == STORE_MAGIC) {
    int a = EEPROM.read(1), b = EEPROM.read(2);
    if (a != b && usable_pin(a) && usable_pin(b)) {
      pin_a = a;
      pin_b = b;
      cfg = "stored";
    }
  }
#endif
  attach_pins();
  header();
  next_us = micros() + PERIOD_US;
}

char cmd[24];
uint8_t cmd_n = 0;

static void handle(const char *c) {
  if (c[0] == 'p') {
    uint32_t t = micros();                    // stamped before anything else is done with the ping
    send_pair('P', t, 0, false, c + 1);
  } else if (c[0] == 'z') {
    noInterrupts();
    count = 0;
    interrupts();
    token = 0;
    for (const char *d = c + 1; *d >= '0' && *d <= '9'; d++) token = token * 10UL + (unsigned long)(*d - '0');
    char id[12];
    *put_u32(id, (uint32_t)token) = 0;
    send_pair('Z', micros(), 0, false, id);   // the hub waits for this before it trusts the zero
  } else if (c[0] == 'i') {
    header();
  } else if (c[0] == 'f') {
    find_pins();
  } else if (c[0] == 'a') {
    set_pins(c + 1);
  }
}

void loop() {
  while (Serial.available()) {
    char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (cmd_n) { cmd[cmd_n] = 0; handle(cmd); cmd_n = 0; }
    } else if (cmd_n < sizeof(cmd) - 1) {
      cmd[cmd_n++] = ch;
    }
  }
  uint32_t now = micros();
  if ((int32_t)(now - next_us) >= 0) {
    next_us += PERIOD_US;
    if ((int32_t)(now - next_us) >= 0) {      // a whole period late or more: say so, do not send a burst
      uint32_t behind = (uint32_t)(now - next_us) / PERIOD_US + 1;
      missed += behind;
      next_us += behind * PERIOD_US;
    }
    uint32_t t = micros();                    // the stamp is the time of this reading, not of the tick
    long c = read_count();
    send_pair('S', t, c, true, 0);
  }
}
