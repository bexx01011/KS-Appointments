import pandas as pd
from datetime import time, timedelta
import re
import networkx as nx


def to_time(t):
    """
    Convert a string like '8', '08:00', '14:30' to datetime.time.
    """
    if pd.isna(t):
        raise ValueError("Time value is missing")

    t = str(t).strip()
    if not t:
        raise ValueError("Empty time value")

    if ":" not in t:
        t += ":00"

    try:
        h, m = map(int, t.split(":"))
    except Exception:
        raise ValueError(f"Invalid time format: '{t}'")

    if h > 24:
        raise ValueError(f"Hour exceeds 24: '{t}'")

    if h == 24 and m != 0:
        raise ValueError("24:00 is the only valid 24-hour time")

    if m not in {0, 30}:
        raise ValueError(f"Invalid minute value (must be 00 or 30): '{t}'")

    return time(h % 24, m)


def time_to_minutes(t):
    """Convert datetime.time to minutes since midnight."""
    return t.hour * 60 + t.minute


def generate_slots(slot_length):
    """
    Generate daily slots starting at 00:00 with fixed slot_length.
    Ensures the slot fully fits within the 24h day.
    """
    slot_minutes = int(slot_length.total_seconds() // 60)
    slots = []
    for m in range(0, 24 * 60, slot_minutes):
        if m + slot_minutes <= 24 * 60:
            slots.append(time(m // 60, m % 60))
    return slots


def expand_to_slots(range_str, slots, slot_length):
    if pd.isna(range_str):
        return set()

    s = str(range_str).upper().strip()
    if s in {"", "-", "N/A"}:
        return set()

    if "ANYTIME" in s:
        return set(slots)

    s = s.replace("UTC", "").replace("–", "-")
    s = re.sub(r"\s+", "", s)

    slot_minutes = int(slot_length.total_seconds() // 60)
    allowed = set()
    ranges = []

    parts = s.split(",")

    for part in parts:
        if "-" not in part:
            t = to_time(part)
            start_m = time_to_minutes(t)
            end_m = min(start_m + slot_minutes, 1440)
            ranges.append((start_m, end_m))
            continue

        start_s, end_s = part.split("-", 1)

        start_t = to_time(start_s)
        start_m = time_to_minutes(start_t)

        # end of day cases
        if end_s in {"24", "24:00"}:
            ranges.append((start_m, 1440))
            continue

        end_t = to_time(end_s)
        end_m = time_to_minutes(end_t)

        if end_m == 0:
            ranges.append((start_m, 1440))
            continue

        # overnight range
        if end_m < start_m:
            ranges.append((start_m, 1440))
            ranges.append((0, end_m))
            continue

        end_t = to_time(end_s)
        end_m = time_to_minutes(end_t)

        if start_m == end_m:
            raise ValueError(f"Start time must be before end time: '{part}'")

        ranges.append((start_m, end_m))

    for slot in slots:
        sm = time_to_minutes(slot)
        for start_m, end_m in ranges:
            if sm >= start_m and sm + slot_minutes <= end_m:
                allowed.add(slot)
                break

    return allowed


def build_player_slots(df, slots, SLOT_LENGTH, ID_COLUMN, TIME_COLUMN):
    """
    Build availability dict.
    Invalid availability entries are collected instead of crashing.
    """
    availability = {}
    invalid_players = []

    for _, row in df.iterrows():
        pid = row[ID_COLUMN]
        raw_time = row[TIME_COLUMN]

        try:
            slots_set = expand_to_slots(raw_time, slots, SLOT_LENGTH)
            if slots_set:
                availability[pid] = slots_set
        except ValueError as e:
            invalid_players.append({
                "player_id": pid,
                "raw_input": raw_time,
                "error": str(e)
            })

    return availability, invalid_players


def max_bipartite_matching(player_availability):
    """
    Compute a maximum bipartite matching between players and slots.
    """
    G = nx.Graph()

    players = list(player_availability.keys())
    slots = {s for sl in player_availability.values() for s in sl}

    G.add_nodes_from(players)
    G.add_nodes_from(slots)

    for p, sl in player_availability.items():
        for s in sl:
            G.add_edge(p, s)

    matching = nx.algorithms.bipartite.matching.maximum_matching(
        G, top_nodes=players
    )

    return {p: s for p, s in matching.items() if p in players}


def fair_priority_assignment(df_sorted, player_slots, id_col, max_slots=48):
    """
    Priority-safe assignment:
    players are processed in descending priority order.
    A player is only accepted if all accepted players remain matchable.
    """
    accepted = []

    for row in df_sorted.itertuples(index=False):
        if len(accepted) >= max_slots:
            break

        pid = getattr(row, id_col)
        if not player_slots.get(pid):
            continue

        trial = {p: player_slots[p] for p in accepted + [pid]}

        if len(max_bipartite_matching(trial)) == len(trial):
            accepted.append(pid)

    return max_bipartite_matching(
        {p: player_slots[p] for p in accepted}
    )


def build_assignments_df(assignments, df, id_col, name_col, priority_col):
    """
    Build a sorted DataFrame of final assignments.
    """
    return (
        pd.DataFrame(assignments.items(), columns=[id_col, "slot"])
        .merge(df[[id_col, name_col, priority_col]], on=id_col, how="left")
        .sort_values("slot")
        .reset_index(drop=True)
    )


def compute_category_stats(df_cat, assignments_df, slots, priority_col, id_col, max_slots=48):
    """
    Compute summary statistics for one category.
    """
    eligible_players = len(df_cat)
    assigned_players = len(assignments_df)
    unassigned_players = eligible_players - assigned_players

    used_slots = set(assignments_df["slot"]) if not assignments_df.empty else set()
    total_slots = len(slots)
    unused_slots = total_slots - len(used_slots)

    top_df = df_cat.sort_values(priority_col, ascending=False).head(max_slots)
    top_ids = set(top_df[id_col])
    assigned_ids = set(assignments_df[id_col]) if not assignments_df.empty else set()

    return {
        "eligible_players": eligible_players,
        "assigned_players": assigned_players,
        "unassigned_players": unassigned_players,
        "total_slots": total_slots,
        "unused_slots": unused_slots,
        "top_N_assigned": len(top_ids & assigned_ids),
        "top_N_unassigned": len(top_ids - assigned_ids),
    }


def filter_players_with_availability(df, time_column):
    """
    Remove players without availability information.
    """
    return df[
        df[time_column].notna()
        & (df[time_column].astype(str).str.strip() != "")
        ]


def show_accepted_ranges(df, id_col, name_col, time_col, slots, slot_length):
    """
    Debug helper showing expanded slot availability per player.
    """
    records = []
    for _, row in df.iterrows():
        allowed = sorted(
            expand_to_slots(row[time_col], slots, slot_length),
            key=time_to_minutes,
        )
        records.append(
            {
                id_col: row[id_col],
                "name": row[name_col],
                "raw_input": row[time_col],
                "allowed_slots": [t.strftime("%H:%M") for t in allowed],
            }
        )
    return pd.DataFrame(records)


def print_top_n_unassigned(df_cat, assignments_df, player_slots, id_col, name_col, priority_col, slots, slot_length,
                           top_n=48, ):
    """
    Print Top-N priority players who were NOT assigned a slot.
    """
    ranked_df = (
        df_cat
        .sort_values(priority_col, ascending=False)
        .reset_index(drop=True)
    )
    ranked_df["rank"] = ranked_df.index + 1

    top_df = ranked_df.head(top_n)

    assigned_ids = (
        set(assignments_df[id_col])
        if not assignments_df.empty
        else set()
    )

    unassigned = top_df[~top_df[id_col].isin(assigned_ids)]

    if unassigned.empty:
        print("All Top-N players were assigned.")
        return

    print(f"\nTop {top_n} players who were NOT assigned:\n")

    for _, row in unassigned.iterrows():
        pid = row[id_col]
        name = row[name_col]
        priority = row[priority_col]
        rank = row["rank"]

        slots_readable = [
            t.strftime("%H:%M")
            for t in sorted(
                player_slots.get(pid, []),
                key=time_to_minutes
            )
        ]

        print(
            f"Rank: {rank} | "
            f"ID: {pid} | "
            f"Name: {name} | "
            f"Speedups: {priority} | "
            f"Available slots: {slots_readable}\n"
        )
