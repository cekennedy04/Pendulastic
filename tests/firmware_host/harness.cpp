// Runs the real logger sketch against the stand-in core and prints what it sent.
// usage: harness <scenario>     output: the sketch's serial lines, then "R,<key>,<value>" lines
#include "Arduino.h"
#include "EEPROM.h"

uint64_t g_us = 0;
int g_level[NUM_DIGITAL_PINS];
int g_mode[NUM_DIGITAL_PINS];
void (*g_isr[NUM_DIGITAL_PINS])();
std::function<void()> g_millis_hook;
SerialMock Serial;
EepromMock EEPROM;

#include "encoder_logger.ino"

static void set_pin(int p, int v) {          // one electrical edge: the level changes, then the interrupt runs
  if (g_level[p] == v) return;
  g_level[p] = v;
  if (g_isr[p]) g_isr[p]();
}

static const int SEQ[4][2] = {{0, 0}, {0, 1}, {1, 1}, {1, 0}};
struct Quad {
  int a, b, k = 0;
  Quad(int a_, int b_) : a(a_), b(b_) { g_level[a] = 0; g_level[b] = 0; }
  void step(int dir) {
    k = (k + dir + 4) % 4;
    set_pin(a, SEQ[k][0]);
    set_pin(b, SEQ[k][1]);
  }
};

static void run_us(uint64_t dur) {           // the main loop, free-running, for `dur` of simulated time
  uint64_t end = g_us + dur;
  while (g_us < end) { loop(); g_us += 37; }
}

static void say(const char *text) { for (const char *c = text; *c; c++) Serial.in.push_back(*c); }
static void result(const char *key, long long v) { std::printf("R,%s,%lld\n", key, v); }

int main(int argc, char **argv) {
  std::string sc = argc > 1 ? argv[1] : "";
  for (int p = 0; p < NUM_DIGITAL_PINS; p++) { g_level[p] = 1; g_mode[p] = -1; g_isr[p] = nullptr; }
  if (sc == "wrap") g_us = (1ULL << 32) - 20000;
  if (sc == "stored") { EEPROM.write(0, 0xE8); EEPROM.write(1, 4); EEPROM.write(2, 5); }
  if (sc == "stored_bad") { EEPROM.write(0, 0xE8); EEPROM.write(1, 13); EEPROM.write(2, 5); }
  Quad q(2, 3);
  setup();

  if (sc == "count") {
    for (int i = 0; i < 1000; i++) { q.step(+1); loop(); g_us += 200; }
    result("after_forward", count);
    for (int i = 0; i < 400; i++) { q.step(-1); loop(); g_us += 200; }
  } else if (sc == "glitch") {
    for (int i = 0; i < 10; i++) q.step(+1);
    g_level[2] ^= 1; g_level[3] ^= 1;         // both channels move before the board looks: one edge was lost
    g_isr[2]();
    for (int i = 0; i < 10; i++) q.step(+1);
  } else if (sc == "stream" || sc == "wrap" || sc == "stored" || sc == "stored_bad") {
    run_us(50000);
  } else if (sc == "stall") {
    run_us(10000);
    g_us += 25300;                            // the loop is held up for 25 sample periods
    run_us(10000);
  } else if (sc == "commands") {
    run_us(3000);
    say("p42\n");
    run_us(3000);
    for (int i = 0; i < 7; i++) q.step(+1);
    say("z2000000000\n");
    run_us(2000);
    result("after_zero", count);
    say("a2,13\n"); run_us(500);              // the light
    say("a2,2\n"); run_us(500);               // the same pin twice
    say("a7\n"); run_us(500);                 // one pin
    say("a2,99\n"); run_us(500);              // not a pin
    say("a4,5\n"); run_us(500);
    Quad q2(4, 5);
    q2.k = 0; prev_state = 0;
    for (int i = 0; i < 12; i++) q2.step(-1);
    for (int i = 0; i < 5; i++) q.step(+1);   // the old pins no longer count
    say("i\r\n");
    run_us(2000);
  } else if (sc == "find") {
    run_us(3000);
    Quad other(6, 7);
    int calls = 0, k9 = 0;
    g_millis_hook = [&]() {
      calls++;
      if (calls % 40 == 0) other.step(+1);
      if (calls % 9000 == 0 && k9 < 3) { g_level[9] ^= 1; k9++; }
      if (calls % 500 == 0) q.step(+1);       // the configured encoder keeps counting during the search
    };
    say("f\n");
    run_us(1000);
    g_millis_hook = nullptr;
    result("mode_pin6_after", g_mode[6]);
    result("mode_pin2_after", g_mode[2]);
    run_us(5000);
  }
  std::fputs(Serial.out.c_str(), stdout);
  result("count", count);
  result("invalid", (long long)invalid);
  result("missed", (long long)missed);
  result("pin_a", pin_a);
  result("pin_b", pin_b);
  return 0;
}
