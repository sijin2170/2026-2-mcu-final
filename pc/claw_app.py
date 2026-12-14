"""미니 뽑기 머신 PC 프로그램 (Python + tkinter + pyserial)

실행:  pip install pyserial
       python claw_app.py

조작:  ← →  캐리지 이동 (누르고 있는 동안)
       Space 집기 / C 코인 / Esc 비상정지 / R 리셋
"""
import csv
import os
import queue
import threading
import time
import tkinter as tk
from collections import deque
from datetime import datetime
from tkinter import ttk

import serial
import serial.tools.list_ports

BAUD = 38400
POS_MIN, POS_MAX, POS_HOME = 50, 250, 50   # 펌웨어 config.h와 같은 값으로 맞출 것
RETRY_CMDS = {"COIN", "DROP", "RATE", "TIME", "TLIM", "STOP", "RESET"}  # ACK 없으면 재전송
RETRY_SEC = 0.4
MAX_TRIES = 3
LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plays_log.csv")

STATE_KO = {
    "IDLE": "코인을 넣어 주세요", "PLAY": "플레이 중", "DOWN": "내리는 중", "GRAB": "집는 중", "UP": "올리는 중",
    "RETURN": "배출구로 운반 중",
    "RELEASE": "놓는 중", "CHECK": "판정 중", "RESULT": "결과", "ERROR": "에러 - 정지됨",
}
ERR_KO = {"1": "알 수 없는 명령", "2": "인자 오류", "3": "형식/체크섬 오류",
          "4": "길이 초과", "5": "현재 상태에서 불가"}


# ---------------- 프로토콜 ----------------
def checksum(body: str) -> str:
    x = 0
    for b in body.encode("ascii"):
        x ^= b
    return f"{x:02X}"


def make_packet(body: str) -> bytes:
    return f"${body}*{checksum(body)}\n".encode("ascii")


def parse_packet(line: str):
    """'$본문*CS' → 본문, 형식/체크섬이 틀리면 None"""
    line = line.strip()
    if len(line) < 4 or line[0] != "$" or "*" not in line:
        return None
    body, _, cs = line[1:].rpartition("*")
    if len(cs) != 2 or cs.upper() != checksum(body):
        return None
    return body


# ---------------- 시리얼 연결 ----------------
class SerialLink:
    def __init__(self):
        self.ser = None
        self.rx = queue.Queue()
        self._stop = threading.Event()

    def open(self, port):
        self.ser = serial.Serial(port, BAUD, bytesize=8, parity="N", stopbits=1, timeout=0.1)
        self._stop.clear()
        threading.Thread(target=self._reader, daemon=True).start()

    def close(self):
        self._stop.set()
        if self.ser:
            self.ser.close()
            self.ser = None

    def send(self, body):
        if self.ser:
            self.ser.write(make_packet(body))

    def _reader(self):
        while not self._stop.is_set():
            try:
                raw = self.ser.readline()
            except (serial.SerialException, OSError, AttributeError):
                self.rx.put(("__DISCONNECTED__", ""))
                return
            if raw:
                self.rx.put(("line", raw.decode("ascii", errors="replace")))


# ---------------- GUI ----------------
class App:
    def __init__(self, root):
        self.root = root
        self.link = SerialLink()
        self.connected = False
        self.last_rx = 0.0
        self.pending = {}          # 명령 이름 → [본문, 보낸 시각, 시도 횟수]
        self.held = None           # 누르고 있는 방향키 'L'/'R'
        self.mv_job = None
        self.release_job = None
        self.plays = 0
        self.wins = 0
        self.rate = 100
        self.temps = deque(maxlen=60)

        root.title("미니 뽑기 머신")
        root.geometry("980x680")
        self._build_ui()
        self._bind_keys()
        self.refresh_ports()
        self.root.after(30, self.poll_rx)
        self.root.after(100, self.check_retries)
        self.root.after(1000, self.check_link)

    # ---------- 화면 구성 ----------
    def _build_ui(self):
        top = ttk.Frame(self.root, padding=6)
        top.pack(fill="x")
        ttk.Label(top, text="포트").pack(side="left")
        self.port_cb = ttk.Combobox(top, width=18, state="readonly")
        self.port_cb.pack(side="left", padx=4)
        ttk.Button(top, text="새로고침", command=self.refresh_ports).pack(side="left")
        self.conn_btn = ttk.Button(top, text="연결", command=self.toggle_connect)
        self.conn_btn.pack(side="left", padx=4)
        self.link_lbl = ttk.Label(top, text="연결 안 됨", foreground="gray")
        self.link_lbl.pack(side="left", padx=10)

        body = ttk.Frame(self.root, padding=6)
        body.pack(fill="both", expand=True)

        # 왼쪽: 게임 화면
        game = ttk.LabelFrame(body, text="게임", padding=10)
        game.pack(side="left", fill="both", expand=True)
        self.state_lbl = ttk.Label(game, text="-", font=("", 24, "bold"))
        self.state_lbl.pack(pady=(0, 4))
        self.time_lbl = ttk.Label(game, text="--", font=("", 56, "bold"))
        self.time_lbl.pack()
        self.credit_lbl = ttk.Label(game, text="코인: 0", font=("", 16))
        self.credit_lbl.pack(pady=4)
        self.rail = tk.Canvas(game, width=440, height=90, bg="white", highlightthickness=0)
        self.rail.pack(pady=8)
        self.result_lbl = ttk.Label(game, text="", font=("", 28, "bold"))
        self.result_lbl.pack(pady=4)

        btns = ttk.Frame(game)
        btns.pack(pady=6)
        ttk.Button(btns, text="코인 (C)", command=lambda: self.send("COIN")).pack(side="left", padx=3)
        ttk.Button(btns, text="집기 (Space)", command=lambda: self.send("DROP")).pack(side="left", padx=3)
        ttk.Button(btns, text="비상정지 (Esc)", command=lambda: self.send("STOP")).pack(side="left", padx=3)
        ttk.Button(btns, text="리셋 (R)", command=lambda: self.send("RESET")).pack(side="left", padx=3)
        ttk.Label(game, text="← → 키를 누르고 있으면 캐리지가 움직입니다", foreground="gray").pack()

        # 오른쪽: 운영자 패널
        op = ttk.LabelFrame(body, text="운영자", padding=10)
        op.pack(side="left", fill="y", padx=(8, 0))

        ttk.Label(op, text="성공률 (%)").grid(row=0, column=0, sticky="w")
        self.rate_var = tk.IntVar(value=100)
        ttk.Scale(op, from_=0, to=100, variable=self.rate_var, orient="horizontal", length=150,
                  command=lambda v: self.rate_val.config(text=f"{int(float(v))}")).grid(row=0, column=1)
        self.rate_val = ttk.Label(op, text="100", width=4)
        self.rate_val.grid(row=0, column=2)
        ttk.Button(op, text="적용", command=lambda: self.send(f"RATE,{self.rate_var.get()}")).grid(row=0, column=3)

        ttk.Label(op, text="제한 시간 (초)").grid(row=1, column=0, sticky="w", pady=4)
        self.time_var = tk.IntVar(value=30)
        ttk.Spinbox(op, from_=5, to=60, textvariable=self.time_var, width=6).grid(row=1, column=1, sticky="w")
        ttk.Button(op, text="적용", command=lambda: self.send(f"TIME,{self.time_var.get()}")).grid(row=1, column=3)

        ttk.Label(op, text="과열 기준 (°C)").grid(row=2, column=0, sticky="w")
        self.tlim_var = tk.IntVar(value=45)
        ttk.Spinbox(op, from_=20, to=80, textvariable=self.tlim_var, width=6).grid(row=2, column=1, sticky="w")
        ttk.Button(op, text="적용", command=lambda: self.send(f"TLIM,{self.tlim_var.get()}")).grid(row=2, column=3)

        ttk.Separator(op).grid(row=3, column=0, columnspan=4, sticky="ew", pady=8)
        self.stats_lbl = ttk.Label(op, text="플레이 0 / 성공 0 (0%)", font=("", 12))
        self.stats_lbl.grid(row=4, column=0, columnspan=4, sticky="w")
        self.rate_now_lbl = ttk.Label(op, text="현재 설정 성공률: -")
        self.rate_now_lbl.grid(row=5, column=0, columnspan=4, sticky="w")
        self.env_lbl = ttk.Label(op, text="온도 -  습도 -", font=("", 12))
        self.env_lbl.grid(row=6, column=0, columnspan=4, sticky="w", pady=(8, 2))
        self.chart = tk.Canvas(op, width=300, height=110, bg="white", highlightthickness=0)
        self.chart.grid(row=7, column=0, columnspan=4)
        ttk.Button(op, text="센서 원시값 (RAW)", command=lambda: self.send("RAW")).grid(
            row=8, column=0, columnspan=4, sticky="ew", pady=(8, 0))

        # 아래: 로그와 콘솔
        bottom = ttk.LabelFrame(self.root, text="통신 로그 / 콘솔", padding=6)
        bottom.pack(fill="both", padx=6, pady=(0, 6))
        self.log = tk.Text(bottom, height=9, state="disabled", font=("Consolas", 10))
        self.log.pack(fill="both", expand=True)
        row = ttk.Frame(bottom)
        row.pack(fill="x", pady=(4, 0))
        self.hide_st = tk.BooleanVar(value=True)
        ttk.Checkbutton(row, text="상태(ST)·ACK,MV 숨기기", variable=self.hide_st).pack(side="left")
        self.cmd_entry = ttk.Entry(row)
        self.cmd_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.cmd_entry.bind("<Return>", lambda e: self.send_console())
        ttk.Button(row, text="보내기", command=self.send_console).pack(side="left")
        ttk.Label(row, text="예: SV,90  LV,90  MT,120  BZ,1000  RAW", foreground="gray").pack(side="left", padx=6)

        self.draw_rail(None, None)

    def _bind_keys(self):
        r = self.root
        r.bind("<KeyPress-Left>", lambda e: self.on_arrow(e, "L"))
        r.bind("<KeyPress-Right>", lambda e: self.on_arrow(e, "R"))
        r.bind("<KeyRelease-Left>", lambda e: self.on_arrow_up(e, "L"))
        r.bind("<KeyRelease-Right>", lambda e: self.on_arrow_up(e, "R"))
        r.bind("<space>", lambda e: self.key_cmd(e, "DROP"))
        r.bind("<Key-c>", lambda e: self.key_cmd(e, "COIN"))
        r.bind("<Key-r>", lambda e: self.key_cmd(e, "RESET"))
        r.bind("<Escape>", lambda e: self.send("STOP"))

    def typing(self, e):
        return isinstance(e.widget, (tk.Entry, ttk.Entry, ttk.Spinbox))

    # ---------- 연결 ----------
    def refresh_ports(self):
        ports = [p.device for p in serial.tools.list_ports.comports()]
        self.port_cb["values"] = ports
        if ports and not self.port_cb.get():
            self.port_cb.set(ports[0])

    def toggle_connect(self):
        if self.connected:
            self.link.close()
            self.connected = False
            self.conn_btn.config(text="연결")
            self.link_lbl.config(text="연결 안 됨", foreground="gray")
            return
        port = self.port_cb.get()
        if not port:
            self.write_log("포트를 선택하세요")
            return
        try:
            self.link.open(port)
        except serial.SerialException as ex:
            self.write_log(f"연결 실패: {ex}")
            return
        self.connected = True
        self.conn_btn.config(text="해제")
        self.link_lbl.config(text="보드 재시작 대기...", foreground="orange")
        self.write_log(f"{port} 연결 ({BAUD} 8N1)")
        self.root.after(2000, lambda: self.send("GET"))  # 연결 시 UNO가 리셋되므로 잠시 대기

    def check_link(self):
        if self.connected and self.last_rx:
            if time.time() - self.last_rx > 2:
                self.link_lbl.config(text="응답 없음", foreground="red")
            else:
                self.link_lbl.config(text="연결됨", foreground="green")
        self.root.after(1000, self.check_link)

    # ---------- 송신 ----------
    def send(self, body, log=True):
        if not self.connected:
            self.write_log("연결되어 있지 않습니다")
            return
        self.link.send(body)
        name = body.split(",")[0]
        if name in RETRY_CMDS:
            self.pending[name] = [body, time.time(), 1]
        if log:
            self.write_log(f"→ {body}")

    def send_console(self):
        text = self.cmd_entry.get().strip().upper()
        if not text:
            return
        if text.startswith("$"):  # 사용자가 직접 패킷을 쓴 경우 그대로 전송 (오류 처리 시험용)
            if self.connected:
                self.link.ser.write((text + "\n").encode("ascii"))
                self.write_log(f"→ (raw) {text}")
        else:
            self.send(text)
        self.cmd_entry.delete(0, "end")

    def check_retries(self):
        now = time.time()
        for name, item in list(self.pending.items()):
            body, sent, tries = item
            if now - sent < RETRY_SEC:
                continue
            if tries >= MAX_TRIES:
                self.write_log(f"! {name} 응답 없음 ({MAX_TRIES}회 시도)")
                del self.pending[name]
            else:
                self.link.send(body)
                self.pending[name] = [body, now, tries + 1]
                self.write_log(f"→ {body} (재전송 {tries})")
        self.root.after(100, self.check_retries)

    # ---------- 키보드 ----------
    def key_cmd(self, e, cmd):
        if not self.typing(e):
            self.send(cmd)

    def on_arrow(self, e, d):
        if self.typing(e):
            return
        if self.release_job:  # 리눅스 키 반복으로 생긴 가짜 떼기 이벤트 무시
            self.root.after_cancel(self.release_job)
            self.release_job = None
        if self.held != d:
            self.held = d
            self.repeat_mv()

    def repeat_mv(self):
        if self.mv_job:
            self.root.after_cancel(self.mv_job)
            self.mv_job = None
        if self.held and self.connected:
            self.send(f"MV,{self.held}", log=False)
            self.mv_job = self.root.after(150, self.repeat_mv)

    def on_arrow_up(self, e, d):
        if self.typing(e):
            return
        self.release_job = self.root.after(60, lambda: self.arrow_released(d))

    def arrow_released(self, d):
        self.release_job = None
        if self.held == d:
            self.held = None
            if self.mv_job:
                self.root.after_cancel(self.mv_job)
                self.mv_job = None
            if self.connected:
                self.send("MV,S", log=False)

    # ---------- 수신 ----------
    def poll_rx(self):
        try:
            while True:
                kind, line = self.link.rx.get_nowait()
                if kind == "__DISCONNECTED__":
                    self.write_log("연결이 끊어졌습니다")
                    if self.connected:
                        self.toggle_connect()
                    break
                self.handle_line(line)
        except queue.Empty:
            pass
        self.root.after(30, self.poll_rx)

    def handle_line(self, line):
        body = parse_packet(line)
        if body is None:
            if line.strip():
                self.write_log(f"! 잘못된 패킷 무시: {line.strip()}")
            return
        self.last_rx = time.time()
        f = body.split(",")
        kind = f[0]

        if kind == "ST" and len(f) >= 7:
            self.on_status(f)
            if not self.hide_st.get():
                self.write_log(f"← {body}")
            return
        if kind == "ACK":
            self.pending.pop(f[1] if len(f) > 1 else "", None)
            if not (self.hide_st.get() and len(f) > 1 and f[1] == "MV"):
                self.write_log(f"← {body}")
            return

        self.write_log(f"← {body}")
        if kind == "ERR" and len(f) >= 3:
            self.write_log(f"   오류 {f[1]}: {ERR_KO.get(f[1], '?')} ({f[2]})")
            if f[1] != "3":  # 3번은 어느 명령인지 모르므로 재전송에 맡김
                self.pending.pop(f[2], None)
        elif kind == "ENV" and len(f) >= 3:
            self.on_env(float(f[1]), float(f[2]))
        elif kind == "EV" and len(f) >= 2:
            self.on_event(f[1])

    def on_status(self, f):
        _, state, pos, target, sec, credits, rate = f[:7]
        self.state_lbl.config(text=STATE_KO.get(state, state))
        self.time_lbl.config(text=sec if state == "PLAY" else "--")
        self.credit_lbl.config(text=f"코인: {credits}")
        self.rate_now_lbl.config(text=f"현재 설정 성공률: {rate}%")
        if state in ("IDLE", "PLAY"):
            self.result_lbl.config(text="")
        self.draw_rail(int(pos), int(target))

    def on_event(self, ev):
        if ev in ("WIN", "LOSE"):
            self.plays += 1
            if ev == "WIN":
                self.wins += 1
                self.result_lbl.config(text="당첨!", foreground="#1D9E75")
            else:
                self.result_lbl.config(text="꽝", foreground="#A32D2D")
            pct = self.wins * 100 // self.plays
            self.stats_lbl.config(text=f"플레이 {self.plays} / 성공 {self.wins} ({pct}%)")
            self.save_play(ev)
        elif ev in ("HOT", "ESTOP", "MOVE_TIMEOUT"):
            msg = {"HOT": "과열 정지", "ESTOP": "비상정지", "MOVE_TIMEOUT": "이동 시간 초과"}[ev]
            self.result_lbl.config(text=msg, foreground="#A32D2D")

    def on_env(self, t, h):
        self.env_lbl.config(text=f"온도 {t:.1f}°C  습도 {h:.1f}%")
        self.temps.append(t)
        self.draw_chart()

    def save_play(self, result):
        new = not os.path.exists(LOG_FILE)
        with open(LOG_FILE, "a", newline="", encoding="utf-8") as fp:
            w = csv.writer(fp)
            if new:
                w.writerow(["time", "result", "rate_setting"])
            w.writerow([datetime.now().isoformat(timespec="seconds"), result, self.rate_var.get()])

    # ---------- 그리기 ----------
    def x_of(self, mm):
        mm = max(POS_MIN, min(POS_MAX, mm))
        return 20 + (mm - POS_MIN) * 400 / (POS_MAX - POS_MIN)

    def draw_rail(self, pos, target):
        c = self.rail
        c.delete("all")
        c.create_line(20, 30, 420, 30, width=4, fill="#888")
        hx = self.x_of(POS_HOME)
        c.create_rectangle(hx - 14, 62, hx + 14, 84, outline="#BA7517")
        c.create_text(hx, 73, text="배출구", font=("", 8), fill="#854F0B")
        if target is not None:
            tx = self.x_of(target)
            c.create_polygon(tx - 6, 8, tx + 6, 8, tx, 18, fill="#534AB7")
        if pos is not None and pos >= 0:
            px = self.x_of(pos)
            c.create_rectangle(px - 16, 22, px + 16, 40, fill="#CECBF6", outline="#534AB7")
            c.create_line(px, 40, px, 58, width=3)
            c.create_text(px, 52, text=f"{pos}mm", anchor="w", font=("", 8))
        elif pos is not None:
            c.create_text(220, 52, text="위치 측정 실패", fill="red")

    def draw_chart(self):
        c = self.chart
        c.delete("all")
        if len(self.temps) < 2:
            return
        lo, hi = min(self.temps) - 1, max(self.temps) + 1
        w, h = 300, 110
        pts = []
        for i, t in enumerate(self.temps):
            pts += [10 + i * (w - 20) / (self.temps.maxlen - 1), h - 10 - (t - lo) * (h - 20) / (hi - lo)]
        c.create_line(*pts, fill="#D85A30", width=2)
        c.create_text(4, 6, text=f"{hi:.0f}°", anchor="nw", font=("", 8))
        c.create_text(4, h - 4, text=f"{lo:.0f}°", anchor="sw", font=("", 8))

    def write_log(self, text):
        self.log.config(state="normal")
        self.log.insert("end", f"{datetime.now():%H:%M:%S} {text}\n")
        if int(self.log.index("end-1c").split(".")[0]) > 500:
            self.log.delete("1.0", "100.0")
        self.log.see("end")
        self.log.config(state="disabled")


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
