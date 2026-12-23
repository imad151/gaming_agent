"""Example native third-party game (Tkinter). Reports its score the ggalab way: prints
'GGA_SCORE=<n>' lines to stdout whenever the score changes."""
import random
import tkinter as tk

W, H = 640, 480
root = tk.Tk(); root.title("Tk Catch"); root.geometry(f"{W}x{H}"); root.resizable(False, False)
cv = tk.Canvas(root, width=W, height=H, bg="#101018", highlightthickness=0); cv.pack()
held, state = set(), {"x": W // 2, "items": [], "score": 0, "t": 0, "started": False}
rng = random.Random(3)
root.bind("<KeyPress>", lambda e: (held.add(e.keysym), state.update(started=True) if e.keysym == "space" else None))
root.bind("<KeyRelease>", lambda e: held.discard(e.keysym))
root.bind("<Button-1>", lambda e: state.update(started=True))
print("GGA_SCORE=0", flush=True)


def tick():
    s = state
    if s["started"]:
        s["t"] += 1
        s["x"] += 8 * (("Right" in held) - ("Left" in held))
        s["x"] = max(40, min(W - 40, s["x"]))
        if s["t"] % 25 == 0:
            s["items"].append([rng.randint(20, W - 20), 0])
        keep = []
        for it in s["items"]:
            it[1] += 6
            if it[1] >= H - 30 and abs(it[0] - s["x"]) < 45:
                s["score"] += 1
                print(f"GGA_SCORE={s['score']}", flush=True)
            elif it[1] < H:
                keep.append(it)
        s["items"] = keep
    cv.delete("all")
    cv.create_text(10, 10, anchor="nw", fill="white", font=("Courier", 16), text=f"Score: {s['score']}")
    if not s["started"]:
        cv.create_text(W // 2, H // 2, fill="white", font=("Courier", 24), text="TK CATCH - press Space")
    for x, y in s["items"]:
        cv.create_oval(x - 10, y - 10, x + 10, y + 10, fill="#6f6")
    cv.create_rectangle(s["x"] - 40, H - 25, s["x"] + 40, H - 10, fill="#4ad0ff", outline="")
    root.after(33, tick)


tick()
root.mainloop()
