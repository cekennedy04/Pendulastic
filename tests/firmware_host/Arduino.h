// A stand-in for the Arduino core, so the logger sketch can be built and run on a desktop.
// Time only moves when the sketch asks for it or the harness moves it; pins are an array.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <functional>
#include <string>

#define F(x) x
#define INPUT 0
#define INPUT_PULLUP 2
#define CHANGE 1
#define NUM_DIGITAL_PINS 20
#define LED_BUILTIN 13
#define NOT_AN_INTERRUPT -1
#define digitalPinToInterrupt(p) (((p) >= 0 && (p) < NUM_DIGITAL_PINS) ? (p) : NOT_AN_INTERRUPT)

extern uint64_t g_us;                       // simulated time, microseconds
extern int g_level[NUM_DIGITAL_PINS];
extern int g_mode[NUM_DIGITAL_PINS];
extern void (*g_isr[NUM_DIGITAL_PINS])();
extern std::function<void()> g_millis_hook; // lets a test move pins while the sketch busy-waits

inline uint32_t micros() { g_us += 1; return (uint32_t)g_us; }
inline uint32_t millis() { if (g_millis_hook) g_millis_hook(); g_us += 100; return (uint32_t)(g_us / 1000); }
inline void pinMode(int p, int m) { g_mode[p] = m; }
inline int digitalRead(int p) { return g_level[p]; }
inline void attachInterrupt(int n, void (*f)(), int) { g_isr[n] = f; }
inline void detachInterrupt(int n) { g_isr[n] = nullptr; }
inline void noInterrupts() {}
inline void interrupts() {}
inline void yield() {}

struct SerialMock {
  std::string out;
  std::deque<char> in;
  void begin(unsigned long) {}
  explicit operator bool() const { return true; }
  int available() { return (int)in.size(); }
  int read() { char c = in.front(); in.pop_front(); return (unsigned char)c; }
  size_t write(const uint8_t *b, size_t n) { out.append((const char *)b, n); return n; }
  void print(const char *s) { out += s; }
  void print(char c) { out += c; }
  void print(int v) { out += std::to_string(v); }
  void print(long v) { out += std::to_string(v); }
  void print(unsigned int v) { out += std::to_string(v); }
  void print(unsigned long v) { out += std::to_string(v); }
  template <class T> void println(T v) { print(v); out += '\n'; }
};
extern SerialMock Serial;
