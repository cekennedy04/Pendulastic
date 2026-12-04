// Encoder pendulum logger for a Teensy 4.0. Talks to encoder_fixture_hub.py over USB.
//
// Compiles for Teensy 4.0 (Teensyduino 1.62, 2026-12-04). NOT YET RUN ON A BOARD.
//
// Wiring: encoder red -> 5V, black -> GND, green (A) and white (B) -> two Teensy pins.
// The outputs are open collector; the Teensy's internal pull-ups to 3.3 V are switched on
// by the Encoder library. Teensy 4.0 pins must never see 5 V: if a carrier board has its own
// pull-ups on A and B, check with a meter that they go to 3.3 V, not 5 V, before plugging in.
//
// The two pins do not have to be known in advance. "f" watches every pin for five seconds
// while the encoder is turned by hand and reports which ones moved; "a<A>,<B>" stores the
// choice in the board's memory and restarts. The hub does both: --find-pins, --set-pins.
//
// Lines sent:
//   # pendulastic-teensy fw=0.2.0 cpr=2400 rate=1000 pins=2,3 missed=0     at start and on "i"
//   S,<t_us>,<count>                                      every millisecond
//   P,<id>,<t_us>                                         reply to "p<id>"
//   F,<pin>,<changes>   then   F,done                     reply to "f"
// Commands: "p<id>" ping, "z" zero the count, "i" header, "f" find pins, "a<A>,<B>" set pins.

#include <EEPROM.h>
#include <Encoder.h>

const long COUNTS_PER_REV = 2400; // 600 pulses per turn x 4
const char FW[] = "0.2.0";
const uint8_t MAGIC = 0xE7;
const int N_PINS = 24;            // Teensy 4.0 edge pins 0..23

int pin_a = 2, pin_b = 3;
Encoder *enc = nullptr;
IntervalTimer tick;
volatile bool due = false;
volatile uint32_t missed = 0;
bool streaming = true;

uint32_t last_us = 0;
uint64_t high_us = 0;

// micros() wraps after 71 minutes; carry the wraps so time never goes backwards.
uint64_t now_us() {
  noInterrupts();
  uint32_t m = micros();
  if (m < last_us) high_us += (1ULL << 32);
  last_us = m;
  uint64_t t = high_us | m;
  interrupts();
  return t;
}

void on_tick() {
  if (due) missed++;
  due = true;
}

void header() {
  Serial.printf("# pendulastic-teensy fw=%s cpr=%ld rate=1000 pins=%d,%d missed=%lu\n", FW, COUNTS_PER_REV,
                pin_a, pin_b, (unsigned long)missed);
}

void find_pins() {
  streaming = false;
  static uint8_t level[N_PINS];
  static uint32_t changes[N_PINS];
  for (int p = 0; p < N_PINS; p++) {
    if (p == 13) continue;        // the on-board light
    pinMode(p, INPUT_PULLUP);
    level[p] = digitalReadFast(p);
    changes[p] = 0;
  }
  uint32_t t0 = millis();
  while (millis() - t0 < 5000) {
    for (int p = 0; p < N_PINS; p++) {
      if (p == 13) continue;
      uint8_t v = digitalReadFast(p);
      if (v != level[p]) { level[p] = v; changes[p]++; }
    }
  }
  for (int p = 0; p < N_PINS; p++) {
    if (p != 13 && changes[p] > 0) Serial.printf("F,%d,%lu\n", p, (unsigned long)changes[p]);
  }
  Serial.println("F,done");
  streaming = true;
}

void set_pins(const char *arg) {
  int a = -1, b = -1;
  if (sscanf(arg, "%d,%d", &a, &b) != 2 || a < 0 || b < 0 || a >= N_PINS || b >= N_PINS || a == b || a == 13 || b == 13) {
    Serial.println("E,bad pins");
    return;
  }
  EEPROM.write(0, MAGIC);
  EEPROM.write(1, (uint8_t)a);
  EEPROM.write(2, (uint8_t)b);
  Serial.printf("A,%d,%d\n", a, b);
  Serial.flush();
  delay(100);
  SCB_AIRCR = 0x05FA0004;         // restart with the new pins
}

void setup() {
  Serial.begin(115200);
  while (!Serial && millis() < 3000) {}
  if (EEPROM.read(0) == MAGIC && EEPROM.read(1) < N_PINS && EEPROM.read(2) < N_PINS) {
    pin_a = EEPROM.read(1);
    pin_b = EEPROM.read(2);
  }
  enc = new Encoder(pin_a, pin_b);
  enc->write(0);
  header();
  tick.begin(on_tick, 1000);      // 1 kHz
}

char cmd[24];
uint8_t n = 0;

void handle(const char *c) {
  if (c[0] == 'p') {
    uint64_t t = now_us();        // stamped before anything else is done with the ping
    Serial.printf("P,%s,%llu\n", c + 1, t);
  } else if (c[0] == 'z') {
    enc->write(0);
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
    char ch = Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (n) { cmd[n] = 0; handle(cmd); n = 0; }
    } else if (n < sizeof(cmd) - 1) {
      cmd[n++] = ch;
    }
  }
  if (due) {
    due = false;
    if (streaming) {
      uint64_t t = now_us();
      long c = enc->read();
      Serial.printf("S,%llu,%ld\n", t, c);
    }
  }
}
