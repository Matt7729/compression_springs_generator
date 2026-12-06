import math
import os
from typing import Optional
import cadquery as cq


def prompt_float(
    prompt: str,
    default: Optional[float] = None,
    min_value: Optional[float] = None,
    required: bool = False,
) -> Optional[float]:
    while True:
        if required:
            suffix = ""
        elif default is not None:
            suffix = f" [default: {default}]"
        else:
            suffix = " [optional, Enter to skip]"

        raw = input(f"{prompt}{suffix}: ").strip().replace(",", ".")
        if raw == "":
            if required:
                print("This value is required. Please enter a number.")
                continue
            return default

        try:
            value = float(raw)
            if min_value is not None and value <= min_value:
                print(f"Please enter a value greater than {min_value}.")
                continue
            return value
        except ValueError:
            print("Invalid number. Please try again.")


def prompt_diameter_type() -> str:
    while True:
        choice = input("Select diameter type ('E' for Outer Diameter, 'I' for Inner Diameter): ").strip().upper()
        if choice in ("E", "I"):
            return choice
        print("Invalid input. Enter 'E' or 'I'.")


def prompt_terminal_type() -> str:
    while True:
        print("Select terminal type:")
        print("  1) Open, not ground (Aperta non molata)")
        print("  2) Open, ground (Aperta molata)")
        print("  3) Closed, not ground (Accostata non molata)")
        print("  4) Closed, ground (Accostata molata)")
        choice = input("Select [1/2/3/4]: ").strip()
        if choice in ("1", "2", "3", "4"):
            return choice
        print("Invalid input. Enter 1, 2, 3, or 4.")


def compute_mean_radius(diameter: float, diameter_type: str, section_side_base: float) -> float:
    if diameter_type == "E":
        mean_radius = (diameter - section_side_base) / 2.0
    else:
        mean_radius = (diameter + section_side_base) / 2.0

    if mean_radius <= 0:
        raise ValueError("Mean radius must be positive. Check diameter and section_side_base.")
    return mean_radius


def _to_shape(obj: object) -> cq.Shape:
    if hasattr(obj, "val") and callable(getattr(obj, "val")):
        return obj.val()
    if isinstance(obj, cq.Shape):
        return obj
    raise TypeError(f"Expected a CadQuery Shape or Workplane, got {type(obj).__name__}.")


def compute_turn_split(total_turns: float, end_coils_per_side: float, is_closed: bool) -> tuple[float, float]:
    end_turns = end_coils_per_side if (is_closed and end_coils_per_side > 0.0) else 0.0
    if 2.0 * end_turns >= total_turns:
        end_turns = max(0.0, (total_turns - 0.5) / 2.0)
    active_turns = max(total_turns - 2.0 * end_turns, 0.25)
    return end_turns, active_turns


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 <= edge0:
        return 1.0 if x >= edge1 else 0.0
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def _local_pitch_at_turn(
    turn_pos: float,
    total_turns: float,
    end_turns: float,
    active_pitch: float,
    closed_pitch: float,
    is_closed: bool,
) -> float:
    if not is_closed or end_turns <= 0.0:
        return active_pitch

    transition = min(0.35, end_turns * 0.35)
    start_active = max(end_turns - transition, 0.0)
    start_end = end_turns

    end_active_start = max(total_turns - end_turns, start_end)
    end_active_end = min(end_active_start + transition, total_turns)

    if turn_pos <= start_active:
        return closed_pitch
    if turn_pos < start_end:
        w = _smoothstep(start_active, start_end, turn_pos)
        return closed_pitch + w * (active_pitch - closed_pitch)
    if turn_pos <= end_active_start:
        return active_pitch
    if turn_pos < end_active_end:
        w = _smoothstep(end_active_start, end_active_end, turn_pos)
        return active_pitch + w * (closed_pitch - active_pitch)
    return closed_pitch


def _sample_z_along_turns(
    total_turns: float,
    active_pitch: float,
    closed_pitch: float,
    end_turns: float,
    is_closed: bool,
    num_steps: int,
) -> list[tuple[float, float]]:
    dt_turn = total_turns / num_steps
    samples: list[tuple[float, float]] = [(0.0, 0.0)]
    z_coord = 0.0

    for i in range(1, num_steps + 1):
        t_turn = i * dt_turn
        prev_turn = (i - 1) * dt_turn
        mid_turn = 0.5 * (prev_turn + t_turn)
        p_local = _local_pitch_at_turn(
            turn_pos=mid_turn,
            total_turns=total_turns,
            end_turns=end_turns,
            active_pitch=active_pitch,
            closed_pitch=closed_pitch,
            is_closed=is_closed,
        )
        z_coord += p_local * dt_turn
        samples.append((t_turn, z_coord))

    return samples


def _make_aligned_section_wire(
    mean_radius: float,
    section_side_base: float,
    section_side_high: float,
    theta: float,
    z_coord: float,
) -> cq.Wire:
    """
    Creates a rectangular profile at angle theta and height z_coord with:
    - width (section_side_base) along radial direction (cos(theta), sin(theta), 0)
    - height (section_side_high) along coil axis +Z (0, 0, 1)
    """
    half_b = 0.5 * section_side_base
    half_h = 0.5 * section_side_high

    rad_x = math.cos(theta)
    rad_y = math.sin(theta)

    r_inner = mean_radius - half_b
    r_outer = mean_radius + half_b
    z_bot = z_coord - half_h
    z_top = z_coord + half_h

    p0 = cq.Vector(r_inner * rad_x, r_inner * rad_y, z_bot)
    p1 = cq.Vector(r_outer * rad_x, r_outer * rad_y, z_bot)
    p2 = cq.Vector(r_outer * rad_x, r_outer * rad_y, z_top)
    p3 = cq.Vector(r_inner * rad_x, r_inner * rad_y, z_top)

    e0 = cq.Edge.makeLine(p0, p1)
    e1 = cq.Edge.makeLine(p1, p2)
    e2 = cq.Edge.makeLine(p2, p3)
    e3 = cq.Edge.makeLine(p3, p0)
    return cq.Wire.assembleEdges([e0, e1, e2, e3])


def _build_loft_from_turn_range(
    mean_radius: float,
    section_side_base: float,
    section_side_high: float,
    t_start: float,
    t_end: float,
    z_start: float,
    pitch_func,
    sections_per_turn: int = 36,
) -> cq.Shape:
    span_turns = max(t_end - t_start, 1e-4)
    num_steps = max(int(math.ceil(span_turns * sections_per_turn)), 16)
    dt = span_turns / num_steps

    z_curr = z_start
    wires: list[cq.Wire] = [
        _make_aligned_section_wire(
            mean_radius=mean_radius,
            section_side_base=section_side_base,
            section_side_high=section_side_high,
            theta=2.0 * math.pi * t_start,
            z_coord=z_curr,
        )
    ]

    for i in range(1, num_steps + 1):
        t_prev = t_start + (i - 1) * dt
        t_curr = t_start + i * dt
        mid_t = 0.5 * (t_prev + t_curr)
        z_curr += pitch_func(mid_t) * dt
        wires.append(
            _make_aligned_section_wire(
                mean_radius=mean_radius,
                section_side_base=section_side_base,
                section_side_high=section_side_high,
                theta=2.0 * math.pi * t_curr,
                z_coord=z_curr,
            )
        )

    lofted = cq.Solid.makeLoft(wires, ruled=False)
    if lofted.isValid():
        return lofted

    points = []
    z_pt = z_start
    for i in range(num_steps + 1):
        t_curr = t_start + i * dt
        if i > 0:
            t_prev = t_start + (i - 1) * dt
            z_pt += pitch_func(0.5 * (t_prev + t_curr)) * dt
        th = 2.0 * math.pi * t_curr
        points.append(cq.Vector(mean_radius * math.cos(th), mean_radius * math.sin(th), z_pt))

    spine = cq.Wire.assembleEdges([cq.Edge.makeSpline(points)])
    swept = (
        cq.Workplane("XZ")
        .center(mean_radius, 0.0)
        .rect(section_side_base, section_side_high)
        .sweep(spine, isFrenet=False)
    )
    return _to_shape(swept)


def build_radially_aligned_variable_spring_z(
    mean_radius: float,
    section_side_base: float,
    section_side_high: float,
    total_turns: float,
    active_pitch: float,
    closed_pitch: float,
    end_turns: float,
    is_closed: bool,
    sections_per_turn: int = 36,
) -> cq.Shape:
    def pitch_fn(turn_pos: float) -> float:
        return _local_pitch_at_turn(
            turn_pos=turn_pos,
            total_turns=total_turns,
            end_turns=end_turns,
            active_pitch=active_pitch,
            closed_pitch=closed_pitch,
            is_closed=is_closed,
        )

    main_body = _build_loft_from_turn_range(
        mean_radius=mean_radius,
        section_side_base=section_side_base,
        section_side_high=section_side_high,
        t_start=0.0,
        t_end=total_turns,
        z_start=0.0,
        pitch_func=pitch_fn,
        sections_per_turn=sections_per_turn,
    )

    if not is_closed:
        return main_body

    extension_turns = 0.35
    samples = _sample_z_along_turns(
        total_turns=total_turns,
        active_pitch=active_pitch,
        closed_pitch=closed_pitch,
        end_turns=end_turns,
        is_closed=is_closed,
        num_steps=max(int(math.ceil(total_turns * sections_per_turn)), 48),
    )
    z_at_total = samples[-1][1]

    top_ext = _build_loft_from_turn_range(
        mean_radius=mean_radius,
        section_side_base=section_side_base,
        section_side_high=section_side_high,
        t_start=total_turns,
        t_end=total_turns + extension_turns,
        z_start=z_at_total,
        pitch_func=lambda _t: closed_pitch,
        sections_per_turn=sections_per_turn,
    )

    bot_ext = _build_loft_from_turn_range(
        mean_radius=mean_radius,
        section_side_base=section_side_base,
        section_side_high=section_side_high,
        t_start=-extension_turns,
        t_end=0.0,
        z_start=-extension_turns * closed_pitch,
        pitch_func=lambda _t: closed_pitch,
        sections_per_turn=sections_per_turn,
    )

    combined = main_body
    for part in (bot_ext, top_ext):
        try:
            fused = combined.fuse(part)
            if fused.isValid():
                combined = fused
        except Exception:
            pass

    return combined


def _apply_symmetric_end_grinding(
    spring_wp: cq.Workplane,
    grind_amount: float,
    section_side_base: float,
    section_side_high: float,
) -> cq.Workplane:
    if grind_amount <= 0.0:
        return spring_wp

    bbox = _to_shape(spring_wp).BoundingBox()
    total_y = bbox.ymax - bbox.ymin
    if total_y <= 2.0 * grind_amount + 0.5 * section_side_high:
        return spring_wp

    cx = (bbox.xmin + bbox.xmax) / 2.0
    cz = (bbox.zmin + bbox.zmax) / 2.0
    span_x = (bbox.xmax - bbox.xmin) + 4.0 * section_side_base + 20.0
    span_z = (bbox.zmax - bbox.zmin) + 4.0 * section_side_base + 20.0
    cutter_depth = grind_amount + 1.0

    bottom_cutter = (
        cq.Workplane("XY")
        .center(cx, cz)
        .box(span_x, span_z, cutter_depth, centered=(True, True, False))
        .rotate((cx, cz, 0.0), (cx + 1.0, cz, 0.0), -90.0)
    )
    b_bounds = _to_shape(bottom_cutter).BoundingBox()
    bottom_cutter = bottom_cutter.translate((0.0, (bbox.ymin + grind_amount - cutter_depth) - b_bounds.ymin, 0.0))

    top_cutter = (
        cq.Workplane("XY")
        .center(cx, cz)
        .box(span_x, span_z, cutter_depth, centered=(True, True, False))
        .rotate((cx, cz, 0.0), (cx + 1.0, cz, 0.0), -90.0)
    )
    t_bounds = _to_shape(top_cutter).BoundingBox()
    top_cutter = top_cutter.translate((0.0, (bbox.ymax - grind_amount) - t_bounds.ymin, 0.0))

    cut_res = spring_wp.cut(bottom_cutter).cut(top_cutter)
    if _to_shape(cut_res).isValid():
        bbox_after = _to_shape(cut_res).BoundingBox()
        return cut_res.translate((0.0, -bbox_after.ymin, 0.0))
    return spring_wp


def _build_single_pass_spring(
    mean_radius: float,
    section_side_base: float,
    section_side_high: float,
    total_turns: float,
    active_pitch: float,
    end_turns: float,
    is_closed: bool,
    is_ground: bool,
    grind_amount: float,
) -> cq.Workplane:
    closed_pitch = section_side_high
    raw_spring_z = build_radially_aligned_variable_spring_z(
        mean_radius=mean_radius,
        section_side_base=section_side_base,
        section_side_high=section_side_high,
        total_turns=total_turns,
        active_pitch=active_pitch,
        closed_pitch=closed_pitch,
        end_turns=end_turns,
        is_closed=is_closed,
    )

    spring_shape = _to_shape(raw_spring_z).rotate((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), -90.0)
    bbox = spring_shape.BoundingBox()
    spring_shape = spring_shape.translate((0.0, -bbox.ymin, 0.0))
    spring_wp = cq.Workplane(spring_shape)

    if is_ground and grind_amount > 0.0:
        spring_wp = _apply_symmetric_end_grinding(
            spring_wp=spring_wp,
            grind_amount=grind_amount,
            section_side_base=section_side_base,
            section_side_high=section_side_high,
        )

    return spring_wp


def create_variable_pitch_spring(
    mean_radius: float,
    section_side_base: float,
    section_side_high: float,
    total_turns: float,
    active_pitch: float,
    end_coils_per_side: float,
    is_closed: bool,
    is_ground: bool,
    grind_amount: float,
    target_l0: Optional[float],
) -> cq.Workplane:
    end_turns, active_turns = compute_turn_split(total_turns, end_coils_per_side, is_closed)
    closed_pitch = section_side_high

    effective_pitch = active_pitch
    if target_l0 is not None and target_l0 > 0.0:
        grind_compensation = (2.0 * grind_amount) if is_ground else 0.0
        closed_span = (2.0 * end_turns * closed_pitch) if is_closed else 0.0
        desired_span = max(target_l0 + grind_compensation - section_side_high - closed_span, active_turns * 0.1)
        effective_pitch = desired_span / active_turns

    spring_wp = _build_single_pass_spring(
        mean_radius=mean_radius,
        section_side_base=section_side_base,
        section_side_high=section_side_high,
        total_turns=total_turns,
        active_pitch=effective_pitch,
        end_turns=end_turns,
        is_closed=is_closed,
        is_ground=is_ground,
        grind_amount=grind_amount,
    )

    if target_l0 is not None and target_l0 > 0.0:
        max_iterations = 6
        tolerance = 1e-3
        for _ in range(max_iterations):
            bbox = _to_shape(spring_wp).BoundingBox()
            current_len = bbox.ymax - bbox.ymin
            diff = target_l0 - current_len
            if current_len <= 0.0 or abs(diff) <= tolerance:
                break

            effective_pitch = max(effective_pitch + diff / active_turns, 0.05)
            spring_wp = _build_single_pass_spring(
                mean_radius=mean_radius,
                section_side_base=section_side_base,
                section_side_high=section_side_high,
                total_turns=total_turns,
                active_pitch=effective_pitch,
                end_turns=end_turns,
                is_closed=is_closed,
                is_ground=is_ground,
                grind_amount=grind_amount,
            )

    return spring_wp


def build_step_path(destination_folder: str, section_side_base: float, section_side_high: float) -> str:
    clean_folder = os.path.normpath(destination_folder)
    last_folder = os.path.basename(clean_folder)
    filename = f"{last_folder}_{section_side_base:g}x{section_side_high:g}.step"
    return os.path.join(clean_folder, filename)


def main() -> None:
    print("=== Compression Spring STEP Generator ===")

    section_side_base = prompt_float("Enter section_side_base (mm)", min_value=0.0, required=True)
    section_side_high = prompt_float("Enter section_side_high (mm)", min_value=0.0, required=True)

    diameter_type = prompt_diameter_type()
    diameter_label = "Outer diameter" if diameter_type == "E" else "Inner diameter"
    diameter = prompt_float(f"Enter {diameter_label} (mm)", min_value=0.0, required=True)
    mean_radius = compute_mean_radius(diameter, diameter_type, section_side_base)

    free_length_l0 = prompt_float("Enter free length L0 (mm)", min_value=0.0)
    load_length_l1 = prompt_float("Enter L1 (mm)", min_value=0.0)
    load_length_l2 = prompt_float("Enter L2 (mm)", min_value=0.0)
    num_coils = prompt_float("Enter number of coils (nt)", min_value=0.0)

    terminal_type = prompt_terminal_type()
    is_open = terminal_type in ("1", "2")
    is_closed = terminal_type in ("3", "4")
    is_ground = terminal_type in ("2", "4")

    if is_open:
        end_coils_per_side = 0.0
    else:
        end_coils_per_side = prompt_float("Enter end coils per side", default=1.0, min_value=0.0)

    grind_percent = 0.0
    if is_ground:
        grind_percent = prompt_float("Enter grinding percentage per end (%)", default=25.0, min_value=0.0)

    pitch_input = prompt_float("Enter pitch (mm)", min_value=0.0)

    if pitch_input is None:
        if free_length_l0 is None or num_coils is None:
            raise ValueError(
                "Pitch can be left empty only when both free length L0 and number of coils (nt) are entered."
            )
        effective_end_turns, active_turns = compute_turn_split(num_coils, end_coils_per_side, is_closed)
        closed_end_thickness = (2.0 * effective_end_turns * section_side_high) if is_closed else 0.0

        if is_closed:
            pitch = (free_length_l0 - closed_end_thickness) / active_turns
            print(f"Calculated active pitch p = (L0 - closed_end_thickness) / n_active = {pitch:.4f} mm")
        else:
            pitch = free_length_l0 / num_coils
            print(f"Calculated pitch p = L0 / nt = {pitch:.4f} mm")

        if pitch <= 0:
            raise ValueError("Calculated pitch is <= 0. Check L0, coils, and terminal settings.")
    else:
        pitch = pitch_input

    if num_coils is None:
        if free_length_l0 is None:
            raise ValueError("Provide number of coils (nt) or free length L0.")
        effective_end_turns, _ = compute_turn_split(
            max(free_length_l0 / pitch, 1.0), end_coils_per_side, is_closed
        )
        closed_end_thickness = (2.0 * effective_end_turns * section_side_high) if is_closed else 0.0
        num_coils = max((free_length_l0 - closed_end_thickness) / pitch, 1.0)

    grind_amount = (grind_percent / 100.0) * section_side_high if is_ground else 0.0

    spring = create_variable_pitch_spring(
        mean_radius=mean_radius,
        section_side_base=section_side_base,
        section_side_high=section_side_high,
        total_turns=num_coils,
        active_pitch=pitch,
        end_coils_per_side=end_coils_per_side,
        is_closed=is_closed,
        is_ground=is_ground,
        grind_amount=grind_amount,
        target_l0=free_length_l0,
    )

    final_bbox = _to_shape(spring).BoundingBox()
    actual_length = final_bbox.ymax - final_bbox.ymin
    print(f"Final Y length: {actual_length:.4f} mm (y from {final_bbox.ymin:.4f} to {final_bbox.ymax:.4f})")

    if load_length_l1 is not None or load_length_l2 is not None:
        print(f"Reference lengths -> L1: {load_length_l1} mm, L2: {load_length_l2} mm")

    destination_folder = r"C:\Users\matte\OneDrive\Desktop\springs_generator\compression_spings\special_section_generator"
    print(f"Destination folder: {destination_folder}")
    os.makedirs(destination_folder, exist_ok=True)
    file_path = build_step_path(destination_folder, section_side_base, section_side_high)

    cq.exporters.export(spring, file_path)
    print(f"STEP file successfully saved to: {file_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\n[ERROR] {type(exc).__name__}: {exc}")
        raise