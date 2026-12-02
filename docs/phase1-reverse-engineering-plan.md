# Phase 1 — Keypad-bus reverse-engineering plan

Goal of Phase 1: get the ESP32 **listening** on the IDS X-Series keypad bus, confirm the
electrical type, and capture enough traffic to decode the framing — zone status, partition
state, and (later) the poll slot the ESP32 will answer in. No transmitting yet: listen-only is
non-invasive and leaves your real keypad as the working fallback.

Panel: IDS X16 (X-Series). Existing devices on the bus: your keypad(s), and separately the IDS
IP module on the panel's serial port (not the keypad bus — leave it alone).

---

## 0. Before you touch the panel

- [ ] **Armed response:** if the panel reports to a control room, tell them you're working on the
      system, or pick a window where a brief "comms fail" / tamper signal won't cause a callout.
- [ ] **Installer code:** confirm you have it (manual default 9999, but yours may differ). You need
      it to enrol a device later and to read Location 243 (keypad IDs).
- [ ] **Don't enrol anything yet.** Phase 1 is listen-only. Enrolling the ESP32 as a keypad is
      Phase 2, after we understand the protocol.
- [ ] **Have on hand:** multimeter, the ESP32, the RS485/TTL module (once bus type is confirmed),
      jumper wires, and the USB logic analyser if you have it.
- [ ] **Photos:** take clear, well-lit photos of (a) the main PCB terminal blocks, (b) the keypad
      bus terminals specifically, (c) the J1 jumper area, (d) the back of one keypad. Send them —
      they let me confirm terminal names the manual only shows as a diagram image.

---

## 1. Identify the keypad-bus wires

The keypad bus is 4 wires. At the panel's keypad terminal block, identify and label each:

- [ ] **+12 V** (aux power to the keypad)
- [ ] **0 V / GND** (the reference — critical for everything later)
- [ ] **Data line 1**
- [ ] **Data line 2**

Trace the keypad's own cable to these terminals to be sure which block is the keypad bus (not a
zone input, siren, or the serial/communicator terminals). The keypad cable is the one that goes to
the keypad on the wall.

Record the terminal **labels as printed on the PCB** (e.g. "+ , −, A, B" or "+, −, Y, G" or
"AUX, COM, D+, D−"). Write them here:

```
+12V  terminal label: __________
0V    terminal label: __________
Data1 terminal label: __________
Data2 terminal label: __________
```

---

## 2. THE FORK: confirm the electrical type (do this before buying/wiring the transceiver)

This is the one measurement that decides whether a standard RS485 transceiver is the right chip.
Panel powered on, keypad connected and working, system **disarmed and idle**. Multimeter in **DC
volts**, black probe on **0 V**.

- [ ] Measure **+12 V** terminal to 0 V → expect roughly **+12–14 V DC**. (Confirms you've found
      power/ground correctly.)
- [ ] Measure **Data1** to 0 V → record: __________ V
- [ ] Measure **Data2** to 0 V → record: __________ V
- [ ] Now also set the meter to **AC volts** and measure each data line to 0 V → record:
      Data1 __________ Vac, Data2 __________ Vac

Interpretation:

- **Both data lines sit at a similar, low-ish DC level (often ~2–2.5 V), small AC** → genuine
  **differential RS485**. → Use the **3.3 V RS485-to-TTL transceiver** (the planned path).
- **One line sits near/ swings toward ~12 V, the other is different** → likely a **12 V clock+data
  bus** (DSC-Keybus style), *not* RS485. → **Stop, don't wire an RS485 chip.** We'll switch to a
  resistor-divider / opto front-end instead. Send me the readings first.

**Send me all four readings before going further.** The rest of this plan assumes RS485 is
confirmed; if it's the clock+data case I'll revise the hardware section.

---

## 3. Wire the ESP32 to the bus (RS485 case, listen-only)

Power the ESP32 from **USB** for now (not the panel) — simplest and safely isolated during
development.

RS485 module ↔ ESP32:
- [ ] module `VCC` → ESP32 **3V3**
- [ ] module `GND` → ESP32 **GND**
- [ ] module `RO` (receiver out) → ESP32 **RX** GPIO
- [ ] module `DI` (driver in) → ESP32 **TX** GPIO  *(unused while listening, wire it anyway)*
- [ ] if the module has `DE`/`RE`: tie them together → one ESP32 GPIO, hold **LOW** (receive mode)
      for Phase 1. Auto-direction modules: nothing to wire here.

RS485 module ↔ panel bus:
- [ ] module `A` → bus **Data1**
- [ ] module `B` → bus **Data2**
- [ ] **module GND / ESP32 GND → bus 0 V**  ← the shared ground. Without this, nothing decodes.
- [ ] **Do NOT** connect the bus +12 V to the ESP32. Do **not** add a 120 Ω terminator.

If the first capture is empty or garbled, **swap A and B** — getting the pair backwards is the
most common cause and harmless to try.

---

## 4. Logic-analyser capture (if you have the analyser) — do this in parallel with §5

The analyser is the fastest way to find the baud rate and framing, independent of the ESP32.

- [ ] Analyser GND → bus 0 V (shared ground again).
- [ ] One channel → Data1, a second channel → Data2 (capturing both halves of the pair helps).
- [ ] Sample rate: **≥ 2 MHz** (plenty for a bus that's almost certainly ≤ 115200 baud).
- [ ] Capture ~10 s of **idle** traffic first (just the panel polling keypads).
- [ ] In the analyser software, add an **Async Serial** decoder and let it **auto-detect baud**, or
      try common rates (9600, 19200, 38400, 57600, 115200) until the bytes look structured and
      repetitive rather than random.
- [ ] Save each capture (native format + a CSV/VCD export) and send them to me.

---

## 5. Event capture sequence (the important part)

Whether via the logic analyser or the ESP32's serial log, capture while performing a **scripted,
timestamped** sequence. Consistency matters more than speed — **note the wall-clock time of each
action** (phone clock is fine), because we line the captured bytes up against these timestamps to
find which bytes mean what.

Do everything slowly, ~15–30 s between steps, and keep a written log like:
`13:40:05 armed away`.

Capture (keep it running the whole time):

- [ ] **A. Idle baseline** — 60 s, don't touch anything. (Finds the poll pattern and keep-alives.)
- [ ] **B. One zone, repeatedly** — pick ONE sensor (e.g. a single door contact or one PIR).
      While **disarmed**:
  - [ ] open it / trigger it — note time
  - [ ] wait ~10 s, let it restore / stand still — note time
  - [ ] repeat 3–4 times. (Repetition is what makes the zone's bit obvious.)
- [ ] **C. A different zone** — repeat B with a second, different sensor. (Lets us find how the
      zone *number* is encoded, by comparing against B.)
- [ ] **D. Two zones at once** — trigger both from B and C together, then release. (Confirms it's a
      bitmask, not a single "last event" value.)
- [ ] **E. Arm away** — note time. Wait through the exit delay. Then **disarm** — note time.
- [ ] **F. Arm stay** — note time. Then **disarm** — note time.
- [ ] **G. Bypass** one zone via the keypad — note time. **Un-bypass** it — note time.
- [ ] **H. A keypress** — press a single known key on the keypad a few times (e.g. the `1` key),
      spaced out — note times. (Helps map keypad→panel messages for Phase 2 transmitting.)
- [ ] **I. Trouble (optional)** — if easy, trigger a known trouble (e.g. open the panel box tamper)
      and restore it — note times.

Save the capture(s) with a clear filename and the matching time log. Put them in
`captures/` (git-ignored) in this repo, e.g.
`captures/2026-12-02_keypad-bus_eventseq.sr` plus `captures/2026-12-02_keypad-bus_log.txt`.

---

## 6. What I'll do with it

From those captures I'll work out, in order:
1. **Baud rate and framing** (start/stop/parity, byte boundaries).
2. **The poll structure** — the panel is the master; find the repeating "poll keypad N" frame and
   the keypad's reply. This reveals the addressing and the slot the ESP32 will later answer in.
3. **Zone status encoding** — by diffing captures B/C/D against your timestamps: which bytes/bits
   are the zone bitmap, and whether violations show while disarmed (expected: yes).
4. **Partition/arm state** — from E/F.
5. **Bypass + keypress framing** — from G/H, which feed Phase 2 (ESP32 transmitting).
6. A decoded-fields writeup appended to `docs/protocol-notes.md`, and the first draft of an
   ESP32 sketch (or ESPHome external component) that prints decoded zone/arm state.

---

## Quick checklist to send me after a session
- [ ] The four voltage readings from §2 (the fork)
- [ ] PCB / keypad photos from §0
- [ ] The capture file(s) + the timestamped action log
- [ ] Whether you had to swap A/B to get data
- [ ] Panel model confirmation (X16) and how many keypads are enrolled (Location 243, if you can)
