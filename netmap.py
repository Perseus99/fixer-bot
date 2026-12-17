"""NET Architecture map: data, Core generator (CPR Core pp.209-211) and PNG renderer.
Pure logic + Pillow drawing, no Discord."""
import io
import json
import os
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

NETS_FILE = os.environ.get("NETS_FILE", "nets.json")
FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")

DIFFICULTIES = ["Basic", "Standard", "Uncommon", "Advanced"]
DIFF_DV = {"Basic": 6, "Standard": 8, "Uncommon": 10, "Advanced": 12}  # Core p.210

# Black ICE + Demon REZ (Core pp.205-206, 212)
ICE_REZ = {"asp": 15, "giant": 25, "hellhound": 20, "kraken": 30, "liche": 25, "raven": 15,
           "sabertooth": 25, "scorpion": 15, "skunk": 10, "wisp": 15, "dragon": 30, "killer": 20}
DEMON_REZ = {"imp": 15, "efreet": 25, "balron": 30}

# Core p.210: first two floors (1d6)
LOBBY = {1: "File DV6", 2: "Password DV6", 3: "Password DV8", 4: "Skunk", 5: "Wisp", 6: "Killer"}
# Core p.211: all other floors (3d6), columns Basic / Standard / Uncommon / Advanced
BODY = {
    3: ["Hellhound", "Hellhound x2", "Kraken", "Hellhound x3"],
    4: ["Sabertooth", "Hellhound, Killer", "Hellhound, Scorpion", "Asp x2"],
    5: ["Raven x2", "Skunk x2", "Hellhound, Killer", "Hellhound, Liche"],
    6: ["Hellhound", "Sabertooth", "Raven x2", "Wisp x3"],
    7: ["Wisp", "Scorpion", "Sabertooth", "Hellhound, Sabertooth"],
    8: ["Raven", "Hellhound", "Hellhound", "Kraken"],
    9: ["Password DV6", "Password DV8", "Password DV10", "Password DV12"],
    10: ["File DV6", "File DV8", "File DV10", "File DV12"],
    11: ["Control Node DV6", "Control Node DV8", "Control Node DV10", "Control Node DV12"],
    12: ["Password DV6", "Password DV8", "Password DV10", "Password DV12"],
    13: ["Skunk", "Asp", "Killer", "Giant"],
    14: ["Asp", "Killer", "Liche", "Dragon"],
    15: ["Scorpion", "Liche", "Dragon", "Killer, Scorpion"],
    16: ["Killer, Skunk", "Asp", "Asp, Raven", "Kraken"],
    17: ["Wisp x3", "Raven x3", "Dragon, Wisp", "Raven, Wisp, Hellhound"],
    18: ["Liche", "Liche, Raven", "Giant", "Dragon x2"],
}
KINDS = ["file", "password", "node", "ice", "demon", "empty", "unset"]
KIND_LABEL = {"file": "FILE", "password": "PASSWORD", "node": "CONTROL NODE", "ice": "BLACK ICE",
              "demon": "DEMON", "empty": "EMPTY", "unset": "UNSET"}
STATES = ["hidden", "pf", "explored"]  # pf = revealed by Pathfinder (type only)


def d(n: int) -> int:
    return random.randint(1, n)


# ---------- storage ----------
def load_all() -> dict:
    try:
        with open(NETS_FILE) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_all(data: dict):
    tmp = NETS_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, NETS_FILE)


# ---------- floors ----------
def parse_ice(text: str, rez: int | None = None) -> list:
    """'Hellhound x2, Killer' -> [{name, rez, max}, ...]."""
    out = []
    for part in [p.strip() for p in text.split(",") if p.strip()]:
        n = 1
        low = part.lower()
        if " x" in low and low.rsplit(" x", 1)[1].isdigit():
            part, n = part[:low.rindex(" x")], int(low.rsplit(" x", 1)[1])
        mx = rez if rez is not None else ICE_REZ.get(part.strip().lower(), DEMON_REZ.get(part.strip().lower(), 0))
        out += [{"name": part.strip().title(), "rez": mx, "max": mx} for _ in range(min(n, 4))]
    return out


def floor_from_entry(entry: str) -> dict:
    """A table entry like 'Password DV8' or 'Hellhound x2' -> floor dict."""
    low = entry.lower()
    for key, kind in (("password", "password"), ("file", "file"), ("control node", "node")):
        if low.startswith(key):
            dv = int(low.rsplit("dv", 1)[1]) if "dv" in low else None
            return {"kind": kind, "name": "", "dv": dv, "ice": []}
    return {"kind": "ice", "name": "", "dv": None, "ice": parse_ice(entry)}


def new_floor(fid: str, kind: str = "unset") -> dict:
    return {"id": fid, "kind": kind, "name": "", "dv": None, "ice": [], "status": "", "state": "hidden"}


def fid_key(fid: str):
    num = int("".join(c for c in fid if c.isdigit()) or 0)
    letter = "".join(c for c in fid if c.isalpha())
    return (letter, num)


def norm_fid(text: str) -> str:
    t = str(text).strip().lower().lstrip("f")
    num = "".join(c for c in t if c.isdigit())
    letter = "".join(c for c in t if c.isalpha())
    return f"{int(num)}{letter}" if num else t


def new_net(name: str, difficulty: str, runner: str, runner_uid=None) -> dict:
    return {"name": name, "difficulty": difficulty, "runner": runner, "runner_uid": runner_uid,
            "main": 0, "branches": [], "floors": {}, "pos": None, "msg_id": None}


def add_main(net: dict, count: int):
    for k in range(net["main"] + 1, net["main"] + count + 1):
        net["floors"][str(k)] = new_floor(str(k))
    net["main"] += count


def add_branch(net: dict, frm: int, count: int, to: int | None = None) -> str:
    """to = main floor the branch's last floor links back into, same depth (house rule); None = dead end."""
    letter = "bcdefghijklmnopqrstuvwxyz"[len(net["branches"])]
    net["branches"].append({"letter": letter, "from": frm, "count": count, "to": to})
    for k in range(frm + 1, frm + count + 1):
        net["floors"][f"{k}{letter}"] = new_floor(f"{k}{letter}")
    return letter


def branch_of(net: dict, fid: str):
    letter = "".join(c for c in fid if c.isalpha())
    return next((b for b in net["branches"] if b["letter"] == letter), None) if letter else None


def path_to(net: dict, fid: str) -> list:
    """Floors from the top down to fid (through the main shaft for a branch floor)."""
    num, b = fid_key(fid)[1], branch_of(net, fid)
    if b:
        return [str(k) for k in range(1, b["from"] + 1)] + [f"{k}{b['letter']}" for k in range(b["from"] + 1, num + 1)]
    return [str(k) for k in range(1, num + 1)]


SIZES = ["Tiny", "Small", "Medium", "Large"]


def _branch_count(size: str, main: int) -> int:
    """House rules. Large minimum depends on depth: few floors = more branches."""
    if size == "Tiny":
        return 0
    if size == "Small":
        return random.randint(0, 1)
    if size == "Medium":
        return random.randint(1, 2)
    lo = 2 if main <= 10 else 1 if main <= 14 else 0  # Large is 7+ floors
    return random.randint(lo, 3)


def generate(net: dict, size: str | None = None, goal: str | None = None, goal_name: str = ""):
    """size None = Core pp.209-210: 3d6 floors; d10 7+ = a branch (repeat); floors split between
    shaft and branches. With size (house rules): floors = main shaft depth, branches added on top
    (split after floor 2), ~half link back sideways into the main floor at the same depth.
    Contents: Lobby table for main floors 1-2, Body table (by difficulty) for the rest;
    re-roll repeated Program/Password entries. goal = 'node'/'file' forces the main bottom floor.
    Sized maps only (house rules): Uncommon/Advanced floors 1-2 use the Body table;
    Basic/Standard Lobby Password/File DVs = the difficulty DV."""
    if size is None:
        total = d(6) + d(6) + d(6)
        nb = 0
        while d(10) >= 7 and nb < 3:
            nb += 1
        lengths = []
        rest = total
        for _ in range(nb):
            if rest < 6:
                break
            ln = random.randint(1, max(1, min(4, (rest - 4) // 2)))
            lengths.append(ln)
            rest -= ln
        main = rest
        add_main(net, main)
        for ln in lengths:
            frm = random.randint(2, max(2, main - ln - 1))
            add_branch(net, frm, ln)
    else:
        main = {"Tiny": 2, "Small": random.randint(3, 4), "Medium": random.randint(5, 8),
                "Large": None}[size]
        while size == "Large" and (main is None or main < 7):  # Large: 3d6, re-rolled under 7 (house rule)
            main = d(6) + d(6) + d(6)
        add_main(net, main)
        nb = _branch_count(size, main)
        for _ in range(nb):
            if main >= 3 and random.random() < 0.5:  # loops back into the main floor at its end's depth
                frm = random.randint(2, main - 1)
                ln = random.randint(1, min(3, main - frm))
                to = frm + ln
            else:
                frm = random.randint(2, main)
                ln = random.randint(1, max(1, min(3, main - frm)))
                to = None
            add_branch(net, frm, ln, to)
        total = main
        if size == "Tiny" and not goal:
            goal = "node"
    col = DIFFICULTIES.index(net["difficulty"])
    used = set()

    house = size is not None
    if house and col >= 2:  # house rule 1: Uncommon/Advanced lobbies roll on the Body table
        lobby_ok = False
    else:
        lobby_ok = True

    def roll(lobby: bool) -> str:
        lobby = lobby and lobby_ok
        for _ in range(30):
            e = LOBBY[d(6)] if lobby else BODY[d(6) + d(6) + d(6)][col]
            if lobby and house and " DV" in e:  # house rule 2: Lobby Password/File DV = difficulty DV
                e = e.split(" DV")[0] + f" DV{DIFF_DV[net['difficulty']]}"
            repeatable = e.startswith(("File", "Control Node"))
            if repeatable or e not in used:
                used.add(e)
                return e
        return e

    for fid in sorted(net["floors"], key=lambda f: (fid_key(f)[1], fid_key(f)[0])):
        fl = net["floors"][fid]
        lobby = not branch_of(net, fid) and int(fid) <= 2
        if goal and fid == str(main):
            fl.update({"kind": goal, "name": goal_name, "dv": DIFF_DV[net["difficulty"]], "ice": []})
            continue
        fl.update(floor_from_entry(roll(lobby)))
    return total, nb


# ---------- rendering ----------
TYPE_COL = {"file": (255, 200, 40), "password": (255, 240, 80), "node": (0, 230, 255), "ice": (255, 30, 70),
            "demon": (230, 60, 255), "empty": (140, 140, 170), "unset": (110, 110, 140)}
CYAN, RED, YEL, PINK = (0, 230, 255), (255, 30, 70), (255, 240, 80), (200, 60, 255)
BRANCH_COLS = [(255, 60, 200), (255, 150, 30), (120, 255, 90), (110, 120, 255)]  # one per branch (lines + loop arrows)


def branch_col(net: dict, b: dict):
    return BRANCH_COLS[net["branches"].index(b) % len(BRANCH_COLS)]
ROWH, CW, CH, MX, BW, TOP = 116, 400, 70, 110, 290, 290
BGAP = 90  # space between branch columns


def _font(name, size):
    try:
        return ImageFont.truetype(os.path.join(FONT_DIR, name), size)
    except OSError:
        return ImageFont.load_default()


def ORB(s): return _font("Orbitron.ttf", s)
def RAJ(s): return _font("Rajdhani-Bold.ttf", s)
def MONO(s): return _font("ShareTechMono-Regular.ttf", s)


def _ice_title(fl: dict) -> str:
    names = [i["name"].upper() for i in fl["ice"]]
    if not names:
        return (fl["name"] or "BLACK ICE").upper()
    order = list(dict.fromkeys(names))
    return " + ".join(n + (f" ×{names.count(n)}" if names.count(n) > 1 else "") for n in order)


def render(net: dict, gm: bool = False) -> io.BytesIO:
    rnd = random.Random(net["name"])  # stable static noise
    fl_all = net["floors"]

    def vis(fid):
        return "explored" if gm else fl_all[fid]["state"]

    # which floors to draw: public shows revealed floors + up to 2 hidden ones below them
    main_ids = [str(k) for k in range(1, net["main"] + 1)]
    if gm:
        show_main = main_ids
    else:
        last = max([k for k, f in enumerate(main_ids) if fl_all[f]["state"] != "hidden"], default=-1)
        show_main = main_ids[:min(len(main_ids), last + 3)]
    bottom_known = gm or (main_ids and fl_all[main_ids[-1]]["state"] != "hidden")
    branches = []
    for b in net["branches"]:
        ids = [f"{k}{b['letter']}" for k in range(b["from"] + 1, b["from"] + b["count"] + 1)]
        if gm:
            branches.append((b, ids))
            continue
        last = max([k for k, f in enumerate(ids) if fl_all[f]["state"] != "hidden"], default=-1)
        if last >= 0:  # unexplored branches stay invisible (junction too)
            branches.append((b, ids[:min(len(ids), last + 2)]))
    rows = max([len(show_main)] + [b["from"] + len(ids) for b, ids in branches] + [1])
    branches.sort(key=lambda t: t[0]["from"])
    W = MX + CW + 250 + len(branches) * (BW + BGAP) + 60
    W = max(W, 1000)
    H = TOP + ROWH * rows + 150
    base = Image.new("RGB", (W, H), (8, 8, 16))
    dr = ImageDraw.Draw(base)
    for x in range(0, W, 40):
        dr.line([(x, 0), (x, H)], fill=(16, 16, 32))
    for y in range(0, H, 40):
        dr.line([(0, y), (W, y)], fill=(16, 16, 32))
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    gl = ImageDraw.Draw(glow)

    def rowy(i):
        return TOP + ROWH * i

    def link(p, q, col, dashed=False):
        if dashed:
            (x0, y0), (x1, y1) = p, q
            n = max(1, int(abs(y1 - y0) + abs(x1 - x0)) // 10)
            for k in range(0, n, 2):
                t0, t1 = k / n, min(1, (k + 1) / n)
                dr.line([(x0 + (x1 - x0) * t0, y0 + (y1 - y0) * t0), (x0 + (x1 - x0) * t1, y0 + (y1 - y0) * t1)],
                        fill=(60, 60, 90), width=3)
        else:
            dr.line([p, q], fill=col, width=5)
            gl.line([p, q], fill=col, width=12)

    def arrow(x, y, col, dirn="down", dim=False):
        """Arrowhead whose tip touches (x, y)."""
        c = (70, 70, 100) if dim else col
        pts = {"down": [(x - 9, y - 13), (x + 9, y - 13), (x, y)],
               "left": [(x + 13, y - 9), (x + 13, y + 9), (x, y)]}[dirn]
        dr.polygon(pts, fill=c)
        if not dim:
            gl.polygon(pts, fill=col)

    def bar(x, y, cur, mx, col, w=130):
        cells = 10
        full = round(cells * max(0, cur) / mx) if mx else 0
        cw = w / cells
        for k in range(cells):
            dr.rectangle([x + k * cw, y, x + k * cw + cw - 4, y + 10], fill=col if k < full else (60, 20, 30))

    def card(x, y, w, fid, label):
        fl = fl_all[fid]
        st = vis(fid)
        kind = fl["kind"]
        col = TYPE_COL[kind]
        hid_gm = gm and fl["state"] == "hidden"
        if st == "hidden":
            dr.rounded_rectangle([x, y, x + w, y + CH], 8, fill=(14, 14, 24), outline=(60, 60, 90), width=2)
            for _ in range(int(w * CH / 18)):
                px, py = rnd.randint(x + 6, x + w - 16), rnd.randint(y + 6, y + CH - 8)
                v = rnd.randint(25, 70)
                dr.rectangle([px, py, px + rnd.randint(2, 10), py + 1], fill=(v, v, v + 20))
            dr.text((x + w / 2, y + CH / 2), "// NO SIGNAL //", font=MONO(18), fill=(110, 110, 150), anchor="mm")
        else:
            dim = st == "pf"
            c = tuple(int(v * 0.45) for v in col) if dim else col
            dr.rounded_rectangle([x, y, x + w, y + CH], 8, fill=(18, 14, 30), outline=c, width=2)
            dr.rectangle([x + 2, y + 2, x + 10, y + CH - 2], fill=c)
            cur = net["pos"] == fid
            gl.rounded_rectangle([x, y, x + w, y + CH], 8, outline=c, width=6 if cur else 3)
            if dim:
                title = KIND_LABEL[kind] if kind != "unset" else "UNKNOWN"
                sub = "DV ??" if kind in ("file", "password", "node") else ""
            else:
                if kind == "ice":
                    title = _ice_title(fl)
                elif kind == "demon":
                    title = "DEMON" + (f": {fl['name'].upper()}" if fl["name"] else "")
                elif kind == "node":
                    title = "CONTROL NODE"
                else:
                    title = KIND_LABEL[kind]
                sub = "   ".join(s for s in ((f"DV{fl['dv']}" if fl["dv"] else ""),
                                            ("" if kind in ("ice", "demon") else fl["name"])) if s)
            tf = RAJ(26)
            room = w - 40 - (150 if (kind in ("ice", "demon") or fl["status"] or dim) else 0)
            while dr.textlength(title, font=tf) > room and tf.size > 12:
                tf = RAJ(tf.size - 2)
            dr.text((x + 26, y + 10), title, font=tf, fill=c)
            if sub:
                dr.text((x + 26, y + 42), sub[:34], font=MONO(16), fill=(100, 100, 130) if dim else (150, 150, 180))
            right = x + w - 12
            if dim:
                dr.text((right - 2, y + CH / 2), "PATHFINDER", font=MONO(13), fill=(90, 90, 130), anchor="rm")
            elif kind in ("ice", "demon") and fl["ice"] and not fl["status"]:
                ices = fl["ice"][:3]
                bw = 120
                if len(ices) == 1:
                    i0 = ices[0]
                    dr.text((right - bw, y + 12), f"REZ {max(0, i0['rez'])}/{i0['max']}", font=MONO(15), fill=(255, 140, 160))
                    bar(right - bw, y + 36, i0["rez"], i0["max"], col, bw)
                else:
                    gap = (CH - 12) / len(ices)
                    for k, i0 in enumerate(ices):
                        yy = y + 8 + k * gap
                        dr.text((right - bw - 8, yy + 5), f"{max(0, i0['rez']):>2}", font=MONO(13), fill=(255, 140, 160), anchor="rm")
                        bar(right - bw, yy, i0["rez"], i0["max"], col, bw)
            elif fl["status"]:
                s = fl["status"].upper()[:16]
                tw = dr.textlength(s, font=RAJ(20)) + 20
                dr.rounded_rectangle([right - tw, y + CH / 2 - 14, right, y + CH / 2 + 14], 12,
                                     fill=tuple(int(v * 0.25) for v in c), outline=c, width=1)
                dr.text((right - tw / 2, y + CH / 2), s, font=RAJ(20), fill=c, anchor="mm")
            if cur:
                dr.polygon([(x + w + 16, y + CH / 2), (x + w + 32, y + CH / 2 - 10), (x + w + 32, y + CH / 2 + 10)], fill=YEL)
                dr.text((x + w + 40, y + CH / 2), net["runner"].upper()[:14], font=RAJ(24), fill=YEL, anchor="lm")
        if hid_gm:
            dr.text((x + w - 14, y + CH - 8), "HIDDEN FROM PLAYERS", font=MONO(11), fill=(160, 160, 200), anchor="rs")
        elif gm and fl["state"] == "pf":
            dr.text((x + w - 14, y + CH - 8), "PATHFINDER ONLY", font=MONO(11), fill=(160, 160, 200), anchor="rs")
        dr.text((x - 14, y + CH / 2), label, font=RAJ(26), fill=(200, 200, 230) if st != "hidden" else (80, 80, 110), anchor="rm")

    # header
    for dd in (dr, gl):
        dd.polygon([(40, 82), (70, 52), (70, 82)], fill=RED)
        dd.polygon([(76, 52), (106, 52), (76, 82)], fill=RED)
        dd.text((122, 44), "NET ARCHITECTURE", font=ORB(34), fill=RED)
    if gm:
        dr.text((W - 40, 60), "GM VIEW", font=ORB(24), fill=PINK, anchor="rm")
    dr.text((40, 92), net["name"].upper()[:40], font=RAJ(28), fill=CYAN)
    pos = net["pos"]
    depth = f"{fid_key(pos)[1]:02d}" if pos else "--"
    total = (f"{net['main']:02d}" if gm or bottom_known else "??")
    dr.text((40, 128), f"RUNNER: {net['runner'].upper()[:16]}   ·   DIFFICULTY: {net['difficulty'].upper()}"
                       f"   ·   DEPTH: {depth} / {total}", font=MONO(18), fill=(170, 170, 200))
    dr.line([(40, 165), (W - 40, 165)], fill=RED, width=2)
    ax, ay = MX + CW // 2, TOP - 62
    dr.rounded_rectangle([ax - 110, ay - 22, ax + 110, ay + 22], 22, fill=(10, 30, 40), outline=CYAN, width=2)
    gl.rounded_rectangle([ax - 110, ay - 22, ax + 110, ay + 22], 22, outline=CYAN, width=4)
    dr.polygon([(ax - 88, ay - 6), (ax - 72, ay - 6), (ax - 80, ay + 6)], fill=CYAN)
    dr.text((ax + 10, ay), "ACCESS POINT", font=RAJ(22), fill=CYAN, anchor="mm")

    # links: main shaft
    prev = (ax, ay + 22)
    for i, fid in enumerate(show_main):
        hid = vis(fid) == "hidden"
        link(prev, (ax, rowy(i) - 12), CYAN, dashed=hid)
        arrow(ax, rowy(i), CYAN, dim=hid)
        prev = (ax, rowy(i) + CH)
    # loop-backs first: a side arrow from the branch's last floor into the main floor at the same depth.
    # Each branch keeps its own color; several loops into one floor are stacked a few px apart.
    into = {}
    for bi, (b, ids) in enumerate(branches):
        to = b.get("to")
        if not (to and len(ids) == b["count"] and to <= len(show_main) and (gm or vis(ids[-1]) != "hidden")):
            continue
        k = into.get(to, 0)
        into[to] = k + 1
        col = branch_col(net, b)
        bx = MX + CW + 250 + bi * (BW + BGAP)
        y = rowy(to - 1) + CH - 14 + (0, 12, -10, 22)[k % 4]
        dash = vis(ids[-1]) == "hidden" or vis(str(to)) == "hidden"
        # break the line around other branch cards in this row (it passes behind them)
        busy = sorted(MX + CW + 250 + bj * (BW + BGAP) for bj, (b2, ids2) in enumerate(branches)
                      if bj < bi and b2["from"] < to <= b2["from"] + len(ids2))
        x0 = MX + CW + 13
        for bxj in busy:
            link((x0, y), (bxj - 14, y), col, dashed=dash)
            x0 = bxj + BW + 14
        link((x0, y), (bx, y), col, dashed=dash)
        arrow(MX + CW + 2, y, col, "left", dim=dash)
    # branches
    for bi, (b, ids) in enumerate(branches):
        bx = MX + CW + 250 + bi * (BW + BGAP)
        cx = bx + BW // 2
        frm = b["from"]
        bcol = branch_col(net, b)
        first_hidden = vis(ids[0]) == "hidden"
        gy = rowy(frm - 1) + CH + 12 + (bi % 3) * 5
        sx = MX + CW - 40 - bi * 16  # leaves the card's bottom edge, clear of the runner marker
        py = rowy(frm - 1) + CH
        link((sx, py), (sx, gy), bcol, dashed=first_hidden)
        # hop over other branches' vertical links crossing this gap (leave a break so they don't look joined)
        cross = sorted(MX + CW + 250 + bj * (BW + BGAP) + BW // 2 for bj, (b2, ids2) in enumerate(branches)
                       if bj < bi and b2["from"] + 1 <= frm and frm + 1 <= b2["from"] + len(ids2))
        x0 = sx
        for cxj in cross:
            link((x0, gy), (cxj - 14, gy), bcol, dashed=first_hidden)
            x0 = cxj + 14
        link((x0, gy), (cx, gy), bcol, dashed=first_hidden)
        for j, fid in enumerate(ids):
            y = rowy(frm + j)
            top = gy if j == 0 else rowy(frm + j - 1) + CH
            hid = vis(fid) == "hidden"
            link((cx, top), (cx, y - 12), bcol, dashed=hid)
            arrow(cx, y, bcol, dim=hid)
            card(bx, y, BW, fid, f"{fid_key(fid)[1]:02d}{b['letter']}")
        dr.ellipse([sx - 6, py - 6, sx + 6, py + 6], fill=bcol)
    for i, fid in enumerate(show_main):
        card(MX, rowy(i), CW, fid, f"{i + 1:02d}")
    # bottom marker
    y = rowy(len(show_main)) + 10
    txt, colb = ("BOTTOM", CYAN) if bottom_known and len(show_main) == net["main"] else ("BOTTOM: UNKNOWN", (90, 90, 130))
    tw = dr.textlength(txt, font=RAJ(22))
    tx = ax - (tw + 26) / 2
    dr.polygon([(tx, y - 6), (tx + 16, y - 6), (tx + 8, y + 6)], fill=colb)
    dr.text((tx + 26, y), txt, font=RAJ(22), fill=colb, anchor="lm")
    # legend
    ly, lx = H - 60, 40
    for k, n in (("file", "FILE"), ("password", "PASSWORD"), ("node", "CONTROL NODE"), ("ice", "BLACK ICE"), ("demon", "DEMON")):
        dr.rectangle([lx, ly, lx + 16, ly + 16], fill=TYPE_COL[k])
        dr.text((lx + 24, ly + 8), n, font=RAJ(18), fill=(180, 180, 200), anchor="lm")
        lx += dr.textlength(n, font=RAJ(18)) + 60
    dr.text((W - 40, ly + 8), "FIXER BOT // NET", font=MONO(14), fill=(90, 90, 120), anchor="rm")
    out = ImageChops.add(base, glow.filter(ImageFilter.GaussianBlur(8)))
    buf = io.BytesIO()
    out.save(buf, "PNG")
    buf.seek(0)
    return buf
