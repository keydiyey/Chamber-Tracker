import streamlit as st
import json
import os
from datetime import datetime, timedelta
import pandas as pd

# ─── Page config ─────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Chamber Loadout Tracker",
    page_icon="🔬",
    layout="wide",
    initial_sidebar_state="expanded",
)

DATA_FILE = "data.json"

# ─── Chamber definitions ──────────────────────────────────────────────────────
# Oven capacities are None → user must set them in Chamber Config
CHAMBER_DEFINITIONS = {
    "ENV-01": {"type": "Environmental", "default_capacity": 20},
    "ENV-02": {"type": "Environmental", "default_capacity": 20},
    "ENV-03": {"type": "Environmental", "default_capacity": 20},
    "ENV-04": {"type": "Environmental", "default_capacity": 20},
    "ENV-05": {"type": "Environmental", "default_capacity": 20},
    "ENV-06": {"type": "Environmental", "default_capacity": 20},
    "ENV-07": {"type": "Environmental", "default_capacity": 20},
    "ENV-08": {"type": "Environmental", "default_capacity": 14},
    "OVN-01": {"type": "Oven",          "default_capacity": None},
    "OVN-02": {"type": "Oven",          "default_capacity": None},
    "OVN-03": {"type": "Oven",          "default_capacity": None},
    "TSK-01": {"type": "Thermal Shock", "default_capacity": 20},
}

TEST_TYPES = [
    "Thermal Cycling",
    "Humidity Freeze",
    "Damp Heat",
    "Oven",
    "Thermal Shock",
]

# IEC 61215 based readout intervals
# TC  : 200 cycles total @ ~6 h/cycle; readout every 50 cycles (~300 h)
# HF  : 10 cycles total  @ ~20 h/cycle; readout every cycle
# DH  : 1000 h total; readout every 250 h
# Oven: no IEC mandate; default 72 h, fully configurable
# TSK : readout every ~50 cycles (~100 h)
IEC_INTERVALS = {
    "Thermal Cycling": {
        "hours": 300,
        "total_cycles": 200,
        "readout_every_n": 50,
        "note": "IEC 61215 §10.11 — 200 TC cycles (-40 °C ↔ +85 °C); readout every 50 cycles (~300 h)",
    },
    "Humidity Freeze": {
        "hours": 20,
        "total_cycles": 10,
        "readout_every_n": 1,
        "note": "IEC 61215 §10.12 — 10 HF cycles (85 °C/85 %RH → -40 °C); readout every cycle (~20 h)",
    },
    "Damp Heat": {
        "hours": 250,
        "total_cycles": None,
        "readout_every_n": None,
        "note": "IEC 61215 §10.13 — 1000 h total at 85 °C/85 %RH; readout every 250 h",
    },
    "Oven": {
        "hours": 72,
        "total_cycles": None,
        "readout_every_n": None,
        "note": "No IEC mandate — configurable (default 72 h)",
    },
    "Thermal Shock": {
        "hours": 100,
        "total_cycles": None,
        "readout_every_n": 50,
        "note": "Readout every ~50 cycles (~100 h)",
    },
}

# ─── Data helpers ─────────────────────────────────────────────────────────────

def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r") as f:
            return json.load(f)
    return {
        "samples": {},
        "chambers": {},
        "settings": {"intervals": {k: v["hours"] for k, v in IEC_INTERVALS.items()}},
    }

def save_data(data):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2, default=str)

def init_data():
    if "data" not in st.session_state:
        st.session_state.data = load_data()
    d = st.session_state.data
    for cid, cdef in CHAMBER_DEFINITIONS.items():
        if cid not in d["chambers"]:
            d["chambers"][cid] = {
                "type": cdef["type"],
                "capacity": cdef["default_capacity"],
                "test_type": None,
                "interval_hours": None,
                "slots": {},
                "next_readout": None,
            }
    if "settings" not in d:
        d["settings"] = {"intervals": {k: v["hours"] for k, v in IEC_INTERVALS.items()}}

def persist():
    save_data(st.session_state.data)

# ─── Business logic ───────────────────────────────────────────────────────────

def chamber_occupancy(ch):
    cap = ch.get("capacity") or 0
    occ = sum(1 for v in ch["slots"].values() if v)
    return occ, cap

def free_positions(ch):
    cap = ch.get("capacity") or 0
    return [p for p in range(1, cap + 1) if not ch["slots"].get(str(p))]

def compute_next_readout(interval_hours):
    return (datetime.now() + timedelta(hours=interval_hours)).strftime("%Y-%m-%d %H:%M")

def load_sample(chamber_id, sample_id, position):
    d = st.session_state.data
    ch = d["chambers"][chamber_id]
    if not ch.get("capacity"):
        return False, f"{chamber_id} has no capacity configured. Set it in Chamber Config first."
    pos_key = str(position)
    if ch["slots"].get(pos_key):
        return False, f"Position {position} is already occupied."
    if sample_id not in d["samples"]:
        return False, f"Sample '{sample_id}' does not exist."
    ch["slots"][pos_key] = sample_id
    s = d["samples"][sample_id]
    s.setdefault("loadouts", []).append({
        "action": "load", "chamber": chamber_id,
        "position": position, "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    s["current_chamber"] = chamber_id
    s["current_position"] = position
    s["loaded"] = True
    interval = ch.get("interval_hours") or \
               d["settings"]["intervals"].get(ch.get("test_type"), 72)
    ch["next_readout"] = compute_next_readout(interval)
    persist()
    return True, "Sample loaded successfully."

def unload_sample(chamber_id, sample_id):
    d = st.session_state.data
    ch = d["chambers"][chamber_id]
    pos_key = next((k for k, v in ch["slots"].items() if v == sample_id), None)
    if pos_key is None:
        return False, f"'{sample_id}' not found in {chamber_id}."
    ch["slots"][pos_key] = None
    s = d["samples"][sample_id]
    s.setdefault("loadouts", []).append({
        "action": "unload", "chamber": chamber_id,
        "position": int(pos_key), "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })
    s["current_chamber"] = None
    s["current_position"] = None
    s["loaded"] = False
    persist()
    return True, "Sample unloaded. Cycle count unchanged."

def do_readout(chamber_id):
    d = st.session_state.data
    ch = d["chambers"][chamber_id]
    count = 0
    for pos_key, sid in ch["slots"].items():
        if sid:
            s = d["samples"].get(sid)
            if s:
                s["cycle_count"] = s.get("cycle_count", 0) + 1
                s.setdefault("loadouts", []).append({
                    "action": "readout", "chamber": chamber_id,
                    "cycle": s["cycle_count"],
                    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                })
                count += 1
    interval = ch.get("interval_hours") or \
               d["settings"]["intervals"].get(ch.get("test_type"), 72)
    ch["next_readout"] = compute_next_readout(interval)
    persist()
    return count

# ─── CSS ─────────────────────────────────────────────────────────────────────

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Share+Tech+Mono&family=Barlow:wght@300;400;600;700&display=swap');

html, body, [class*="css"] {
    font-family: 'Barlow', sans-serif;
    background: #0d1117;
    color: #c9d1d9;
}
.main-header {
    font-family: 'Share Tech Mono', monospace;
    font-size: 1.85rem; color: #58a6ff;
    letter-spacing: .14em;
    border-bottom: 1px solid #21262d;
    padding-bottom: .5rem; margin-bottom: 1.3rem;
}
.section-header {
    font-family: 'Share Tech Mono', monospace;
    font-size: .78rem; color: #58a6ff;
    letter-spacing: .12em; text-transform: uppercase;
    border-bottom: 1px solid #21262d;
    padding-bottom: .28rem; margin: 1.1rem 0 .65rem;
}
.chamber-card {
    background: #161b22; border: 1px solid #21262d;
    border-radius: 8px; padding: .85rem 1rem .95rem;
    margin-bottom: .75rem;
}
.chamber-card.full     { border-color: #f85149; }
.chamber-card.partial  { border-color: #d29922; }
.chamber-card.uncfg    { border-color: #21262d; opacity: .55; }

.chamber-title {
    font-family: 'Share Tech Mono', monospace;
    font-size: .92rem; color: #e6edf3; font-weight: 700; letter-spacing: .07em;
}
.badge {
    display: inline-block; padding: 1px 6px; border-radius: 9px;
    font-size: .62rem; font-weight: 600;
    letter-spacing: .05em; text-transform: uppercase;
    margin-left: 4px; vertical-align: middle;
}
.b-full    { background:#f8514918; color:#f85149; border:1px solid #f85149; }
.b-partial { background:#d2992218; color:#d29922; border:1px solid #d29922; }
.b-empty   { background:#30363d;   color:#8b949e; border:1px solid #30363d; }
.b-uncfg   { background:#21262d;   color:#484f58; border:1px solid #30363d; }
.b-env     { background:#1f6feb18; color:#58a6ff; border:1px solid #1f6feb; }
.b-oven    { background:#a3681518; color:#e3b341; border:1px solid #a36815; }
.b-shock   { background:#6e40c918; color:#a371f7; border:1px solid #6e40c9; }

.slot-grid { display:flex; flex-wrap:wrap; gap:3px; margin-top:.5rem; }
.slot {
    width:25px; height:25px; border-radius:3px;
    display:flex; align-items:center; justify-content:center;
    font-size:.5rem; font-family:'Share Tech Mono',monospace; border:1px solid;
}
.s-occ  { background:#1f6feb22; border-color:#58a6ff; color:#58a6ff; }
.s-free { background:#161b22;   border-color:#21262d; color:#21262d; }

.mlabel { color:#8b949e; text-transform:uppercase; font-size:.6rem; letter-spacing:.07em; }
.mval   { color:#e6edf3; font-family:'Share Tech Mono',monospace; font-size:.8rem; }
.nextro { color:#3fb950; font-family:'Share Tech Mono',monospace; font-size:.72rem; }
.dim    { color:#484f58; font-size:.7rem; }

div[data-testid="stSidebar"] {
    background:#0d1117; border-right:1px solid #21262d;
}
</style>
""", unsafe_allow_html=True)

# ─── Boot ─────────────────────────────────────────────────────────────────────
init_data()
d = st.session_state.data

# ─── Sidebar ──────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 🔬 CHAMBER TRACKER")
    st.markdown("---")
    menu = st.radio("Navigate", [
        "📊  Dashboard",
        "➕  Add Sample",
        "⬆   Load Sample",
        "⬇   Unload Sample",
        "📋  Log Readout",
        "⚙   Chamber Config",
        "🕒  Sample History",
        "⚙   Settings",
    ])
    st.markdown("---")
    st.markdown(
        f"<span style='font-family:Share Tech Mono,monospace;font-size:.68rem;color:#484f58'>"
        f"{datetime.now().strftime('%Y-%m-%d  %H:%M')}</span>",
        unsafe_allow_html=True,
    )


# ═══════════════════════════════════════════════════════════════════════════════
#  DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════════
if menu == "📊  Dashboard":
    st.markdown('<div class="main-header">CHAMBER LOADOUT DASHBOARD</div>', unsafe_allow_html=True)

    total_s  = len(d["samples"])
    loaded_s = sum(1 for s in d["samples"].values() if s.get("loaded"))
    total_sl = sum((c.get("capacity") or 0) for c in d["chambers"].values())
    used_sl  = sum(sum(1 for v in c["slots"].values() if v) for c in d["chambers"].values())

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total Samples",    total_s)
    m2.metric("Currently Loaded", loaded_s)
    m3.metric("Configured Slots", total_sl)
    m4.metric("Slots In Use",     f"{used_sl} / {total_sl}")
    st.markdown("---")

    def render_group(title, prefix):
        st.markdown(f'<div class="section-header">{title}</div>', unsafe_allow_html=True)
        cols = st.columns(4)
        ci = 0
        for cid, cdef in CHAMBER_DEFINITIONS.items():
            if not cid.startswith(prefix):
                continue
            ch  = d["chambers"][cid]
            cap = ch.get("capacity") or 0
            occ = sum(1 for v in ch["slots"].values() if v)

            if cap == 0:
                sc, stat = "uncfg", '<span class="badge b-uncfg">Unconfigured</span>'
            elif occ == 0:
                sc, stat = "empty",   '<span class="badge b-empty">Empty</span>'
            elif occ >= cap:
                sc, stat = "full",    '<span class="badge b-full">Full</span>'
            else:
                sc, stat = "partial", f'<span class="badge b-partial">{occ}/{cap}</span>'

            tb = {"ENV": "b-env", "OVN": "b-oven", "TSK": "b-shock"}[prefix]
            tn = {"ENV": "ENV", "OVN": "OVEN", "TSK": "SHOCK"}[prefix]
            type_badge = f'<span class="badge {tb}">{tn}</span>'

            if cap > 0:
                slots_html = '<div class="slot-grid">'
                for p in range(1, cap + 1):
                    sid_in = ch["slots"].get(str(p))
                    css    = "s-occ" if sid_in else "s-free"
                    tip    = sid_in if sid_in else str(p)
                    slots_html += f'<div class="slot {css}" title="{tip}">{p}</div>'
                slots_html += "</div>"
            else:
                slots_html = '<div class="dim">Configure capacity first</div>'

            test_lbl = ch.get("test_type") or "—"
            next_ro  = ch.get("next_readout") or "—"

            with cols[ci % 4]:
                st.markdown(f"""
                <div class="chamber-card {sc}">
                  <span class="chamber-title">{cid}</span>{type_badge}{stat}
                  <div style="display:flex;gap:1rem;margin-top:.4rem;">
                    <div><div class="mlabel">Test</div><div class="mval">{test_lbl}</div></div>
                    <div><div class="mlabel">Slots</div><div class="mval">{occ}/{cap if cap else '?'}</div></div>
                  </div>
                  {slots_html}
                  <div style="margin-top:.4rem;">
                    <span class="mlabel">Next readout: </span>
                    <span class="nextro">{next_ro}</span>
                  </div>
                </div>""", unsafe_allow_html=True)
            ci += 1

    render_group("Environmental Chambers", "ENV")
    render_group("Ovens", "OVN")
    render_group("Thermal Shock", "TSK")


# ═══════════════════════════════════════════════════════════════════════════════
#  ADD SAMPLE
# ═══════════════════════════════════════════════════════════════════════════════
elif menu == "➕  Add Sample":
    st.header("Add New Sample")

    with st.form("add_sample"):
        sid  = st.text_input("Sample ID *", placeholder="e.g. SP-2024-001")
        desc = st.text_input("Description / Panel Type", placeholder="e.g. 400 W Mono PERC")
        test = st.selectbox("Assigned Test Type", TEST_TYPES)
        st.caption(IEC_INTERVALS[test]["note"])
        go = st.form_submit_button("➕ Add Sample")

    if go:
        sid = sid.strip()
        if not sid:
            st.error("Sample ID is required.")
        elif sid in d["samples"]:
            st.warning(f"Sample '{sid}' already exists.")
        else:
            d["samples"][sid] = {
                "description": desc.strip(),
                "test_type": test,
                "cycle_count": 0,
                "loaded": False,
                "current_chamber": None,
                "current_position": None,
                "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "loadouts": [],
            }
            persist()
            st.success(f"✅ Sample **{sid}** added.")

    if d["samples"]:
        st.markdown("### All Samples")
        rows = []
        for s_id, s in d["samples"].items():
            rows.append({
                "Sample ID":   s_id,
                "Description": s.get("description", ""),
                "Test Type":   s.get("test_type", ""),
                "Cycles":      s.get("cycle_count", 0),
                "Status":      "Loaded ✅" if s.get("loaded") else "Unloaded",
                "Chamber":     s.get("current_chamber") or "—",
                "Position":    s.get("current_position") or "—",
            })
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


# ═══════════════════════════════════════════════════════════════════════════════
#  LOAD SAMPLE
# ═══════════════════════════════════════════════════════════════════════════════
elif menu == "⬆   Load Sample":
    st.header("Load Sample into Chamber")

    unloaded = [sid for sid, s in d["samples"].items() if not s.get("loaded")]
    if not d["samples"]:
        st.warning("No samples yet. Add a sample first.")
    elif not unloaded:
        st.info("All samples are currently loaded.")
    else:
        sel_sample  = st.selectbox("Sample to Load", unloaded)
        sel_chamber = st.selectbox("Chamber", list(CHAMBER_DEFINITIONS.keys()))
        ch  = d["chambers"][sel_chamber]
        cap = ch.get("capacity") or 0

        if not cap:
            st.error(f"**{sel_chamber}** has no capacity set. Go to Chamber Config first.")
        else:
            fp = free_positions(ch)
            occ, _ = chamber_occupancy(ch)
            st.info(
                f"**{sel_chamber}** — {ch.get('test_type') or 'No test assigned'}  |  "
                f"Occupancy: {occ}/{cap}  |  Free: {len(fp)}"
            )
            if not fp:
                st.error("Chamber is full — unload a sample before loading another.")
            else:
                sel_pos = st.selectbox("Position", fp)
                if st.button("⬆ Load Sample", type="primary"):
                    ok, msg = load_sample(sel_chamber, sel_sample, sel_pos)
                    (st.success if ok else st.error)(msg)
                    if ok:
                        st.rerun()

                st.markdown(f"#### Slot Map — {sel_chamber}")
                cols = st.columns(10)
                for pos in range(1, cap + 1):
                    sid_in = ch["slots"].get(str(pos))
                    bg     = "#1f6feb" if sid_in else "#21262d"
                    tip    = sid_in if sid_in else f"Free slot {pos}"
                    cols[(pos - 1) % 10].markdown(
                        f"<div title='{tip}' style='background:{bg};border-radius:4px;"
                        f"padding:5px 2px;font-size:.58rem;text-align:center;margin:2px;"
                        f"font-family:Share Tech Mono,monospace;color:#e6edf3;'>{pos}</div>",
                        unsafe_allow_html=True,
                    )


# ═══════════════════════════════════════════════════════════════════════════════
#  UNLOAD SAMPLE
# ═══════════════════════════════════════════════════════════════════════════════
elif menu == "⬇   Unload Sample":
    st.header("Unload Sample from Chamber")

    loaded = [sid for sid, s in d["samples"].items() if s.get("loaded")]
    if not loaded:
        st.info("No samples are currently loaded.")
    else:
        sel_sample = st.selectbox("Sample to Unload", loaded)
        s = d["samples"][sel_sample]
        st.info(
            f"In **{s.get('current_chamber','—')}** at position **{s.get('current_position','—')}**  |  "
            f"Cycles: **{s.get('cycle_count',0)}** (will not change on unload)"
        )
        if st.button("⬇ Unload Sample", type="primary"):
            ok, msg = unload_sample(s["current_chamber"], sel_sample)
            (st.success if ok else st.error)(msg)
            if ok:
                st.rerun()


# ═══════════════════════════════════════════════════════════════════════════════
#  LOG READOUT
# ═══════════════════════════════════════════════════════════════════════════════
elif menu == "📋  Log Readout":
    st.header("Log Readout")
    st.markdown(
        "Increments the **cycle count** for every sample *currently loaded* in the "
        "selected chamber and schedules the next readout. Unloaded samples are unaffected."
    )

    sel_chamber = st.selectbox("Chamber", list(CHAMBER_DEFINITIONS.keys()))
    ch  = d["chambers"][sel_chamber]
    occ, cap = chamber_occupancy(ch)
    interval  = ch.get("interval_hours") or \
                d["settings"]["intervals"].get(ch.get("test_type"), 72)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Test Type",    ch.get("test_type") or "—")
    c2.metric("Occupancy",    f"{occ}/{cap if cap else '?'}")
    c3.metric("Interval",     f"{interval} h")
    c4.metric("Next Readout", ch.get("next_readout") or "—")

    loaded_here = [(k, v) for k, v in ch["slots"].items() if v]
    if loaded_here:
        rows = []
        for pos_key, sid in sorted(loaded_here, key=lambda x: int(x[0])):
            s = d["samples"].get(sid, {})
            rows.append({
                "Pos":       int(pos_key),
                "Sample ID": sid,
                "Desc":      s.get("description", ""),
                "Cycles":    s.get("cycle_count", 0),
            })
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        confirm = st.checkbox(f"Confirm readout for all {occ} loaded sample(s) in {sel_chamber}")
        if st.button("📋 Log Readout", type="primary"):
            if confirm:
                n = do_readout(sel_chamber)
                next_ro = d["chambers"][sel_chamber]["next_readout"]
                st.success(f"✅ {n} sample(s) incremented. Next readout: **{next_ro}**")
                st.rerun()
            else:
                st.warning("Check the confirm box to proceed.")
    else:
        st.info("No samples currently loaded in this chamber.")


# ═══════════════════════════════════════════════════════════════════════════════
#  CHAMBER CONFIG
# ═══════════════════════════════════════════════════════════════════════════════
elif menu == "⚙   Chamber Config":
    st.header("Chamber Configuration")

    sel  = st.selectbox("Select Chamber", list(CHAMBER_DEFINITIONS.keys()))
    ch   = d["chambers"][sel]
    cdef = CHAMBER_DEFINITIONS[sel]

    cap_display = ch.get("capacity")
    st.markdown(
        f"**Type:** {cdef['type']}  |  "
        f"**Capacity:** {cap_display if cap_display else '⚠ Not set'}  |  "
        f"**Occupancy:** {sum(1 for v in ch['slots'].values() if v)}"
    )

    with st.form("config_form"):
        # Capacity
        default_cap = int(ch.get("capacity") or (cdef["default_capacity"] or 16))
        cap_input = st.number_input(
            "Capacity (slots)",
            min_value=1, max_value=100, value=default_cap,
            help="Physical number of sample slots in this chamber.",
        )

        # Test type
        test_opts = ["— Not Set —"] + TEST_TYPES
        curr_test = ch.get("test_type")
        curr_idx  = (TEST_TYPES.index(curr_test) + 1) if curr_test in TEST_TYPES else 0
        test_sel  = st.selectbox("Test Type", test_opts, index=curr_idx)

        if test_sel != "— Not Set —":
            st.caption(IEC_INTERVALS[test_sel]["note"])
            default_iv = int(d["settings"]["intervals"].get(test_sel,
                             IEC_INTERVALS[test_sel]["hours"]))
        else:
            default_iv = int(ch.get("interval_hours") or 72)

        iv_input = st.number_input(
            "Readout Interval (hours)", min_value=1, value=default_iv
        )
        go = st.form_submit_button("💾 Save")

    if go:
        ch["capacity"]       = cap_input
        ch["test_type"]      = test_sel if test_sel != "— Not Set —" else None
        ch["interval_hours"] = iv_input
        persist()
        st.success(f"{sel} saved — capacity {cap_input}, interval {iv_input} h.")


# ═══════════════════════════════════════════════════════════════════════════════
#  SAMPLE HISTORY
# ═══════════════════════════════════════════════════════════════════════════════
elif menu == "🕒  Sample History":
    st.header("Sample History")

    if not d["samples"]:
        st.info("No samples yet.")
    else:
        sel = st.selectbox("Select Sample", list(d["samples"].keys()))
        s   = d["samples"][sel]

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Cycle Count", s.get("cycle_count", 0))
        c2.metric("Status",      "Loaded ✅" if s.get("loaded") else "Unloaded")
        c3.metric("Chamber",     s.get("current_chamber") or "—")
        c4.metric("Position",    s.get("current_position") or "—")

        st.markdown(
            f"**Test:** {s.get('test_type','—')}  |  "
            f"**Description:** {s.get('description','—')}  |  "
            f"**Created:** {s.get('created','—')}"
        )

        # IEC progress bar if test has a total cycle target
        test = s.get("test_type")
        if test and IEC_INTERVALS.get(test, {}).get("total_cycles"):
            total  = IEC_INTERVALS[test]["total_cycles"]
            cycles = s.get("cycle_count", 0)
            pct    = min(cycles / total, 1.0)
            st.markdown(f"**IEC 61215 Progress — {test}:** {cycles} / {total} cycles")
            st.progress(pct)

        if s.get("loadouts"):
            st.markdown("### Event Log")
            rows = []
            for ev in reversed(s["loadouts"]):
                rows.append({
                    "Timestamp": ev.get("timestamp"),
                    "Action":    ev.get("action", "").upper(),
                    "Chamber":   ev.get("chamber", "—"),
                    "Position":  ev.get("position", "—"),
                    "Cycle #":   ev.get("cycle", "—"),
                })
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.info("No events logged yet.")


# ═══════════════════════════════════════════════════════════════════════════════
#  SETTINGS
# ═══════════════════════════════════════════════════════════════════════════════
elif menu == "⚙   Settings":
    st.header("Settings — Readout Intervals")
    st.markdown(
        "These are the **default** intervals applied when a chamber's test type is first set. "
        "Per-chamber overrides live in Chamber Config."
    )

    st.markdown("### IEC 61215 Reference")
    ref_rows = [
        {
            "Test Type": t,
            "Default Interval (h)": IEC_INTERVALS[t]["hours"],
            "Total Target": (
                f"{IEC_INTERVALS[t]['total_cycles']} cycles"
                if IEC_INTERVALS[t].get("total_cycles")
                else "1000 h" if t == "Damp Heat" else "—"
            ),
            "Standard Note": IEC_INTERVALS[t]["note"],
        }
        for t in TEST_TYPES
    ]
    st.dataframe(pd.DataFrame(ref_rows), use_container_width=True, hide_index=True)

    st.markdown("### Override Defaults")
    with st.form("settings_form"):
        new_ivs = {}
        for t in TEST_TYPES:
            new_ivs[t] = st.number_input(
                t, min_value=1,
                value=int(d["settings"]["intervals"].get(t, IEC_INTERVALS[t]["hours"]))
            )
        if st.form_submit_button("💾 Save Defaults"):
            d["settings"]["intervals"] = new_ivs
            persist()
            st.success("Defaults saved.")

    st.markdown("---")
    st.markdown("### Danger Zone")
    if st.button("🗑 Reset ALL Data", type="secondary"):
        st.warning("This will permanently delete all samples, loadouts, and chamber assignments.")
        if st.button("⚠ Confirm — cannot be undone"):
            if os.path.exists(DATA_FILE):
                os.remove(DATA_FILE)
            del st.session_state.data
            st.rerun()