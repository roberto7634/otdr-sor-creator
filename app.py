import math
import struct
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk


SPEED_OF_LIGHT = 299_792_458
SAMPLE_SPACING_NS = 10.0
SCALE_FACTOR = 1000


def c_string(value):
    return value.encode("ascii", errors="replace") + b"\0"


def fixed_string(value, length):
    return value.encode("ascii", errors="replace")[:length].ljust(length, b"\0")


def make_block(name, payload):
    return c_string(name) + payload


def parse_events(text, length_m):
    events = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        columns = [part.strip() for part in line.split(",", 3)]
        if len(columns) < 2:
            raise ValueError(f"Baris event {line_number}: format harus posisi_m,loss_dB[,reflectance_dB,komentar].")
        try:
            position = float(columns[0])
            loss = float(columns[1])
            reflectance = float(columns[2]) if len(columns) > 2 and columns[2] else None
        except ValueError as exc:
            raise ValueError(f"Baris event {line_number}: posisi/loss/reflectance harus berupa angka.") from exc
        comment = columns[3] if len(columns) > 3 else ""
        if not math.isfinite(position) or not 0 < position < length_m:
            raise ValueError(f"Baris event {line_number}: posisi harus di antara 0 dan {length_m:g} m.")
        if not math.isfinite(loss) or not 0 <= loss <= 30:
            raise ValueError(f"Baris event {line_number}: loss harus antara 0 dan 30 dB.")
        if reflectance is not None and (not math.isfinite(reflectance) or not -80 <= reflectance <= 0):
            raise ValueError(f"Baris event {line_number}: reflectance harus antara -80 dan 0 dB.")
        events.append((position, loss, reflectance, comment))

    events.sort(key=lambda event: event[0])
    for previous, current in zip(events, events[1:]):
        if current[0] - previous[0] < 1:
            raise ValueError("Jarak antar-event harus minimal 1 meter.")
    return events


def make_sor(length_km, wavelength_nm, refractive_index, attenuation, events):
    length_m = length_km * 1000
    step_m = SPEED_OF_LIGHT / (2 * refractive_index) * SAMPLE_SPACING_NS * 1e-9
    point_count = math.ceil(length_m / step_m) + 1
    if point_count > 1_000_000:
        raise ValueError("Panjang trace menghasilkan terlalu banyak titik data.")

    cumulative_loss = 0.0
    event_indices = []
    for position, loss, reflectance, comment in events:
        event_indices.append(round(position / step_m))

    power = []
    event_cursor = 0
    for index in range(point_count):
        distance = min(index * step_m, length_m)
        while event_cursor < len(events) and distance >= events[event_cursor][0]:
            cumulative_loss += events[event_cursor][1]
            event_cursor += 1
        value = 60.0 - attenuation * distance / 1000.0 - cumulative_loss
        power.append(value)

    for event_index, event in zip(event_indices, events):
        reflectance = event[2]
        if reflectance is None:
            continue
        peak = min(18.0, max(1.0, 20.0 + reflectance / 2.0))
        for offset, factor in ((-1, 0.25), (0, 1.0), (1, 0.25)):
            sample = event_index + offset
            if 0 <= sample < len(power):
                power[sample] += peak * factor

    point_bytes = bytearray()
    for value in power:
        point_bytes += struct.pack("<H", max(0, min(65535, round(value * SCALE_FACTOR))))

    now = int(datetime.now().timestamp())
    blocks = []

    gen = (
        fixed_string("EN", 2)
        + c_string("SIMULATED")
        + c_string("1")
        +         struct.pack("<H", 652)
        + struct.pack("<h", round(wavelength_nm))
        + c_string("SIMULATED")
        + c_string("SIMULATED")
        + c_string("")
        + fixed_string("BC", 2)
        + struct.pack("<ii", 0, 0)
        + c_string("OTDR SOR Creator")
        + c_string("SIMULATED TRACE - NOT A REAL OTDR MEASUREMENT")
    )
    blocks.append(("GenParams", make_block("GenParams", gen)))

    supplier = (
        c_string("OTDR SOR Creator")
        + c_string("OTDR SOR Creator")
        + c_string("SIMULATED")
        + c_string("Virtual")
        + c_string("SIMULATED")
        + c_string("1.0")
    )
    blocks.append(("SupParams", make_block("SupParams", supplier)))

    fixed = (
        struct.pack("<I", now)
        + fixed_string("km", 2)
        + struct.pack("<H", round(wavelength_nm * 10))
        + struct.pack("<i", 0)
        + struct.pack("<i", 0)
        + struct.pack("<hH", 1, 100)
        + struct.pack("<i", round(SAMPLE_SPACING_NS * 100000))
        + struct.pack("<I", point_count)
        + struct.pack("<i", round(refractive_index * 100000))
        + struct.pack("<h", -790)
        + struct.pack("<I", 1)
        + struct.pack("<H", 1)
        + struct.pack(
            "<I",
            round((length_m * 2 * refractive_index / SPEED_OF_LIGHT) * 1e10),
        )
        + struct.pack("<i", 0)
    )
    blocks.append(("FxdParams", make_block("FxdParams", fixed)))

    data_points = (
        struct.pack("<ihiH", point_count, 1, point_count, SCALE_FACTOR)
        + bytes(point_bytes)
    )
    blocks.append(("DataPts", make_block("DataPts", data_points)))

    key_events = bytearray(struct.pack("<h", len(events) + 2))
    all_events = [(0.0, 0.0, None, "Start")] + events + [(length_m, 0.0, None, "End of fiber")]
    for number, (position, loss, reflectance, comment) in enumerate(all_events):
        propagation_time = round((position * 2 * refractive_index / SPEED_OF_LIGHT) * 1e10)
        is_end = number == len(all_events) - 1
        event_code = "2000" if is_end else ("0001" if reflectance is not None else "0002")
        reflectance_raw = -2147483648 if reflectance is None else round(reflectance * 1000)
        key_events += struct.pack(
            "<hIhhi",
            number + 1,
            propagation_time,
            round(attenuation * 1000),
            round(loss * 1000),
            reflectance_raw,
        )
        key_events += fixed_string(event_code, 6)
        key_events += fixed_string("2P", 2)
        key_events += struct.pack("<iiiii", 0, 0, 0, 0, 0)
        key_events += c_string(comment)
    blocks.append(("KeyEvents", make_block("KeyEvents", bytes(key_events))))
    blocks.append(("Cksum", make_block("Cksum", struct.pack("<H", 0))))

    map_entries = b"".join(
        c_string(name) + struct.pack("<Hi", 200, len(data))
        for name, data in blocks
    )
    map_size = len(c_string("Map")) + 2 + 4 + 2 + len(map_entries)
    map_block = (
        c_string("Map")
        + struct.pack("<HiH", 200, map_size, len(blocks) + 1)
        + map_entries
    )
    return map_block + b"".join(data for _, data in blocks)


class SorCreator(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("OTDR SOR Creator")
        self.geometry("760x760")
        self.minsize(680, 650)
        self._build_ui()

    def _build_ui(self):
        frame = ttk.Frame(self, padding=16)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="OTDR SOR Creator", font=("Segoe UI", 16, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 4)
        )
        ttk.Label(
            frame,
            text="Membuat trace simulasi .SOR untuk latihan/pengujian, bukan hasil ukur lapangan.",
            foreground="#9b2c2c",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 14))

        self.length = self._entry(frame, 2, "Panjang kabel (km)", "5")
        self.wavelength = self._entry(frame, 3, "Wavelength (nm)", "1550")
        self.index = self._entry(frame, 4, "Indeks bias (IOR)", "1.4682")
        self.attenuation = self._entry(frame, 5, "Redaman (dB/km)", "0.20")

        ttk.Label(
            frame,
            text="Event per baris: posisi_m,loss_dB[,reflectance_dB,komentar]\n"
            "Contoh: 1200,0.15,-45,Sambungan",
        ).grid(row=6, column=0, columnspan=2, sticky="w", pady=(12, 4))
        self.events = tk.Text(frame, height=7, wrap="none", font=("Consolas", 10))
        self.events.grid(row=7, column=0, columnspan=2, sticky="nsew")
        self.events.bind("<KeyRelease>", self._schedule_preview)
        for entry in (self.length, self.wavelength, self.index, self.attenuation):
            entry.bind("<KeyRelease>", self._schedule_preview)

        preview_label = ttk.Label(frame, text="Pratinjau trace")
        preview_label.grid(row=8, column=0, columnspan=2, sticky="w", pady=(10, 3))
        self.preview = tk.Canvas(
            frame,
            height=170,
            background="white",
            highlightthickness=1,
            highlightbackground="#b8b8b8",
        )
        self.preview.grid(row=9, column=0, columnspan=2, sticky="nsew")
        frame.rowconfigure(9, weight=1)

        controls = ttk.Frame(frame)
        controls.grid(row=10, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        ttk.Button(controls, text="Simpan file .SOR", command=self.save_file).pack(side="left")
        ttk.Label(
            controls,
            text="File akan ditandai sebagai SIMULATED di metadata.",
            foreground="#555",
        ).pack(side="left", padx=12)
        self.preview.bind("<Configure>", lambda _event: self.draw_preview())
        self.after(100, self.draw_preview)

    def _schedule_preview(self, _event=None):
        if getattr(self, "_preview_job", None) is not None:
            self.after_cancel(self._preview_job)
        self._preview_job = self.after(250, self.draw_preview)

    def draw_preview(self):
        self.preview.delete("all")
        width = max(300, self.preview.winfo_width())
        height = max(130, self.preview.winfo_height())
        left, right, top, bottom = 55, 12, 12, 30
        plot_width = width - left - right
        plot_height = height - top - bottom

        try:
            length_km = float(self.length.get())
            wavelength_nm = float(self.wavelength.get())
            refractive_index = float(self.index.get())
            attenuation = float(self.attenuation.get())
            if not (0.01 <= length_km <= 200):
                raise ValueError
            if not (500 <= wavelength_nm <= 2000):
                raise ValueError
            if not (1.0 <= refractive_index <= 2.0):
                raise ValueError
            if not (0 <= attenuation <= 5):
                raise ValueError
            events = parse_events(
                self.events.get("1.0", "end"),
                length_km * 1000,
            )
        except (ValueError, tk.TclError):
            self.preview.create_text(
                width // 2,
                height // 2,
                text="Masukkan parameter yang valid untuk melihat grafik",
                fill="#777",
            )
            return

        step_m = SPEED_OF_LIGHT / (2 * refractive_index) * SAMPLE_SPACING_NS * 1e-9
        length_m = length_km * 1000
        point_count = min(math.ceil(length_m / step_m) + 1, 2500)
        distances = [length_m * index / (point_count - 1) for index in range(point_count)]
        cumulative_loss = 0.0
        event_cursor = 0
        events.sort(key=lambda event: event[0])
        powers = []
        for distance in distances:
            while event_cursor < len(events) and distance >= events[event_cursor][0]:
                cumulative_loss += events[event_cursor][1]
                event_cursor += 1
            power = 60.0 - attenuation * distance / 1000.0 - cumulative_loss
            powers.append(power)

        for event_index, (position, _loss, reflectance, _comment) in enumerate(events):
            if reflectance is None:
                continue
            peak = min(18.0, max(1.0, 20.0 + reflectance / 2.0))
            for index in range(point_count):
                if abs(distances[index] - position) < step_m * 2:
                    distance_from_event = (distances[index] - position) / step_m
                    factor = max(0.0, 1.0 - abs(distance_from_event))
                    powers[index] += peak * factor

        min_power = min(powers)
        max_power = max(powers)
        padding = max(1.0, (max_power - min_power) * 0.1)
        y_min = min_power - padding
        y_max = max_power + padding
        if y_max == y_min:
            y_max = y_min + 1

        for division in range(5):
            y = top + plot_height * division / 4
            value = y_max - (y_max - y_min) * division / 4
            self.preview.create_line(left, y, width - right, y, fill="#d9d9d9")
            self.preview.create_text(left - 8, y, text=f"{value:.1f}", anchor="e", fill="#555")

        for division in range(6):
            x = left + plot_width * division / 5
            km_value = length_km * division / 5
            self.preview.create_line(x, top, x, height - bottom, fill="#eeeeee")
            self.preview.create_text(x, height - bottom + 12, text=f"{km_value:.2f}", fill="#555")

        coordinates = []
        for distance, power in zip(distances, powers):
            x = left + plot_width * distance / length_m
            y = top + plot_height * (y_max - power) / (y_max - y_min)
            coordinates.append((x, y))
        if len(coordinates) > 1:
            self.preview.create_line(coordinates, fill="#1f77b4", width=2, smooth=True)

        for position, _loss, reflectance, comment in events:
            x = left + plot_width * position / length_m
            self.preview.create_line(x, top, x, height - bottom, fill="#d62728", dash=(3, 2))
            label = comment if comment else ("Reflective" if reflectance is not None else "Loss")
            if label:
                self.preview.create_text(
                    x + 3,
                    top + 6,
                    text=label[:18],
                    anchor="nw",
                    fill="#b22222",
                )

        self.preview.create_text(width // 2, height - 8, text="Jarak (km)", fill="#333")

    @staticmethod
    def _entry(parent, row, label, default):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=3, padx=(0, 12))
        entry = ttk.Entry(parent)
        entry.insert(0, default)
        entry.grid(row=row, column=1, sticky="ew", pady=3)
        return entry

    def save_file(self):
        try:
            length_km = float(self.length.get())
            wavelength_nm = float(self.wavelength.get())
            refractive_index = float(self.index.get())
            attenuation = float(self.attenuation.get())
            if not math.isfinite(length_km) or not 0.01 <= length_km <= 200:
                raise ValueError("Panjang kabel harus antara 0,01 dan 200 km.")
            if not math.isfinite(wavelength_nm) or not 500 <= wavelength_nm <= 2000:
                raise ValueError("Wavelength harus antara 500 dan 2000 nm.")
            if not math.isfinite(refractive_index) or not 1.0 <= refractive_index <= 2.0:
                raise ValueError("Indeks bias harus antara 1,0 dan 2,0.")
            if not math.isfinite(attenuation) or not 0 <= attenuation <= 5:
                raise ValueError("Redaman harus antara 0 dan 5 dB/km.")

            events = parse_events(self.events.get("1.0", "end"), length_km * 1000)
            content = make_sor(length_km, wavelength_nm, refractive_index, attenuation, events)
        except ValueError as exc:
            messagebox.showerror("Input tidak valid", str(exc))
            return

        path = filedialog.asksaveasfilename(
            title="Simpan trace simulasi OTDR",
            defaultextension=".sor",
            filetypes=[("OTDR SOR", "*.sor"), ("Semua file", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "wb") as file:
                file.write(content)
        except OSError as exc:
            messagebox.showerror("Gagal menyimpan file", str(exc))
            return
        messagebox.showinfo("Berhasil", f"Trace simulasi tersimpan:\n{path}")


if __name__ == "__main__":
    SorCreator().mainloop()
