// Bildeditor: Ausschnitt, Drehung und Grußtext auf einer Fläche in Druckgröße.
export const SIZES = { portrait: [640, 1024], landscape: [1024, 640] };
export const FONTS = [
  { id: "caveat", label: "Handschrift", css: '700 1px "Caveat"', family: '"Caveat"', weight: 700, scale: 1.2 },
  { id: "pacifico", label: "Schwungvoll", css: '400 1px "Pacifico"', family: '"Pacifico"', weight: 400, scale: 0.95 },
  { id: "playfair", label: "Festlich", css: '700 1px "Playfair Display"', family: '"Playfair Display"', weight: 700, scale: 1 },
  { id: "bricolage", label: "Kräftig", css: '800 1px "Bricolage Grotesque"', family: '"Bricolage Grotesque"', weight: 800, scale: 1 },
];
export const COLORS = [["Weiß", "#ffffff"], ["Nachtblau", "#16264c"], ["Rot", "#d8343c"], ["Gelb", "#ffd23f"], ["Grün", "#1f7a4d"]];
const MAX_SIDE = 2200; // reicht für 2-fachen Zoom in Druckauflösung

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

function makeCanvas(w, h) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  return c;
}

/** Lädt ein Foto und verkleinert es auf dem Handy. Standort und andere Metadaten fallen dabei weg. */
export async function loadPhoto(file) {
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const k = Math.min(1, MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
    const c = makeCanvas(Math.max(1, Math.round(img.naturalWidth * k)), Math.max(1, Math.round(img.naturalHeight * k)));
    const ctx = c.getContext("2d");
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, c.width, c.height);
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(img, 0, 0, c.width, c.height);
    return c;
  } finally {
    URL.revokeObjectURL(url);
  }
}

export class Editor {
  constructor(photo, onChange) {
    this.photo = photo;
    this.onChange = onChange || (() => {});
    this.rotate = 0;
    this.orientation = photo.width > photo.height ? "landscape" : "portrait";
    this.zoom = 1; // 1 = Foto füllt die Fläche gerade aus
    this.cx = 0.5; this.cy = 0.5; // Punkt im gedrehten Foto, der in der Mitte liegt
    this.text = { value: "", font: "caveat", color: "#ffffff", size: 110, x: 0.5, y: 0.85 };
    this.canvas = makeCanvas(...this.size);
    this.canvas.className = "print";
    this.canvas.tabIndex = 0;
    this.canvas.setAttribute("role", "img");
    this.canvas.setAttribute("aria-label", "Vorschau des Ausdrucks. Mit den Pfeiltasten verschieben, mit Plus und Minus zoomen.");
    this.pointers = new Map();
    this.#listen();
    this.draw();
  }

  get size() { return SIZES[this.orientation]; }
  get rotated() { return this.rotate % 2 ? [this.photo.height, this.photo.width] : [this.photo.width, this.photo.height]; }
  get scale() {
    const [W, H] = this.size, [w, h] = this.rotated;
    return Math.max(W / w, H / h) * this.zoom;
  }

  fix() {
    this.zoom = clamp(this.zoom, 1, 4);
    const [W, H] = this.size, [w, h] = this.rotated, s = this.scale;
    const mx = Math.min(0.5, W / s / w / 2), my = Math.min(0.5, H / s / h / 2);
    this.cx = clamp(this.cx, mx, 1 - mx);
    this.cy = clamp(this.cy, my, 1 - my);
  }

  setOrientation(o) { this.orientation = o; this.zoom = 1; this.cx = this.cy = 0.5; this.draw(); }
  turn() {
    this.rotate = (this.rotate + 1) % 4;
    [this.cx, this.cy] = [1 - this.cy, this.cx];
    this.draw();
  }
  setZoom(z) { this.zoom = z; this.draw(); }

  draw() {
    this.fix();
    const [W, H] = this.size;
    if (this.canvas.width !== W) { this.canvas.width = W; this.canvas.height = H; }
    const ctx = this.canvas.getContext("2d"), s = this.scale, [w, h] = this.rotated;
    ctx.save();
    ctx.imageSmoothingQuality = "high";
    ctx.translate(W / 2 + (0.5 - this.cx) * w * s, H / 2 + (0.5 - this.cy) * h * s);
    ctx.rotate(this.rotate * Math.PI / 2);
    ctx.drawImage(this.photo, -this.photo.width * s / 2, -this.photo.height * s / 2, this.photo.width * s, this.photo.height * s);
    ctx.restore();
    this.drawText(ctx);
    this.onChange(this);
  }

  /** Zeichnet den Grußtext und merkt sich seine Fläche, damit man ihn anfassen kann. */
  drawText(ctx) {
    const t = this.text, [W, H] = this.size;
    this.textBox = null;
    if (!t.value.trim()) return;
    const font = FONTS.find((f) => f.id === t.font), px = t.size * font.scale;
    ctx.save();
    ctx.font = `${font.weight} ${px}px ${font.family}, "Bricolage Grotesque", sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const lines = [], max = W * 0.92;
    for (const para of t.value.split("\n")) {
      let line = "";
      for (const word of para.split(" ")) {
        const next = line ? line + " " + word : word;
        if (line && ctx.measureText(next).width > max) { lines.push(line); line = word; } else line = next;
      }
      lines.push(line);
    }
    const wide = Math.max(...lines.map((l) => ctx.measureText(l).width));
    const shrink = Math.min(1, max / wide, (H * 0.94) / (lines.length * px * 1.12));
    const lh = px * 1.12 * shrink, bw = wide * shrink, bh = lines.length * lh;
    const x = clamp(t.x * W, bw / 2 + 12, W - bw / 2 - 12), y = clamp(t.y * H, bh / 2 + 12, H - bh / 2 - 12);
    t.x = x / W; t.y = y / H;
    ctx.translate(x, y);
    ctx.scale(shrink, shrink);
    ctx.fillStyle = t.color;
    // Ein weicher Rand hält den Text auch auf unruhigen Fotos lesbar.
    ctx.shadowColor = t.color === "#ffffff" || t.color === "#ffd23f" ? "rgba(10,16,34,.75)" : "rgba(255,255,255,.9)";
    ctx.shadowBlur = px * 0.16;
    for (let pass = 0; pass < 2; pass++) {
      lines.forEach((l, i) => ctx.fillText(l, 0, (i - (lines.length - 1) / 2) * lh / shrink));
    }
    ctx.restore();
    this.textBox = { l: x - bw / 2 - 20, r: x + bw / 2 + 20, t: y - bh / 2 - 20, b: y + bh / 2 + 20 };
  }

  #listen() {
    const c = this.canvas;
    const pos = (e) => {
      const r = c.getBoundingClientRect();
      return { x: (e.clientX - r.left) / r.width * this.size[0], y: (e.clientY - r.top) / r.height * this.size[1] };
    };
    const pan = (dx, dy) => {
      const [w, h] = this.rotated, s = this.scale;
      this.cx -= dx / s / w; this.cy -= dy / s / h;
    };
    c.addEventListener("pointerdown", (e) => {
      c.setPointerCapture(e.pointerId);
      const p = pos(e);
      if (!this.pointers.size) {
        const b = this.textBox;
        this.mode = b && p.x > b.l && p.x < b.r && p.y > b.t && p.y < b.b ? "text" : "photo";
      }
      this.pointers.set(e.pointerId, p);
    });
    c.addEventListener("pointermove", (e) => {
      const old = this.pointers.get(e.pointerId);
      if (!old) return;
      const p = pos(e), others = [...this.pointers].filter(([id]) => id !== e.pointerId).map(([, q]) => q);
      const n = others.length + 1, dx = (p.x - old.x) / n, dy = (p.y - old.y) / n;
      const o = others[0];
      const ratio = o ? Math.hypot(p.x - o.x, p.y - o.y) / Math.max(1, Math.hypot(old.x - o.x, old.y - o.y)) : 1;
      if (this.mode === "text") {
        this.text.x += dx / this.size[0]; this.text.y += dy / this.size[1];
        this.text.size = clamp(this.text.size * ratio, 40, 260);
      } else {
        this.zoom = clamp(this.zoom * ratio, 1, 4);
        pan(dx, dy);
      }
      this.pointers.set(e.pointerId, p);
      this.draw();
    });
    for (const ev of ["pointerup", "pointercancel"]) c.addEventListener(ev, (e) => this.pointers.delete(e.pointerId));
    c.addEventListener("wheel", (e) => { e.preventDefault(); this.setZoom(this.zoom * Math.exp(-e.deltaY * 0.0015)); }, { passive: false });
    c.addEventListener("keydown", (e) => {
      const step = { ArrowLeft: [20, 0], ArrowRight: [-20, 0], ArrowUp: [0, 20], ArrowDown: [0, -20] }[e.key];
      if (step) pan(...step);
      else if (e.key === "+") this.zoom *= 1.1;
      else if (e.key === "-") this.zoom /= 1.1;
      else return;
      e.preventDefault();
      this.draw();
    });
  }

  /** Alles, was der Server zum Drucken braucht. Der Text geht als durchsichtige Ebene mit,
   *  damit er samt Emojis genau so gedruckt wird wie in der Vorschau. */
  export() {
    const b64 = (url) => url.slice(url.indexOf(",") + 1);
    const [W, H] = this.size, [w, h] = this.rotated, s = this.scale;
    const hw = W / s / w / 2, hh = H / s / h / 2, unit = (v) => clamp(v, 0, 1);
    let overlay = null;
    if (this.text.value.trim()) {
      const c = makeCanvas(W, H);
      this.drawText(c.getContext("2d"));
      overlay = b64(c.toDataURL("image/png"));
    }
    return {
      photo: b64(this.photo.toDataURL("image/jpeg", 0.92)), overlay, orientation: this.orientation, rotate: this.rotate,
      crop: { left: unit(this.cx - hw), top: unit(this.cy - hh), right: unit(this.cx + hw), bottom: unit(this.cy + hh) },
    };
  }
}
