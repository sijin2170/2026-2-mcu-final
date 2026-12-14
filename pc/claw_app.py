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
POS_MIN, POS_MAX, POS_HOME = 18, 176, 18   # 펌웨어 config.h와 같은 값으로 맞출 것
RETRY_CMDS = {"COIN", "DROP", "RATE", "TIME", "TLIM", "STOP", "RESET"}  # ACK 없으면 재전송
RETRY_SEC = 0.4
MAX_TRIES = 3
LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plays_log.csv")

STATE_KO = {
    "IDLE": "코인을 넣어 주세요", "PLAY": "플레이 중", "DOWN": "내리는 중", "GRAB": "집는 중", "UP": "올리는 중",
    "RETURN": "배출구로 운반 중",
    "RELEASE": "놓는 중", "CHECK": "판정 중", "RESULT": "결과", "ERROR": "에러 - 정지됨",
}
# ---------------- 화면 색 (오락실 느낌의 어두운 테마) ----------------
BG = "#1b1830"        # 창 배경
PANEL = "#26223f"     # 카드 배경
SCREEN = "#120f22"    # 게임 화면 / 그래프 배경
LINE = "#3b3561"      # 테두리
TEXT = "#f4f1ff"
MUTED = "#9d97c4"
PINK = "#ff5c8a"
YELLOW = "#ffd166"
MINT = "#2ec4b6"
RED = "#ff6b6b"
BLUE = "#7aa2ff"
FONT = "Malgun Gothic"
STATE_COLOR = {"IDLE": YELLOW, "PLAY": MINT, "ERROR": RED, "RESULT": PINK}
LINK_COLOR = {"gray": MUTED, "green": MINT, "red": RED, "orange": YELLOW}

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
        self.m_state = "IDLE"      # 게임 화면 애니메이션 상태
        self.m_pos = None          # 초음파 위치(mm)
        self.m_target = None
        self.m_x = None            # 화면에서 캐리지 x (부드럽게 따라감)
        self.m_lift = 0.0          # 0 = 올림, 1 = 내림
        self.m_open = 1.0          # 1 = 벌림, 0 = 오므림
        self.m_ball = None         # 떨어지는 상품 [x, y, 속도]

        root.title("미니 뽑기 머신")
        root.geometry("1000x860")
        root.configure(bg=BG)
        self._style()
        self._build_ui()
        self._bind_keys()
        self.refresh_ports()
        self.root.after(30, self.poll_rx)
        self.root.after(100, self.check_retries)
        self.root.after(1000, self.check_link)
        self.root.after(500, self.poll_raw)
        self.root.after(33, self.animate)

    # ---------- 화면 구성 ----------
    def _style(self):
        st = ttk.Style(self.root)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=TEXT, font=(FONT, 10), bordercolor=LINE,
                     lightcolor=LINE, darkcolor=LINE, troughcolor=SCREEN, fieldbackground=SCREEN,
                     selectbackground=PINK, selectforeground=TEXT, insertcolor=TEXT)
        st.configure("TFrame", background=BG)
        st.configure("Card.TFrame", background=PANEL)
        st.configure("TLabel", background=BG, foreground=TEXT)
        st.configure("Card.TLabel", background=PANEL, foreground=TEXT)
        st.configure("Muted.TLabel", background=PANEL, foreground=MUTED)
        st.configure("Title.TLabel", background=BG, foreground=PINK, font=(FONT, 18, "bold"))
        st.configure("Sub.TLabel", background=BG, foreground=MUTED, font=(FONT, 10))
        st.configure("TLabelframe", background=PANEL, bordercolor=LINE, relief="solid", borderwidth=1)
        st.configure("TLabelframe.Label", background=PANEL, foreground=YELLOW, font=(FONT, 11, "bold"))
        st.configure("TButton", background=LINE, foreground=TEXT, borderwidth=0, padding=(12, 6),
                     font=(FONT, 10, "bold"), focuscolor=LINE)
        st.map("TButton", background=[("active", "#4a4377"), ("pressed", PINK)])
        st.configure("Accent.TButton", background=PINK, foreground="#1b1830")
        st.map("Accent.TButton", background=[("active", "#ff7ea3"), ("pressed", "#e0446f")])
        st.configure("Go.TButton", background=MINT, foreground="#10241f")
        st.map("Go.TButton", background=[("active", "#4fd8cb"), ("pressed", "#20a396")])
        st.configure("Danger.TButton", background=RED, foreground="#2a0d0d")
        st.map("Danger.TButton", background=[("active", "#ff8a8a"), ("pressed", "#e04f4f")])
        st.configure("TCheckbutton", background=PANEL, foreground=MUTED)
        st.map("TCheckbutton", background=[("active", PANEL)])
        st.configure("TCombobox", fieldbackground=SCREEN, background=LINE, foreground=TEXT, arrowcolor=TEXT)
        st.map("TCombobox", fieldbackground=[("readonly", SCREEN)], foreground=[("readonly", TEXT)])
        self.root.option_add("*TCombobox*Listbox.background", SCREEN)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        st.configure("TSpinbox", fieldbackground=SCREEN, background=LINE, foreground=TEXT, arrowcolor=TEXT)
        st.configure("TEntry", fieldbackground=SCREEN, foreground=TEXT)
        st.configure("Horizontal.TScale", background=PINK, troughcolor=SCREEN)
        st.configure("TSeparator", background=LINE)

    def _build_ui(self):
        head = ttk.Frame(self.root, padding=(14, 10, 14, 0))
        head.pack(fill="x")
        ttk.Label(head, text="MINI CLAW", style="Title.TLabel").pack(side="left")
        ttk.Label(head, text="  미니 뽑기 머신 컨트롤러", style="Sub.TLabel").pack(side="left", pady=(6, 0))

        top = ttk.Frame(self.root, padding=(14, 8))
        top.pack(fill="x")
        ttk.Label(top, text="포트").pack(side="left")
        self.port_cb = ttk.Combobox(top, width=18, state="readonly")
        self.port_cb.pack(side="left", padx=4)
        ttk.Button(top, text="새로고침", command=self.refresh_ports).pack(side="left")
        self.conn_btn = ttk.Button(top, text="연결", command=self.toggle_connect)
        self.conn_btn.pack(side="left", padx=4)
        self.link_lbl = ttk.Label(top, text="● 연결 안 됨", foreground=MUTED)
        self.link_lbl.pack(side="left", padx=10)

        body = ttk.Frame(self.root, padding=(14, 0, 14, 8))
        body.pack(fill="both", expand=True)

        # 왼쪽: 게임 화면
        game = ttk.LabelFrame(body, text=" GAME ", padding=12)
        game.pack(side="left", fill="both", expand=True)
        screen = tk.Frame(game, bg=SCREEN, highlightthickness=1, highlightbackground=LINE)
        screen.pack(fill="x")
        self.state_lbl = tk.Label(screen, text="-", font=(FONT, 22, "bold"), bg=SCREEN, fg=YELLOW)
        self.state_lbl.pack(pady=(8, 0))
        self.time_lbl = tk.Label(screen, text="--", font=("Consolas", 40, "bold"), bg=SCREEN, fg=TEXT)
        self.time_lbl.pack()
        self.credit_lbl = tk.Label(screen, text="COIN  0", font=(FONT, 14, "bold"), bg=SCREEN, fg=YELLOW)
        self.credit_lbl.pack(pady=(0, 6))
        self.rail = tk.Canvas(screen, width=470, height=230, bg=SCREEN, highlightthickness=0)
        self.rail.pack(pady=(0, 4))
        self.result_lbl = tk.Label(screen, text="", font=(FONT, 20, "bold"), bg=SCREEN, fg=PINK)
        self.result_lbl.pack(pady=(0, 2))

        btns = ttk.Frame(game, style="Card.TFrame")
        btns.pack(pady=(10, 4))
        ttk.Button(btns, text="코인 (C)", style="Accent.TButton", command=lambda: self.send("COIN")).pack(side="left", padx=4)
        ttk.Button(btns, text="집기 (Space)", style="Go.TButton", command=lambda: self.send("DROP")).pack(side="left", padx=4)
        ttk.Button(btns, text="비상정지 (Esc)", style="Danger.TButton", command=lambda: self.send("STOP")).pack(side="left", padx=4)
        ttk.Button(btns, text="리셋 (R)", command=lambda: self.send("RESET")).pack(side="left", padx=4)
        ttk.Label(game, text="← → 키를 누르고 있으면 캐리지가 움직입니다", style="Muted.TLabel").pack()

        # 오른쪽: 운영자 패널
        op = ttk.LabelFrame(body, text=" OPERATOR ", padding=12)
        op.pack(side="left", fill="y", padx=(10, 0))

        ttk.Label(op, text="성공률 (%)", style="Card.TLabel").grid(row=0, column=0, sticky="w")
        self.rate_var = tk.IntVar(value=100)
        ttk.Scale(op, from_=0, to=100, variable=self.rate_var, orient="horizontal", length=150,
                  command=lambda v: self.rate_val.config(text=f"{int(float(v))}")).grid(row=0, column=1)
        self.rate_val = ttk.Label(op, text="100", width=4, style="Card.TLabel")
        self.rate_val.grid(row=0, column=2)
        ttk.Button(op, text="적용", command=lambda: self.send(f"RATE,{self.rate_var.get()}")).grid(row=0, column=3)

        ttk.Label(op, text="제한 시간 (초)", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=4)
        self.time_var = tk.IntVar(value=30)
        ttk.Spinbox(op, from_=5, to=60, textvariable=self.time_var, width=6).grid(row=1, column=1, sticky="w")
        ttk.Button(op, text="적용", command=lambda: self.send(f"TIME,{self.time_var.get()}")).grid(row=1, column=3)

        ttk.Label(op, text="과열 기준 (°C)", style="Card.TLabel").grid(row=2, column=0, sticky="w")
        self.tlim_var = tk.IntVar(value=45)
        ttk.Spinbox(op, from_=20, to=80, textvariable=self.tlim_var, width=6).grid(row=2, column=1, sticky="w")
        ttk.Button(op, text="적용", command=lambda: self.send(f"TLIM,{self.tlim_var.get()}")).grid(row=2, column=3)

        ttk.Separator(op).grid(row=3, column=0, columnspan=4, sticky="ew", pady=8)
        self.stats_lbl = ttk.Label(op, text="플레이 0 / 성공 0 (0%)", font=(FONT, 12, "bold"), style="Card.TLabel")
        self.stats_lbl.grid(row=4, column=0, columnspan=4, sticky="w")
        self.rate_now_lbl = ttk.Label(op, text="현재 설정 성공률: -", style="Muted.TLabel")
        self.rate_now_lbl.grid(row=5, column=0, columnspan=4, sticky="w")
        self.env_lbl = ttk.Label(op, text="온도 -  습도 -", font=(FONT, 12, "bold"), style="Card.TLabel")
        self.env_lbl.grid(row=6, column=0, columnspan=4, sticky="w", pady=(8, 2))
        self.chart = tk.Canvas(op, width=300, height=80, bg=SCREEN, highlightthickness=1, highlightbackground=LINE)
        self.chart.grid(row=7, column=0, columnspan=4)

        ttk.Label(op, text="센서 실시간 (0.5초마다 RAW)", style="Muted.TLabel").grid(
            row=8, column=0, columnspan=4, sticky="w", pady=(10, 2))
        self.sensor_rows = {}
        for i, (key, name, color) in enumerate([("pot", "다이얼 A0", PINK), ("cds", "조도 A1", YELLOW),
                                                ("dist", "거리 초음파", BLUE)]):
            ttk.Label(op, text=name, style="Card.TLabel").grid(row=9 + i, column=0, sticky="w", pady=2)
            bar = tk.Canvas(op, width=150, height=12, bg=SCREEN, highlightthickness=0)
            bar.grid(row=9 + i, column=1, columnspan=2, sticky="w")
            val = ttk.Label(op, text="-", width=7, style="Card.TLabel")
            val.grid(row=9 + i, column=3, sticky="e")
            self.sensor_rows[key] = (bar, val, color)

        # 아래: 로그와 콘솔
        bottom = ttk.LabelFrame(self.root, text=" LOG / CONSOLE ", padding=8)
        bottom.pack(side="bottom", fill="x", padx=14, pady=(0, 12), before=body)
        self.log = tk.Text(bottom, height=5, state="disabled", font=("Consolas", 10), bg=SCREEN, fg="#c9c3ef",
                           insertbackground=TEXT, relief="flat", highlightthickness=1, highlightbackground=LINE)
        self.log.pack(fill="both", expand=True)
        row = ttk.Frame(bottom, style="Card.TFrame")
        row.pack(side="bottom", fill="x", pady=(6, 0), before=self.log)
        self.hide_st = tk.BooleanVar(value=True)
        ttk.Checkbutton(row, text="ST·RAW·ACK 숨기기", variable=self.hide_st).pack(side="left")
        self.cmd_entry = ttk.Entry(row)
        self.cmd_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.cmd_entry.bind("<Return>", lambda e: self.send_console())
        ttk.Button(row, text="보내기", style="Accent.TButton", command=self.send_console).pack(side="left")
        ttk.Label(row, text="예: SV,90  LV,90  MT,120  BZ,1000  RAW", style="Muted.TLabel").pack(side="left", padx=6)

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
            self.link_lbl.config(text="● 연결 안 됨", foreground=MUTED)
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
        self.link_lbl.config(text="● 보드 재시작 대기...", foreground=YELLOW)
        self.write_log(f"{port} 연결 ({BAUD} 8N1)")
        self.root.after(2000, lambda: self.send("GET"))  # 연결 시 UNO가 리셋되므로 잠시 대기

    def check_link(self):
        if self.connected and self.last_rx:
            if time.time() - self.last_rx > 2:
                self.link_lbl.config(text="● 응답 없음", foreground=RED)
            else:
                self.link_lbl.config(text="● 연결됨", foreground=MINT)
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

    def poll_raw(self):
        if self.connected and self.last_rx:
            self.send("RAW", log=False)
        self.root.after(500, self.poll_raw)

    def on_raw(self, f):
        try:
            pot, cds, dist = int(f[1]), int(f[2]), int(f[3])
        except (ValueError, IndexError):
            return
        self.set_bar("pot", pot / 1023, str(pot))
        self.set_bar("cds", cds / 1023, str(cds))
        if dist < 0:
            self.set_bar("dist", 0, "실패")
        else:
            self.set_bar("dist", (dist - POS_MIN) / (POS_MAX - POS_MIN), f"{dist}mm")

    def set_bar(self, key, ratio, text):
        bar, val, color = self.sensor_rows[key]
        ratio = max(0.0, min(1.0, ratio))
        bar.delete("all")
        bar.create_rectangle(0, 0, 150, 12, fill=SCREEN, outline=LINE)
        bar.create_rectangle(1, 1, 1 + 148 * ratio, 11, fill=color, outline="")
        val.config(text=text)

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
        if kind == "RAW" and len(f) >= 4:
            self.on_raw(f)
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
        self.state_lbl.config(text=STATE_KO.get(state, state), fg=STATE_COLOR.get(state, PINK))
        low = state == "PLAY" and sec.isdigit() and int(sec) <= 5
        self.time_lbl.config(text=sec if state == "PLAY" else "--", fg=RED if low else TEXT)
        self.credit_lbl.config(text=f"COIN  {credits}")
        self.rate_now_lbl.config(text=f"현재 설정 성공률: {rate}%")
        if state in ("IDLE", "PLAY"):
            self.result_lbl.config(text="")
        if state == "RELEASE" and self.m_state != "RELEASE":
            self.m_ball = [self.m_x or self.x_of(POS_HOME), 0.0, 0.0]  # 집게에서 상품이 떨어짐
        self.m_state = state
        self.draw_rail(int(pos), int(target))

    def on_event(self, ev):
        if ev in ("WIN", "LOSE"):
            self.plays += 1
            if ev == "WIN":
                self.wins += 1
                self.result_lbl.config(text="당첨!", fg=MINT)
            else:
                self.result_lbl.config(text="꽝", fg=RED)
            pct = self.wins * 100 // self.plays
            self.stats_lbl.config(text=f"플레이 {self.plays} / 성공 {self.wins} ({pct}%)")
            self.save_play(ev)
        elif ev in ("HOT", "ESTOP", "MOVE_TIMEOUT"):
            msg = {"HOT": "과열 정지", "ESTOP": "비상정지", "MOVE_TIMEOUT": "이동 시간 초과"}[ev]
            self.result_lbl.config(text=msg, fg=RED)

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
    # 게임 화면: 실제 기계를 앞에서 본 모습 (레일, 캐리지, 바퀴 모터, 리프트, 집게, 상품, 배출구)
    def x_of(self, mm):
        mm = max(POS_MIN, min(POS_MAX, mm))
        return 110 + (mm - POS_MIN) * 290 / (POS_MAX - POS_MIN)

    def draw_rail(self, pos, target):
        self.m_pos, self.m_target = pos, target

    def animate(self):
        st = self.m_state
        lift_t = 1.0 if st in ("DOWN", "GRAB") else 0.0
        open_t = 0.0 if st in ("GRAB", "UP", "RETURN") else 1.0
        self.m_lift += (lift_t - self.m_lift) * 0.08
        self.m_open += (open_t - self.m_open) * 0.15
        if self.m_pos is not None and self.m_pos >= 0:
            tx = self.x_of(self.m_pos)
            self.m_x = tx if self.m_x is None else self.m_x + (tx - self.m_x) * 0.25
        if self.m_ball:
            self.m_ball[2] += 0.6
            self.m_ball[1] += self.m_ball[2]
            if self.m_ball[1] > 160:
                self.m_ball = None
        self.draw_machine()
        self.root.after(33, self.animate)

    def draw_machine(self):
        c = self.rail
        c.delete("all")
        W, H = 470, 230
        floor = 194
        # 상자 테두리와 선반
        c.create_rectangle(14, 8, W - 14, H - 6, outline=LINE, width=2)
        c.create_rectangle(16, floor, W - 16, floor + 6, fill="#2f2a52", outline="")
        # 배출구 통로 (왼쪽)
        hx = self.x_of(POS_HOME)
        c.create_rectangle(hx - 30, floor - 2, hx + 30, floor + 8, fill=SCREEN, outline="")
        c.create_polygon(hx - 30, floor + 6, hx + 30, floor + 6, hx + 30, H - 8, hx - 30, H - 24,
                         fill="#3a2a10", outline=YELLOW)
        c.create_text(hx, floor + 20, text="배출구", font=(FONT, 8, "bold"), fill=YELLOW)
        # 상품 (오른쪽 받침 위)
        for x, col in ((300, PINK), (345, MINT), (390, YELLOW)):
            c.create_rectangle(x - 9, floor - 8, x + 9, floor, fill="#4a4377", outline="")
            c.create_oval(x - 14, floor - 34, x + 14, floor - 6, fill=col, outline="")
        # 초음파 센서 (왼쪽 벽)
        c.create_rectangle(16, 38, 30, 62, fill="#4b6cb7", outline="")
        c.create_oval(24, 40, 34, 50, fill="#c9d3dd", outline="")
        c.create_oval(24, 51, 34, 61, fill="#c9d3dd", outline="")
        # 레일 2줄 (젓가락)
        c.create_rectangle(16, 40, W - 16, 45, fill="#8a7a55", outline="")
        c.create_rectangle(16, 47, W - 16, 52, fill="#b39d6b", outline="")
        # 목표 위치 화살표
        if self.m_target is not None:
            tx = self.x_of(self.m_target)
            c.create_polygon(tx - 6, 12, tx + 6, 12, tx, 22, fill=PINK)
        if self.m_x is None:
            if self.m_pos is not None and self.m_pos < 0:
                c.create_text(W / 2, 120, text="위치 측정 실패", fill=RED, font=(FONT, 11, "bold"))
            return
        x = self.m_x
        # 초음파 빔
        c.create_line(34, 56, x - 36, 56, fill=BLUE, dash=(3, 4))
        # 캐리지: 빨대 + 판 + 반사판
        c.create_rectangle(x - 34, 38, x + 34, 54, fill="#1f6b45", outline="")
        c.create_rectangle(x - 36, 54, x + 36, 62, fill="#efe9da", outline="")
        c.create_rectangle(x - 38, 56, x - 34, 80, fill="#efe9da", outline="")
        # 바퀴 모터 (오른쪽 끝)
        c.create_rectangle(x + 34, 26, x + 52, 40, fill="#9aa0a8", outline="")
        c.create_oval(x + 36, 33, x + 48, 45, fill="#2a2a2a", outline="#555")
        # 리프트: 서보 + 팔 + 받침대 + 세로 막대
        lift = self.m_lift
        top = 18 + lift * 34
        c.create_rectangle(x - 34, 14, x - 16, 30, fill="#3b5bdb", outline="")
        c.create_line(x - 25, 22, x - 4, top + 6, width=4, fill="#c9a26a")
        c.create_rectangle(x - 10, top, x + 10, top + 5, fill="#efe9da", outline="")
        rod_bot = top + 92
        c.create_line(x, top + 5, x, rod_bot, width=4, fill="#c9a26a")
        # 집게: 서보 + 고정 손가락 + 움직이는 손가락
        c.create_rectangle(x - 9, rod_bot, x + 9, rod_bot + 16, fill="#3b5bdb", outline="")
        fy = rod_bot + 16
        c.create_line(x - 7, fy, x - 11, fy + 30, width=4, fill="#c9a26a")
        ox = 4 + 14 * self.m_open
        c.create_line(x + 6, fy - 4, x + ox, fy + 30, width=4, fill="#c9a26a")
        if self.m_state in ("UP", "RETURN"):
            c.create_oval(x - 11, fy + 14, x + 13, fy + 38, fill=PINK, outline="")
        if self.m_ball:
            bx, by = self.m_ball[0], fy + 26 + self.m_ball[1]
            c.create_oval(bx - 12, by - 12, bx + 12, by + 12, fill=PINK, outline="")

    def draw_chart(self):
        c = self.chart
        c.delete("all")
        if len(self.temps) < 2:
            return
        lo, hi = min(self.temps) - 1, max(self.temps) + 1
        w, h = 300, 80
        pts = []
        for i, t in enumerate(self.temps):
            pts += [10 + i * (w - 20) / (self.temps.maxlen - 1), h - 10 - (t - lo) * (h - 20) / (hi - lo)]
        for gy in (h / 3, 2 * h / 3):
            c.create_line(0, gy, w, gy, fill=LINE, dash=(2, 4))
        c.create_line(*pts, fill=PINK, width=2)
        c.create_text(4, 6, text=f"{hi:.0f}°", anchor="nw", font=(FONT, 8), fill=MUTED)
        c.create_text(4, h - 4, text=f"{lo:.0f}°", anchor="sw", font=(FONT, 8), fill=MUTED)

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
