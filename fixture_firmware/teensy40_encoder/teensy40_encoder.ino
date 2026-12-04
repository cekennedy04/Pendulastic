// Encoder pendulum logger for a Teensy 4.0. Talks to encoder_fixture_hub.py over USB.
//
// Compiles for Teensy 4.0 (Teensyduino 1.62, 2026-12-04). NOT YET RUN ON A BOARD. Set the two pins below to where the
// carrier board routes encoder A and B before uploading.
//
// Wiring: encoder red -> 5V, black -> GND, green (A) and white (B) -> PIN_A and PIN_B.
// The outputs are open collector; the Teensy's internal pull-ups to 3.3 V are switched on
// by the Encoder library. Teensy 4.0 pins must never see 5 V.
//
// Lines sent (115200 is ignored on USB serial; it runs at USB speed):
//   # pendulastic-teensy fw=0.1.0 cpr=2400 rate=1000      at start and on "i"
//   S,<t_us>,<count>                                      every millisecond
//   P,<id>,<t_us>                                         reply to "p<id>"
// Commands: "p<id>" ping, "z" zero the count, "i" header.

#include <Encoder.h>

const int PIN_A = 2;              // TODO: confirm against the carrier board
const int PIN_B = 3;              // TODO: confirm against the carrier board
const long COUNTS_PER_REV = 2400; // 600 pulses per turn x 4
const char FW[] = "0.1.0";

Encoder enc(PIN_A, PIN_B);
IntervalTimer tick;
volatile bool due = false;
volatile uint32_t missed = 0;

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
  Serial.printf("# pendulastic-teensy fw=%s cpr=%ld rate=1000 missed=%lu\n", FW, COUNTS_PER_REV, (unsigned long)missed);
}

void setup() {
  Serial.begin(115200);
  while (!Serial && millis() < 3000) {}
  enc.write(0);
  header();
  tick.begin(on_tick, 1000);      // 1 kHz
}

char cmd[16];
uint8_t n = 0;

void handle(const char *c) {
  if (c[0] == 'p') {
    uint64_t t = now_us();        // stamped before anything else is done with the ping
    Serial.printf("P,%s,%llu\n", c + 1, t);
  } else if (c[0] == 'z') {
    enc.write(0);
  } else if (c[0] == 'i') {
    header();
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
    uint64_t t = now_us();
    long c = enc.read();
    Serial.printf("S,%llu,%ld\n", t, c);
  }
}
