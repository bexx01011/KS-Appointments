# Player Slot Assignment System

This project assigns players to fixed daily time slots based on **priority
(speedups)** and **availability**, ensuring that **higher-priority players
are never displaced by lower-priority ones**.

Each slot:
- lasts **30 minutes**
- there are **48 slots per day**
- each slot can be assigned to **one player only**

---

## Overview

The system:
1. Parses player availability from text input
2. Converts availability into discrete 30-minute slots
3. Assigns players using a **priority-safe bipartite matching algorithm**
4. Guarantees that no lower-priority player can block a higher-priority one

Each category (**construction**, **research**, **training**) is processed independently.

---

## Input Data

Input is an Excel file (e.g. `sample.xlsx`).

### Required Columns

| Column name | Description |
|------------|------------|
| `player_id` | Unique identifier |
| `player_name` | Display name |
| `<category>` | Priority value (speedups) |
| `time_<category>` | Availability string |

Example categories:
- `construction` / `time_construction`
- `training` / `time_training`
- `research` / `time_research`

---

## Availability Format

Availability is a **text field** describing when the player is available.

### Supported Formats

#### Single time (one slot)
- `08`
- `08:00`
- `14:30`

#### Time ranges
- `08-12`
- `08:00-12:30`
- `22-24`

#### Multiple ranges
- `08-10,14-18`
- `09:30-11,20-22`

#### Special values
- `ANYTIME` → all 48 slots
- `N/A` → no availability
- `-` → no availability

---

## Interpretation Rules

- Availability is evaluated in fixed **30-minute slots**
- Only **full slots** are considered valid
- End times are **exclusive**
- Single times represent **exactly one slot**
- Start time must be **strictly before** end time (`08-08` is invalid)
- Overnight ranges (e.g. `22-02`) are supported
- `24` or `24:00` may only be used as an **end time**
- The last valid slot start time is `23:30`
- Whitespace, `UTC`, and long dashes (`–`) are ignored during parsing
- Invalid availability entries raise a parsing error and are reported

---

## Assignment Algorithm

Players are processed in **descending priority order**.

For each player:

1. Temporarily add the player to the accepted set
2. Build a bipartite graph (players ↔ available slots)
3. Compute a maximum matching
4. Accept the player **only if all previously accepted players can still be matched**

This guarantees:
- Higher-priority players are never displaced
- Lower-priority players are only added when safe
- The maximum possible number of top-priority players is assigned

---

## Training: Second-Pass (Minister)

The **training** category may be assigned in **two passes using the same 48 slots**.

### Pass 1
- Highest-priority players compete for the 48 slots

### Pass 2 (Minister)
- Players already assigned in Pass 1 are excluded
- The same 48 slots are reused
- Remaining players are processed again in priority order

This allows lower-priority players to receive a bonus assignment **without allowing any player to receive more than one slot**.

---

## Output

For each category, the system produces:

- A table of assigned players with their slot times
- Summary statistics:
  - eligible players (players with availability data)
  - assigned players
  - unassigned players
  - unused slots
  - how many of the top-48 priority players were assigned

---

## Top Unassigned Players

For each category, the system can print the **top-N priority players who were not assigned a slot**.

For each unassigned player, the output includes:
- **Rank** (position in the priority-sorted list, 1 = highest)
- Player ID
- Player name
- Priority value (speedups)
- All available slots

Rank is calculated **before assignment**, so it reflects the player’s original position in the priority order.

---

## Notes

- Players without availability data are excluded before assignment
- Players with invalid availability formats are reported and skipped
- Priority ties are resolved by input order
- The system prioritizes correctness and fairness over maximizing total assignments
