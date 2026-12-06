import os
import tempfile
import streamlit as st
import cadquery as cq

# Importa le funzioni di calcolo e generazione dai tuoi due script originali
import special_section_generator as special_gen
import circular_section_generator as circular_gen

st.set_page_config(page_title="Spring STEP Generator", page_icon="⚙️", layout="centered")

st.title("⚙️ Compression Spring STEP Generator")
st.markdown("Configura i parametri della molla e scarica direttamente il modello 3D in formato `.step`.")

# --- 1. SCELTA TIPOLOGIA SEZIONE ---
section_type = st.radio(
    "Seleziona la sezione del filo:",
    ["Sezione Circolare (Circular)", "Sezione Rettangolare / Speciale (Special)"],
    horizontal=True
)
is_circular = section_type.startswith("Sezione Circolare")

st.divider()

# --- 2. PARAMETRI GEOMETRICI ---
col1, col2 = st.columns(2)

with col1:
    st.subheader("Dimensioni Sezione")
    if is_circular:
        wire_diameter = st.number_input("Diametro filo (wire_diameter) [mm]", min_value=0.01, value=2.0, step=0.1)
    else:
        section_side_base = st.number_input("Base sezione (section_side_base) [mm]", min_value=0.01, value=3.0, step=0.1)
        section_side_high = st.number_input("Altezza sezione (section_side_high) [mm]", min_value=0.01, value=2.0, step=0.1)

    diameter_choice = st.selectbox(
        "Tipo di diametro",
        options=["E", "I"],
        format_func=lambda x: "E - Diametro Esterno (Outer)" if x == "E" else "I - Diametro Interno (Inner)"
    )
    diameter_label = "Diametro Esterno [mm]" if diameter_choice == "E" else "Diametro Interno [mm]"
    diameter = st.number_input(diameter_label, min_value=0.1, value=20.0, step=0.5)

with col2:
    st.subheader("Lunghezze e Spire")
    use_l0 = st.checkbox("Specifica Lunghezza Libera L0", value=True)
    free_length_l0 = st.number_input("Lunghezza libera L0 [mm]", min_value=0.1, value=50.0, step=1.0) if use_l0 else None

    use_nt = st.checkbox("Specifica Numero Spire (nt)", value=True)
    num_coils = st.number_input("Numero spire totali (nt)", min_value=0.5, value=8.0, step=0.5) if use_nt else None

    use_pitch = st.checkbox("Specifica Passo (Pitch) manualmente", value=False)
    pitch_input = st.number_input("Passo attivo (pitch) [mm]", min_value=0.1, value=6.0, step=0.1) if use_pitch else None

    with st.expander("Lunghezze di riferimento opzionali (L1, L2)"):
        load_length_l1 = st.number_input("L1 [mm] (0 = ignora)", min_value=0.0, value=0.0, step=1.0)
        load_length_l2 = st.number_input("L2 [mm] (0 = ignora)", min_value=0.0, value=0.0, step=1.0)

st.divider()

# --- 3. TERMINALI E MOLATURA ---
st.subheader("Configurazione Terminali")
col3, col4 = st.columns(2)

terminal_options = {
    "1": "1) Aperta non molata (Open, not ground)",
    "2": "2) Aperta molata (Open, ground)",
    "3": "3) Accostata non molata (Closed, not ground)",
    "4": "4) Accostata molata (Closed, ground)",
}

with col3:
    terminal_type = st.selectbox(
        "Tipo di terminale",
        options=list(terminal_options.keys()),
        index=3,  # Default: Accostata molata
        format_func=lambda k: terminal_options[k]
    )

is_open = terminal_type in ("1", "2")
is_closed = terminal_type in ("3", "4")
is_ground = terminal_type in ("2", "4")

with col4:
    if is_closed:
        end_coils_per_side = st.number_input("Spire terminali per lato (end coils)", min_value=0.0, value=1.0, step=0.25)
    else:
        end_coils_per_side = 0.0

    if is_ground:
        grind_percent = st.number_input("Percentuale molatura per lato (%)", min_value=0.0, max_value=90.0, value=25.0, step=5.0)
    else:
        grind_percent = 0.0

st.divider()

# --- 4. GENERAZIONE E DOWNLOAD ---
if st.button("🚀 Genera Modello 3D (.STEP)", type="primary", use_container_width=True):
    try:
        with st.spinner("Generazione geometria CAD in corso... Attendere qualche secondo."):
            if is_circular:
                mean_radius = circular_gen.compute_mean_radius(diameter, diameter_choice, wire_diameter)
                thickness = wire_diameter
                compute_split = circular_gen.compute_turn_split
            else:
                mean_radius = special_gen.compute_mean_radius(diameter, diameter_choice, section_side_base)
                thickness = section_side_high
                compute_split = special_gen.compute_turn_split

            # Calcolo del passo se non inserito manualmente
            if pitch_input is None:
                if free_length_l0 is None or num_coils is None:
                    raise ValueError("Se non inserisci il passo manualmente, devi specificare sia L0 che il numero di spire (nt).")
                effective_end_turns, active_turns = compute_split(num_coils, end_coils_per_side, is_closed)
                closed_end_thickness = (2.0 * effective_end_turns * thickness) if is_closed else 0.0

                if is_closed:
                    pitch = (free_length_l0 - closed_end_thickness) / active_turns
                else:
                    pitch = free_length_l0 / num_coils

                if pitch <= 0:
                    raise ValueError("Il passo calcolato è <= 0. Controlla L0, il numero di spire e lo spessore del filo.")
            else:
                pitch = pitch_input

            # Calcolo spire se non inserite manualmente
            nt_val = num_coils
            if nt_val is None:
                if free_length_l0 is None:
                    raise ValueError("Devi inserire almeno il numero di spire (nt) o la lunghezza libera L0.")
                effective_end_turns, _ = compute_split(max(free_length_l0 / pitch, 1.0), end_coils_per_side, is_closed)
                closed_end_thickness = (2.0 * effective_end_turns * thickness) if is_closed else 0.0
                nt_val = max((free_length_l0 - closed_end_thickness) / pitch, 1.0)

            grind_amount = (grind_percent / 100.0) * thickness if is_ground else 0.0

            # Costruzione della molla 3D
            if is_circular:
                spring = circular_gen.create_circular_spring(
                    mean_radius=mean_radius,
                    wire_diameter=wire_diameter,
                    total_turns=nt_val,
                    active_pitch=pitch,
                    end_coils_per_side=end_coils_per_side,
                    is_closed=is_closed,
                    is_ground=is_ground,
                    grind_amount=grind_amount,
                    target_l0=free_length_l0,
                )
                to_shape = circular_gen._to_shape
                filename = f"circular_section_d{wire_diameter:g}.step"
            else:
                spring = special_gen.create_variable_pitch_spring(
                    mean_radius=mean_radius,
                    section_side_base=section_side_base,
                    section_side_high=section_side_high,
                    total_turns=nt_val,
                    active_pitch=pitch,
                    end_coils_per_side=end_coils_per_side,
                    is_closed=is_closed,
                    is_ground=is_ground,
                    grind_amount=grind_amount,
                    target_l0=free_length_l0,
                )
                to_shape = special_gen._to_shape
                filename = f"special_section_{section_side_base:g}x{section_side_high:g}.step"

            # Calcolo dimensioni finali per riepilogo
            final_bbox = to_shape(spring).BoundingBox()
            actual_length = final_bbox.ymax - final_bbox.ymin

            # Esportazione su file temporaneo e lettura in memoria per il browser
            with tempfile.NamedTemporaryFile(delete=False, suffix=".step") as tmp_file:
                tmp_path = tmp_file.name

            cq.exporters.export(spring, tmp_path)
            with open(tmp_path, "rb") as f:
                step_bytes = f.read()
            os.remove(tmp_path)

            # Salvataggio nello stato della sessione per mantenere il pulsante visibile
            st.session_state["step_data"] = step_bytes
            st.session_state["step_filename"] = filename
            st.session_state["summary"] = {
                "actual_length": actual_length,
                "pitch": pitch,
                "nt": nt_val,
                "l1": load_length_l1 if load_length_l1 > 0 else None,
                "l2": load_length_l2 if load_length_l2 > 0 else None,
            }

    except Exception as e:
        st.error(f"Errore durante la generazione: {e}")

# --- 5. PULSANTE DI DOWNLOAD BROWSER ---
if "step_data" in st.session_state:
    summary = st.session_state["summary"]
    st.success(
        f"✅ Molla generata con successo! | "
        f"**Lunghezza reale Y:** {summary['actual_length']:.3f} mm | "
        f"**Passo attivo:** {summary['pitch']:.3f} mm | "
        f"**Spire:** {summary['nt']:.2f}"
    )
    if summary["l1"] or summary["l2"]:
        st.info(f"Quote di riferimento -> L1: {summary['l1']} mm | L2: {summary['l2']} mm")

    st.download_button(
        label=f"📥 Scarica {st.session_state['step_filename']}",
        data=st.session_state["step_data"],
        file_name=st.session_state["step_filename"],
        mime="application/step",
        type="primary",
        use_container_width=True
    )